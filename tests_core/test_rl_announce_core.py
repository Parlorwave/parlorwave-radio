"""R-B1 on a REAL core (Lab HA OS rehearsal, 11-18): the Request Line's
announcement commands through Home Assistant's own websocket -- its real
message schema, its real `id` handling -- not the stdlib harness.

Home Assistant's websocket owns `id`: every message carries its own integer
message id (home-assistant-js-websocket sets it, overwriting anything a
caller put there). A command schema that declares `id` replaces that rule,
so the core refuses every message before the handler runs:
"invalid_format: expected str at 'id'. Got 49". The panel's status read did
exactly that from ba01631 (Delta 2) until this fix."""

import voluptuous as vol
from homeassistant.components.websocket_api.const import DOMAIN as WS_DOMAIN
from homeassistant.config_entries import SOURCE_HASSIO

from test_smoke import DOMAIN, announcement

OID = "0123456789abcdef"
RID = "rl-0123456789abcdef"


async def _install(hass):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_HASSIO}, data=announcement())
    await hass.config_entries.flow.async_configure(result["flow_id"], {})
    await hass.async_block_till_done()


async def test_the_status_read_reaches_the_add_on_through_the_real_websocket(hass, hass_ws_client, backend):
    await _install(hass)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": f"{DOMAIN}/announce_request_status",
                                    "announcement_id": OID})
    msg = await client.receive_json()
    assert msg["success"], msg
    assert msg["result"]["id"] == OID
    assert msg["result"]["phase"] == "queued"
    assert "payload" not in msg["result"]
    assert ("GET", f"/announcements/request/{OID}") in backend.calls


async def test_a_bad_announcement_id_is_refused_by_the_core_not_sent(hass, hass_ws_client, backend):
    await _install(hass)
    client = await hass_ws_client(hass)
    for bad in ("../../dj/status", "0123456789ABCDEF", "abc"):
        await client.send_json_auto_id({"type": f"{DOMAIN}/announce_request_status",
                                        "announcement_id": bad})
        msg = await client.receive_json()
        assert not msg["success"] and msg["error"]["code"] == "invalid_format", msg
    assert not any(p.startswith("/announcements/request/") for _m, p in backend.calls)


async def test_the_typed_announcement_is_queued_through_the_real_websocket(hass, hass_ws_client, backend):
    await _install(hass)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": f"{DOMAIN}/announce_request",
                                    "text": "Dinner's ready", "request_id": RID})
    msg = await client.receive_json()
    assert msg["success"], msg
    assert msg["result"]["phase"] == "queued"
    assert backend.request_posts == [{"text": "Dinner's ready", "request_id": RID}]


async def test_no_command_of_ours_takes_the_message_id(hass, backend):
    """Every registered parlorwave_radio/* schema must accept the core's own
    integer message id. The real core keeps (handler, schema) per command."""
    await _install(hass)
    ours = {name: entry for name, entry in hass.data[WS_DOMAIN].items()
            if str(name).startswith(f"{DOMAIN}/")}
    assert len(ours) > 40, sorted(ours)
    for name, (_handler, schema) in ours.items():
        if not isinstance(schema, vol.Schema):
            continue
        for key, validator in schema.schema.items():
            if str(getattr(key, "schema", key)) == "id":
                vol.Schema({key: validator}, extra=vol.ALLOW_EXTRA)({"id": 49})  # raises if it collides
