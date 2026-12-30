"""Minimal async client for the CubeCoders AMP web API.

Every call is a JSON POST to <url>/API/<Module>/<Method>. Instances are reached
through the controller at <url>/API/ADSModule/Servers/<id>/API/..., and each one
has its own login session, separate from the controller's.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import timedelta
import logging
import re
import time
from typing import Any

import aiohttp

_LOGGER = logging.getLogger(__name__)

REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=10)
# Commands can take AMP longer to answer than reading data.
COMMAND_TIMEOUT = aiohttp.ClientTimeout(total=30)
# How long a stopped instance gets to come up before its server is started.
INSTANCE_START_SECONDS = 60
INSTANCE_START_POLL_SECONDS = 2
MAX_PARALLEL_INSTANCES = 4
# How long to wait before retrying an instance that refused our login.
LOGIN_RETRY_SECONDS = 15 * 60

STATE_OFFLINE = "offline"
APP_STATES = {
    -1: "undefined",
    0: "stopped",
    5: "pre_start",
    7: "configuring",
    10: "starting",
    20: "ready",
    30: "restarting",
    40: "stopping",
    45: "preparing_for_sleep",
    50: "sleeping",
    60: "waiting",
    70: "installing",
    75: "updating",
    80: "awaiting_user_input",
    100: "failed",
    200: "suspended",
    250: "maintenance",
    999: "indeterminate",
}
# States in which nobody can be connected and there is no meaningful uptime.
DOWN_STATES = {STATE_OFFLINE, "stopped", "failed", "suspended", "sleeping"}

_UPTIME_RE = re.compile(r"^(?:(\d+)[.:])?(\d+):(\d+):(\d+)(?:\.\d+)?$")


class AmpError(Exception):
    """AMP answered with an error."""


class AmpConnectionError(AmpError):
    """AMP could not be reached, or did not answer like AMP."""


class AmpCertificateError(AmpConnectionError):
    """The TLS certificate was not trusted."""


class AmpAuthError(AmpError):
    """AMP rejected the username or password."""


class AmpPermissionError(AmpError):
    """The AMP user lacks a permission."""


class AmpSessionError(AmpError):
    """The session no longer exists."""


@dataclass(slots=True)
class AmpStatus:
    """Status of an application, or of the controller itself."""

    state: str | None = None
    uptime: timedelta | None = None
    cpu: float | None = None
    memory_mb: float | None = None
    players: int | None = None
    max_players: int | None = None
    tps: float | None = None


@dataclass(slots=True)
class AmpInstance:
    """One AMP instance."""

    id: str
    name: str
    module: str
    version: str | None
    running: bool
    status: AmpStatus
    # AMP addresses instances by this name when starting them. It is only unique
    # within the controller that hosts the instance.
    instance_name: str = ""
    is_remote: bool = False
    # The controller hosting the instance, when that is a remote one.
    remote_host_id: str | None = None
    player_names: list[str] | None = None


@dataclass(slots=True)
class AmpData:
    """Everything fetched in one poll."""

    controller: AmpStatus
    instances: dict[str, AmpInstance] = field(default_factory=dict)


def parse_uptime(value: Any) -> timedelta | None:
    """Parse d:hh:mm:ss, d.hh:mm:ss or hh:mm:ss. Zero means not running."""
    if not isinstance(value, str) or not (match := _UPTIME_RE.match(value.strip())):
        return None
    days, hours, minutes, seconds = (int(part or 0) for part in match.groups())
    return (
        timedelta(days=days, hours=hours, minutes=minutes, seconds=seconds) or None
    )


def _number(metric: Any, key: str = "RawValue") -> float | None:
    value = metric.get(key) if isinstance(metric, dict) else None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value


def parse_status(state: Any, uptime: Any, metrics: Any) -> AmpStatus:
    """Turn AMP's state, uptime and metrics into an AmpStatus."""
    metrics = metrics if isinstance(metrics, dict) else {}
    memory = metrics.get("Memory Usage")
    memory_mb = _number(memory)
    if memory_mb is not None and memory.get("Units") in ("GB", "GiB"):
        memory_mb *= 1024
    users = metrics.get("Active Users")
    players = _number(users)
    max_players = _number(users, "MaxValue")
    status = AmpStatus(
        state=APP_STATES.get(state),
        uptime=parse_uptime(uptime),
        cpu=_number(metrics.get("CPU Usage")),
        memory_mb=memory_mb,
        players=None if players is None else int(players),
        max_players=None if max_players is None else int(max_players),
        tps=_number(metrics.get("TPS")),
    )
    if status.state in DOWN_STATES:
        _mark_down(status)
    return status


def _mark_down(status: AmpStatus) -> None:
    """Drop readings left over from before the application stopped."""
    status.uptime = status.cpu = status.memory_mb = status.tps = None
    status.players = 0


def _parse_instance(raw: dict[str, Any]) -> AmpInstance:
    running = bool(raw.get("Running"))
    status = parse_status(raw.get("AppState"), None, raw.get("Metrics"))
    if not running:
        # AMP keeps reporting the last known AppState for a stopped instance.
        status.state = STATE_OFFLINE
        _mark_down(status)
    version = raw.get("AMPVersion")
    if isinstance(version, dict):
        version = ".".join(
            str(version.get(part, 0))
            for part in ("Major", "Minor", "Build", "Revision")
        )
    return AmpInstance(
        id=raw["InstanceID"],
        name=raw.get("FriendlyName") or raw.get("InstanceName") or raw["InstanceID"],
        module=raw.get("ModuleDisplayName") or raw.get("Module") or "Unknown",
        version=version if isinstance(version, str) else None,
        running=running,
        status=status,
        instance_name=raw.get("InstanceName") or "",
    )


class _Endpoint:
    """The API of the controller or of one instance, with its own session."""

    def __init__(
        self, http: aiohttp.ClientSession, api_url: str, username: str, password: str
    ) -> None:
        self._http = http
        self._api_url = api_url
        self._username = username
        self._password = password
        self._session_id: str | None = None

    async def _post(
        self,
        method: str,
        params: dict[str, Any],
        request_timeout: aiohttp.ClientTimeout = REQUEST_TIMEOUT,
    ) -> Any:
        try:
            async with self._http.post(
                f"{self._api_url}/{method}",
                json=params,
                headers={"Accept": "application/json"},
                timeout=request_timeout,
                # Never forward credentials to wherever a redirect points.
                allow_redirects=False,
            ) as response:
                if 300 <= response.status < 400:
                    raise AmpConnectionError(
                        f"Redirected to {response.headers.get('Location')};"
                        " use the final URL"
                    )
                if response.status >= 400:
                    raise AmpConnectionError(f"{method}: HTTP {response.status}")
                result = await response.json(content_type=None)
        except aiohttp.ClientConnectorCertificateError as err:
            raise AmpCertificateError(str(err)) from err
        except TimeoutError as err:
            raise AmpConnectionError(f"{method}: AMP did not answer in time") from err
        except (aiohttp.ClientError, ValueError) as err:
            raise AmpConnectionError(f"{method}: {err!r}") from err

        # AMP reports errors in the body of an HTTP 200.
        if isinstance(result, dict) and "Title" in result and "Message" in result:
            title, message = str(result["Title"]), str(result["Message"])
            if "Session.Exists" in message:
                raise AmpSessionError(message)
            if title == "Unauthorized Access":
                raise AmpPermissionError(message)
            raise AmpError(f"{title}: {message}")
        # Commands answer with a Status and, when refused, a Reason.
        if isinstance(result, dict) and result.get("Status") is False:
            reason = str(result.get("Reason") or "AMP refused without a reason")
            if "Session.Exists" in reason:
                raise AmpSessionError(reason)
            raise AmpError(reason)
        return result

    async def login(self) -> None:
        """Start a new session."""
        self._session_id = None
        result = await self._post(
            "Core/Login",
            {
                "username": self._username,
                "password": self._password,
                "token": "",
                "rememberMe": False,
            },
        )
        if not isinstance(result, dict) or "success" not in result:
            raise AmpConnectionError("Unexpected answer to login")
        if not result["success"] or not result.get("sessionID"):
            raise AmpAuthError(result.get("resultReason") or "Login rejected")
        self._session_id = result["sessionID"]

    async def call(
        self, method: str, request_timeout: aiohttp.ClientTimeout = REQUEST_TIMEOUT, **params: Any
    ) -> Any:
        """Call a method, logging in first or again when needed.

        A call is only repeated when AMP refused it for lack of a session, so a
        command never runs twice.
        """
        if self._session_id is not None:
            try:
                return await self._post(
                    method, {**params, "SESSIONID": self._session_id}, request_timeout
                )
            except AmpSessionError:
                _LOGGER.debug("Session expired, logging in again")
        await self.login()
        return await self._post(
            method, {**params, "SESSIONID": self._session_id}, request_timeout
        )

    async def command(self, method: str, **params: Any) -> None:
        """Call a method that does something."""
        await self.call(method, COMMAND_TIMEOUT, **params)

    async def status(self) -> AmpStatus:
        """Fetch the application status."""
        raw = await self.call("Core/GetStatus")
        if not isinstance(raw, dict) or "State" not in raw:
            raise AmpError("Unexpected answer to GetStatus")
        return parse_status(raw["State"], raw.get("Uptime"), raw.get("Metrics"))

    async def logout(self) -> None:
        """End the session, best effort."""
        if self._session_id is None:
            return
        session_id, self._session_id = self._session_id, None
        try:
            await self._post("Core/Logout", {"SESSIONID": session_id})
        except AmpError as err:
            _LOGGER.debug("Logout failed: %s", err)


class AmpClient:
    """Client for an AMP controller (ADS) and the instances it manages."""

    def __init__(
        self, http: aiohttp.ClientSession, url: str, username: str, password: str
    ) -> None:
        self._http = http
        self._url = url.rstrip("/")
        self._username = username
        self._password = password
        self._controller = self._endpoint(f"{self._url}/API")
        self._instances: dict[str, _Endpoint] = {}
        self._remote_hosts: dict[str, _Endpoint] = {}
        self._retry_login_at: dict[str, float] = {}

    def _endpoint(self, api_url: str) -> _Endpoint:
        return _Endpoint(self._http, api_url, self._username, self._password)

    def _proxied(self, cache: dict[str, _Endpoint], instance_id: str) -> _Endpoint:
        """Return the endpoint of an instance, reached through the controller."""
        if instance_id not in cache:
            cache[instance_id] = self._endpoint(
                f"{self._url}/API/ADSModule/Servers/{instance_id}/API"
            )
        return cache[instance_id]

    async def list_instances(self) -> dict[str, AmpInstance]:
        """List the managed instances, leaving out the controllers."""
        targets = await self._controller.call("ADSModule/GetInstances")
        if not isinstance(targets, list):
            raise AmpError("Unexpected answer to GetInstances")
        instances = {}
        for target in targets:
            available = target.get("AvailableInstances") or []
            is_remote = bool(target.get("IsRemote"))
            host_id = next(
                (raw["InstanceID"] for raw in available if raw.get("Module") == "ADS"),
                None,
            )
            for raw in available:
                if raw.get("Module") == "ADS":
                    continue
                instance = _parse_instance(raw)
                instance.is_remote = is_remote
                instance.remote_host_id = host_id if is_remote else None
                instances[instance.id] = instance
        return instances

    async def fetch(self) -> AmpData:
        """Fetch the state of the controller and all instances."""
        instances = await self.list_instances()
        try:
            controller = await self._controller.status()
        except AmpPermissionError as err:
            _LOGGER.debug("No access to the controller status: %s", err)
            controller = AmpStatus()

        for gone in self._instances.keys() - instances.keys():
            del self._instances[gone]
            self._retry_login_at.pop(gone, None)

        limit = asyncio.Semaphore(MAX_PARALLEL_INSTANCES)

        async def add_details(instance: AmpInstance) -> None:
            async with limit:
                await self._add_details(instance)

        await asyncio.gather(
            *(add_details(item) for item in instances.values() if item.running)
        )
        return AmpData(controller, instances)

    async def _add_details(self, instance: AmpInstance) -> None:
        """Add what only the instance itself knows: uptime and player names.

        On failure the instance keeps the data from the controller's listing.
        """
        if time.monotonic() < self._retry_login_at.get(instance.id, 0):
            return
        endpoint = self._proxied(self._instances, instance.id)
        try:
            instance.status = await endpoint.status()
            if instance.status.players:
                users = await endpoint.call("Core/GetUserList")
                # A map of ID to name, or an empty list when nobody is online.
                instance.player_names = (
                    sorted(map(str, users.values()), key=str.casefold)
                    if isinstance(users, dict)
                    else []
                )
            else:
                instance.player_names = []
        except AmpAuthError:
            self._retry_login_at[instance.id] = time.monotonic() + LOGIN_RETRY_SECONDS
            _LOGGER.warning(
                "The AMP user may not log in to instance %s, so its uptime and"
                " player names are not available",
                instance.name,
            )
        except AmpError as err:
            _LOGGER.debug("No details for instance %s: %s", instance.name, err)

    async def start(self, instance: AmpInstance) -> None:
        """Start the game server, and first its AMP instance if that is off."""
        endpoint = self._proxied(self._instances, instance.id)
        if instance.running:
            await endpoint.command("Core/Start")
            return

        if not instance.is_remote:
            host = self._controller
        elif instance.remote_host_id:
            # The main controller would look the name up among its own instances.
            host = self._proxied(self._remote_hosts, instance.remote_host_id)
        else:
            raise AmpError("The AMP controller hosting this instance is unknown")
        await host.command("ADSModule/StartInstance", InstanceName=instance.instance_name)

        status = await self._wait_until_up(endpoint)
        # AMP may be set to start the server together with the instance.
        if status.state != "stopped":
            return
        try:
            await endpoint.command("Core/Start")
        except AmpError:
            # It may have started by itself just before.
            if (await endpoint.status()).state in DOWN_STATES:
                raise

    async def _wait_until_up(self, endpoint: _Endpoint) -> AmpStatus:
        deadline = time.monotonic() + INSTANCE_START_SECONDS
        while True:
            try:
                return await endpoint.status()
            except (AmpAuthError, AmpPermissionError):
                raise
            except AmpError as err:
                if time.monotonic() >= deadline:
                    raise AmpError(
                        "The AMP instance was started but is not responding yet"
                    ) from err
            await asyncio.sleep(INSTANCE_START_POLL_SECONDS)

    async def stop(self, instance: AmpInstance) -> None:
        """Stop the game server, leaving its AMP instance on."""
        await self._server_command(instance, "Core/Stop")

    async def restart(self, instance: AmpInstance) -> None:
        """Restart the game server."""
        await self._server_command(instance, "Core/Restart")

    async def update(self, instance: AmpInstance) -> None:
        """Update the game server software."""
        await self._server_command(instance, "Core/UpdateApplication")

    async def send_console_message(self, instance: AmpInstance, message: str) -> None:
        """Send one line to the console of the game server."""
        await self._server_command(
            instance, "Core/SendConsoleMessage", message=message
        )

    async def _server_command(
        self, instance: AmpInstance, method: str, **params: Any
    ) -> None:
        if not instance.running:
            raise AmpError("The AMP instance is offline")
        endpoint = self._proxied(self._instances, instance.id)
        await endpoint.command(method, **params)

    async def close(self) -> None:
        """Log out everywhere."""
        await asyncio.gather(
            self._controller.logout(),
            *(
                endpoint.logout()
                for endpoint in (
                    *self._instances.values(),
                    *self._remote_hosts.values(),
                )
            ),
        )
