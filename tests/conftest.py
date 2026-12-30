"""A mock AMP server speaking real HTTP, modelled on AMP's documented answers."""

import copy

from aiohttp import web
import pytest

MC, OFF, NOPERM = "mc-id", "off-id", "noperm-id"


def metric(value, maximum=100, units="%"):
    return {"RawValue": value, "MaxValue": maximum, "Percent": 0, "Units": units}


def instance(iid, name, running=True, module="Minecraft"):
    return {
        "InstanceID": iid, "InstanceName": name + "01", "FriendlyName": name,
        "Module": module, "Running": running, "AppState": 20,
        "AMPVersion": {"Major": 2, "Minor": 8, "Build": 0, "Revision": 8},
        "Metrics": {
            "CPU Usage": metric(5), "Memory Usage": metric(2385, 4096, "MB"),
            "Active Users": metric(1, 20, ""), "TPS": metric(20, 20, "TPS"),
        },
    }


class MockAmp:
    def __init__(self):
        self.password = "pw"
        self.instances = [
            instance("ads-id", "ADS", module="ADS"),
            instance(MC, "Survival"),
            instance(OFF, "Old", running=False),
            instance(NOPERM, "Private"),
        ]
        self.status = {
            "State": 20, "Uptime": "1:02:03:04",
            "Metrics": copy.deepcopy(self.instances[1]["Metrics"]),
        }
        self.status["Metrics"]["Active Users"]["RawValue"] = 2
        self.users = {"uuid-1": "steve", "uuid-2": "Alex"}
        self.sessions = {}
        self.logins = []
        self.logouts = 0
        self.redirect = None
        self.list_error = None
        self.commands = []
        self.refuse = None
        self.remote_instances = []
        self.boot_failures = 0
        self.autostart = False

    async def handle(self, request):
        assert request.headers["Accept"] == "application/json"
        if self.redirect:
            raise web.HTTPFound(self.redirect)
        parts = request.path.strip("/").split("/")
        target = "ads"
        if parts[1:3] == ["ADSModule", "Servers"]:
            target, parts = parts[3], parts[4:]
        method = parts[-1]
        body = await request.json()
        if self.boot_failures and target != "ads" and target == OFF:
            self.boot_failures -= 1
            return web.json_response({
                "Title": "Instance Unavailable", "Message": "not available at this time"})
        if method == "Login":
            self.logins.append(target)
            if body["password"] != self.password or target == NOPERM:
                return web.json_response({"success": False, "result": 0, "resultReason": ""})
            session = f"{target}-{len(self.logins)}"
            self.sessions[session] = target
            return web.json_response({"success": True, "result": 10, "sessionID": session})
        is_action = method in ("Start", "Restart", "UpdateApplication", "StartInstance")
        if self.sessions.get(body.get("SESSIONID")) != target and is_action:
            return web.json_response({
                "Status": False, "Reason": "This requires the Session.Exists permission."})
        if self.sessions.get(body.get("SESSIONID")) != target:
            return web.json_response({
                "Title": "Unauthorized Access",
                "Message": "This method requires the Session.Exists permission.",
            })
        if method == "Logout":
            self.logouts += 1
            del self.sessions[body["SESSIONID"]]
            return web.json_response(None)
        if method == "GetInstances":
            if self.list_error:
                return web.json_response(self.list_error)
            return web.json_response([
                {"Id": 1, "IsRemote": False, "AvailableInstances": self.instances},
                {"Id": 2, "IsRemote": True, "AvailableInstances": self.remote_instances},
            ])
        if is_action or method in ("Stop", "SendConsoleMessage"):
            if self.refuse:
                return web.json_response({"Status": False, "Reason": self.refuse})
            params = {k: v for k, v in body.items() if k != "SESSIONID"}
            self.commands.append((target, method, params))
            if method == "StartInstance":
                for item in self.instances + self.remote_instances:
                    if item["InstanceName"] == params["InstanceName"]:
                        item["Running"] = True
                self.status["State"] = 10 if self.autostart else 0
            return web.json_response({"Status": True} if is_action else None)
        if method == "GetStatus":
            if target == "ads":
                return web.json_response({
                    "State": 20, "Uptime": "3.00:00:00",
                    "Metrics": {"CPU Usage": metric(12), "Memory Usage": metric(8, 32, "GB")},
                })
            return web.json_response(self.status)
        if method == "GetUserList":
            return web.json_response(self.users or [])
        raise web.HTTPNotFound


@pytest.fixture(autouse=True)
def _custom(enable_custom_integrations, socket_enabled):
    """Load custom_components and allow connections to 127.0.0.1."""


@pytest.fixture
async def amp(aiohttp_server):
    mock = MockAmp()
    app = web.Application()
    app.router.add_post("/{path:.*}", mock.handle)
    server = await aiohttp_server(app)
    mock.url = f"http://127.0.0.1:{server.port}"
    return mock


@pytest.fixture(autouse=True)
def mock_bluetooth_adapters():
    """Replace the plugin's Bluetooth fixture, which breaks on some versions."""
