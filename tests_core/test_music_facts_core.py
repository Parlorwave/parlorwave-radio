"""Music facts on a REAL core (Alpha 5, B1): the switch exists after a
discovered install, reads the service's dj.nuggets, and Home Assistant's own
switch services write exactly {"nuggets": "talk"} / {"nuggets": "off"}."""

from homeassistant.config_entries import SOURCE_HASSIO
from homeassistant.helpers import entity_registry as er

from test_smoke import DOMAIN, announcement


async def _install(hass):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_HASSIO}, data=announcement())
    await hass.config_entries.flow.async_configure(result["flow_id"], {})
    await hass.async_block_till_done()
    return hass.config_entries.async_entries(DOMAIN)[0]


def _facts_entity(hass, entry):
    ids = [e.entity_id for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
           if e.unique_id == f"{entry.entry_id}_music_facts"]
    assert len(ids) == 1, ids
    return ids[0]


async def test_the_switch_reads_and_writes_dj_nuggets(hass, backend):
    backend.dj["nuggets"] = "off"
    entry = await _install(hass)
    eid = _facts_entity(hass, entry)
    assert hass.states.get(eid).state == "off"
    assert not any("stories" in e.unique_id for e in
                   er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id))

    await hass.services.async_call("switch", "turn_on", {"entity_id": eid}, blocking=True)
    await hass.async_block_till_done()
    assert backend.dj_puts == [{"nuggets": "talk"}]
    assert hass.states.get(eid).state == "on"

    await hass.services.async_call("switch", "turn_off", {"entity_id": eid}, blocking=True)
    await hass.async_block_till_done()
    assert backend.dj_puts == [{"nuggets": "talk"}, {"nuggets": "off"}]
    assert hass.states.get(eid).state == "off"
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


async def test_an_older_service_is_unknown_and_floor_is_kept(hass, backend):
    entry = await _install(hass)            # the fake reports no nuggets at all
    eid = _facts_entity(hass, entry)
    assert hass.states.get(eid).state == "unknown"
    backend.dj["nuggets"] = "floor"
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(eid).state == "on"
    await hass.services.async_call("switch", "turn_on", {"entity_id": eid}, blocking=True)
    await hass.async_block_till_done()
    assert backend.dj_puts == [], "floor was rewritten"
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
