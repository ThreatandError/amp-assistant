import pytest

from custom_components.cubecoders_amp.config_flow import normalize_url
from custom_components.cubecoders_amp.const import DOMAIN


async def submit(hass, url, password="pw"):
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert flow["type"] == "form"
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], {
        "url": url, "username": "ha", "password": password, "verify_ssl": False})
    await hass.async_block_till_done()
    return result


def test_normalize_url():
    assert normalize_url(" 10.0.0.1:8080/ ") == "http://10.0.0.1:8080"
    assert normalize_url("https://u:p@amp.lan/x/?a=1#b") == "https://amp.lan/x"
    for bad in ("ftp://x", "http://", ""):
        with pytest.raises(ValueError):
            normalize_url(bad)


async def test_success_duplicate_and_reconfigure(hass, amp):
    result = await submit(hass, amp.url + "/")
    assert result["type"] == "create_entry"
    assert result["data"]["url"] == amp.url
    assert (await submit(hass, amp.url))["reason"] == "already_configured"
    entry = result["result"]
    flow = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "reconfigure", "entry_id": entry.entry_id})
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], {
        "url": amp.url, "username": "other", "password": "pw", "verify_ssl": True})
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert entry.data["username"] == "other"


async def test_errors(hass, amp):
    assert (await submit(hass, amp.url, "bad"))["errors"] == {"base": "invalid_auth"}
    assert (await submit(hass, "ftp://x"))["errors"] == {"url": "invalid_url"}
    assert (await submit(hass, "http://127.0.0.1:1"))["errors"] == {"base": "cannot_connect"}
    amp.list_error = {"Title": "Unauthorized Access", "Message": "requires X"}
    assert (await submit(hass, amp.url))["errors"] == {"base": "missing_permission"}
    amp.list_error = {"Title": "Not Found", "Message": "no such method"}
    assert (await submit(hass, amp.url))["errors"] == {"base": "not_a_controller"}
    amp.redirect = "https://elsewhere.invalid/"
    assert (await submit(hass, amp.url))["errors"] == {"base": "cannot_connect"}
