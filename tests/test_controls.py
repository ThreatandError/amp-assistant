"""Controlling servers. The mock records every command it accepts."""

from homeassistant.core import Context
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError, Unauthorized
from homeassistant.helpers import entity_registry as er
import pytest

from conftest import MC, NOPERM, OFF, instance
from custom_components.cubecoders_amp import api
from custom_components.cubecoders_amp.const import DOMAIN
from test_integration import entry, refresh, state  # noqa: F401


@pytest.fixture(autouse=True)
def fast_polling(monkeypatch):
    monkeypatch.setattr(api, "INSTANCE_START_POLL_SECONDS", 0.01)


async def press(hass, uid):
    await hass.services.async_call(
        "button", "press", {"entity_id": state(hass, uid, "button").entity_id}, blocking=True)


def device_id(hass, iid):
    entity_id = state(hass, f"{iid}_state").entity_id
    return er.async_get(hass).async_get(entity_id).device_id


async def send(hass, devices, message, **kwargs):
    await hass.services.async_call(
        DOMAIN, "send_console_message", {"device_id": devices, "message": message},
        blocking=True, **kwargs)


@pytest.mark.parametrize(("key", "method"), [
    ("start", "Start"), ("stop", "Stop"), ("restart", "Restart"), ("update", "UpdateApplication")])
async def test_buttons(hass, amp, entry, key, method):  # noqa: F811
    await press(hass, f"{MC}_{key}")
    assert amp.commands == [(MC, method, {})]


async def test_dead_session_runs_command_once(hass, amp, entry):  # noqa: F811
    amp.sessions.clear()
    await press(hass, f"{MC}_restart")
    assert amp.commands == [(MC, "Restart", {})]


async def test_state_refreshes_after_command(hass, amp, entry):  # noqa: F811
    amp.status["State"] = 40
    await press(hass, f"{MC}_stop")
    await hass.async_block_till_done()
    assert state(hass, f"{MC}_state").state == "stopping"


async def test_refusals_are_shown(hass, amp, entry):  # noqa: F811
    amp.refuse = "Already running"
    with pytest.raises(HomeAssistantError, match="Survival: Already running"):
        await press(hass, f"{MC}_start")
    with pytest.raises(HomeAssistantError, match="may not log in"):
        await press(hass, f"{NOPERM}_start")
    assert amp.commands == []


async def test_offline_instance_buttons(hass, amp, entry):  # noqa: F811
    for key in ("stop", "restart", "update"):
        assert state(hass, f"{OFF}_{key}", "button").state == "unavailable"
    assert state(hass, f"{OFF}_start", "button").state != "unavailable"


@pytest.mark.parametrize("autostart", [False, True])
async def test_start_offline_instance(hass, amp, entry, autostart):  # noqa: F811
    amp.boot_failures = 3
    amp.autostart = autostart
    await press(hass, f"{OFF}_start")
    expected = [("ads", "StartInstance", {"InstanceName": "Old01"})]
    if not autostart:
        expected.append((OFF, "Start", {}))
    assert amp.commands == expected


async def test_instance_that_never_comes_up(hass, amp, entry, monkeypatch):  # noqa: F811
    monkeypatch.setattr(api, "INSTANCE_START_SECONDS", 0.05)
    amp.boot_failures = 10_000
    with pytest.raises(HomeAssistantError, match="not responding yet"):
        await press(hass, f"{OFF}_start")


async def test_same_name_on_remote_host_goes_to_that_host(hass, amp, entry):  # noqa: F811
    amp.remote_instances = [
        instance("remote-ads", "ADS", module="ADS"), instance("remote-id", "Old", running=False)]
    await refresh(hass, entry)
    await press(hass, "remote-id_start")
    assert amp.commands[0] == ("remote-ads", "StartInstance", {"InstanceName": "Old01"})
    assert all(target != "ads" for target, *_ in amp.commands)


async def test_console(hass, amp, entry, hass_read_only_user):  # noqa: F811
    survival = device_id(hass, MC)
    await send(hass, survival, " say Hello \n")
    assert amp.commands == [(MC, "SendConsoleMessage", {"message": "say Hello"})]
    amp.commands.clear()
    for bad in ("", "say hi\nstop", "say hi\rstop"):
        with pytest.raises(ServiceValidationError):
            await send(hass, survival, bad)
    # One wrong device means nothing is sent anywhere.
    with pytest.raises(ServiceValidationError):
        await send(hass, [survival, "nonsense"], "say hi")
    with pytest.raises(Unauthorized):
        await send(hass, survival, "op me", context=Context(user_id=hass_read_only_user.id))
    with pytest.raises(HomeAssistantError, match="offline"):
        await send(hass, device_id(hass, OFF), "say hi")
    assert amp.commands == []


async def test_console_failure_does_not_stop_other_servers(hass, amp, entry):  # noqa: F811
    with pytest.raises(HomeAssistantError, match="Private"):
        await send(hass, [device_id(hass, NOPERM), device_id(hass, MC)], "say hi")
    assert amp.commands == [(MC, "SendConsoleMessage", {"message": "say hi"})]
