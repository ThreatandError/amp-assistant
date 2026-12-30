from datetime import timedelta

from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from conftest import MC, NOPERM, OFF, instance
from custom_components.cubecoders_amp import async_remove_config_entry_device
from custom_components.cubecoders_amp.api import parse_uptime
from custom_components.cubecoders_amp.const import DOMAIN
from custom_components.cubecoders_amp.diagnostics import async_get_config_entry_diagnostics


@pytest.fixture
async def entry(hass, amp):
    entry = MockConfigEntry(domain=DOMAIN, data={
        "url": amp.url, "username": "ha", "password": "pw", "verify_ssl": True})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def state(hass, uid, platform="sensor"):
    entity_id = er.async_get(hass).async_get_entity_id(platform, DOMAIN, uid)
    return hass.states.get(entity_id) if entity_id else None


async def refresh(hass, entry):
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()


@pytest.mark.parametrize(("text", "expected"), [
    ("1:02:03:04", timedelta(days=1, hours=2, minutes=3, seconds=4)),
    ("1.02:03:04.5670000", timedelta(days=1, hours=2, minutes=3, seconds=4)),
    ("02:03:04", timedelta(hours=2, minutes=3, seconds=4)),
    ("0:00:00:00", None), ("junk", None), (None, None),
])
def test_uptime(text, expected):
    assert parse_uptime(text) == expected


async def test_values(hass, amp, entry, caplog):
    assert "Detected that custom integration" not in caplog.text
    assert "Detected that custom integration" not in "".join(
        r.getMessage() for r in caplog.get_records("setup"))
    players = state(hass, f"{MC}_players")
    assert players.state == "2"
    assert players.attributes["players"] == ["Alex", "steve"]
    assert players.attributes["friendly_name"] == "Survival Players online"
    assert players.attributes["unit_of_measurement"] == "players"
    assert state(hass, f"{MC}_max_players").state == "20"
    assert state(hass, f"{MC}_state").state == "ready"
    assert state(hass, f"{MC}_cpu").state == "5"
    assert float(state(hass, f"{MC}_memory").state) == 2385
    assert state(hass, f"{MC}_tps").state == "20"
    assert state(hass, f"{MC}_running", "binary_sensor").state == "on"
    age = dt_util.utcnow() - dt_util.parse_datetime(state(hass, f"{MC}_uptime").state)
    assert abs(age - timedelta(days=1, hours=2, minutes=3, seconds=4)) < timedelta(seconds=10)
    # The controller, and that its own ADS instance is not listed as a server.
    assert state(hass, f"{entry.entry_id}_total_players").state == "3"
    assert state(hass, f"{entry.entry_id}_servers_running").state == "2"
    assert float(state(hass, f"{entry.entry_id}_memory").state) == 8192
    assert state(hass, "ads-id_state") is None


async def test_offline_instance_ignores_stale_values(hass, amp, entry):
    assert state(hass, f"{OFF}_state").state == "offline"
    assert state(hass, f"{OFF}_players").state == "0"
    assert state(hass, f"{OFF}_cpu").state == "unknown"
    assert state(hass, f"{OFF}_running", "binary_sensor").state == "off"
    assert OFF not in amp.logins


async def test_refused_instance_uses_listing_and_backs_off(hass, amp, entry):
    assert state(hass, f"{NOPERM}_players").state == "1"
    assert "players" not in state(hass, f"{NOPERM}_players").attributes
    assert state(hass, f"{NOPERM}_uptime").state == "unknown"
    await refresh(hass, entry)
    assert amp.logins.count(NOPERM) == 1


async def test_sessions_reused_and_renewed(hass, amp, entry):
    await refresh(hass, entry)
    assert amp.logins.count("ads") == amp.logins.count(MC) == 1
    amp.sessions.clear()
    await refresh(hass, entry)
    assert amp.logins.count("ads") == amp.logins.count(MC) == 2
    assert state(hass, f"{MC}_players").state == "2"


async def test_uptime_jitter_and_restart(hass, amp, entry):
    before = state(hass, f"{MC}_uptime").state
    amp.status["Uptime"] = "1:02:03:14"
    await refresh(hass, entry)
    assert state(hass, f"{MC}_uptime").state == before
    amp.status["Uptime"] = "0:00:00:05"
    await refresh(hass, entry)
    assert state(hass, f"{MC}_uptime").state != before


async def test_app_stops_and_empty_server(hass, amp, entry):
    amp.status["Metrics"]["Active Users"]["RawValue"] = 0
    await refresh(hass, entry)
    assert state(hass, f"{MC}_players").attributes["players"] == []
    amp.status["State"] = 0
    await refresh(hass, entry)
    assert state(hass, f"{MC}_state").state == "stopped"
    assert state(hass, f"{MC}_uptime").state == "unknown"


async def test_instance_added_and_removed(hass, amp, entry):
    entity = er.async_get(hass).async_get(state(hass, f"{MC}_players").entity_id)
    device = dr.async_get(hass).async_get(entity.device_id)
    assert device.via_device_id == entry.runtime_data.controller_device_id
    assert not await async_remove_config_entry_device(hass, entry, device)
    amp.instances = [i for i in amp.instances if i["InstanceID"] != MC]
    amp.instances.append(instance("new-id", "Creative"))
    await refresh(hass, entry)
    assert state(hass, "new-id_players").state == "2"
    assert state(hass, f"{MC}_players").state == "unavailable"
    assert await async_remove_config_entry_device(hass, entry, device)


async def test_amp_error_then_recovery(hass, amp, entry):
    amp.list_error = {"Title": "Oops", "Message": "broken"}
    await refresh(hass, entry)
    assert state(hass, f"{MC}_players").state == "unavailable"
    amp.list_error = None
    await refresh(hass, entry)
    assert state(hass, f"{MC}_players").state == "2"


async def test_unload_logs_out(hass, amp, entry):
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.NOT_LOADED
    assert not amp.sessions


async def test_password_change_starts_reauth(hass, amp, entry):
    amp.password = "new"
    amp.sessions.clear()
    await refresh(hass, entry)
    (flow,) = hass.config_entries.flow.async_progress()
    assert flow["step_id"] == "reauth_confirm"
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"username": "ha", "password": "new"})
    assert result["reason"] == "reauth_successful"
    await hass.async_block_till_done()
    assert state(hass, f"{MC}_players").state == "2"


async def test_diagnostics_hide_secrets(hass, amp, entry):
    text = str(await async_get_config_entry_diagnostics(hass, entry))
    for secret in ("'pw'", "127.0.0.1", "steve", "'ha'"):
        assert secret not in text
