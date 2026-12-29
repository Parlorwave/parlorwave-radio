"""The DJ-enabled outputs option: GET /outputs choices map to the form,
the submit is exactly one narrow settings write, zero is valid, unknown
ids are dropped, and an unreachable inventory hides the field instead of
wiping the list. The allow-list is never stored in the entry."""

import unittest

import harness
from harness import FakeTransport, OUTPUTS, make_hass
from custom_components.parlorwave_radio.config_flow import (ParlorwaveRadioOptionsFlow,
                                                            default_output_for,
                                                            output_choices)
from custom_components.parlorwave_radio.const import (CONF_CALENDAR_ENTITIES,
                                                      CONF_DJ_OUTPUTS, CONF_WEATHER_ENTITY)

DEN, UTILITY, WEB = "media_player.den", "00000000-aaaa", "ma_web123"


class Choices(unittest.TestCase):
    def test_inventory_maps_to_value_label_pairs_with_availability(self):
        choices, enabled = output_choices({"ok": True, "outputs": OUTPUTS},
                                          {"outputs": {"enabled": [DEN]}})
        self.assertEqual([c["value"] for c in choices], [DEN, UTILITY, WEB])
        self.assertEqual(choices[0]["label"], "Den")
        self.assertEqual(choices[1]["label"], "Utility room (unavailable)")
        self.assertEqual(enabled, [DEN])

    def test_an_enabled_id_missing_from_the_inventory_is_still_offered(self):
        choices, enabled = output_choices({"ok": True, "outputs": OUTPUTS[:1]},
                                          {"outputs": {"enabled": [DEN, "ghost"]}})
        self.assertEqual([c["value"] for c in choices], [DEN, "ghost"])
        self.assertIn("not reported", choices[1]["label"])

    # Lab Alpha 5 candidate acceptance 2026-11-04, F6: the Settings speaker
    # list showed the missing speaker as "02:70:77:72:65:68 (not reported by
    # Music Assistant)". The name it was last listed under is the label.
    def test_an_enabled_id_missing_from_the_inventory_is_named_when_a_name_is_known(self):
        choices, _enabled = output_choices({"ok": True, "outputs": OUTPUTS[:1]},
                                           {"outputs": {"enabled": [DEN, "02:70:77:72:65:68"]}},
                                           {"02:70:77:72:65:68": "Rehearsal Test Speaker"})
        self.assertEqual(choices[1], {"value": "02:70:77:72:65:68",
                                      "label": "Rehearsal Test Speaker (not in Music Assistant right now)"})
        # a listed speaker keeps its listed name whatever the memory says
        choices, _enabled = output_choices({"ok": True, "outputs": OUTPUTS[:1]},
                                           {"outputs": {"enabled": [DEN]}}, {DEN: "Old name"})
        self.assertEqual(choices[0]["label"], "Den")

    def test_garbage_is_ignored(self):
        choices, enabled = output_choices({"outputs": [None, {}, {"player_id": DEN}, {"player_id": DEN}]}, {})
        self.assertEqual(choices, [{"value": DEN, "label": DEN}])
        self.assertEqual(enabled, [])


GROUP = "95525b3b-group"
INVENTORY = {"ok": True, "outputs": OUTPUTS + [
    {"player_id": GROUP, "name": "Lounge", "provider": "chromecast", "type": "group",
     "available": True, "state": "idle"},
    {"player_id": "group_asleep", "name": "Study", "provider": "chromecast",
     "type": "group", "available": False, "state": "idle"}]}


def dj(enabled=(), selected=None):
    return {"outputs": {"enabled": list(enabled), "default_request_output": selected}}


class DefaultOutputFor(unittest.TestCase):
    """F-02-01: which speaker, if any, a save of the allow-list names as the
    next station speaker. Pure; the WS and options-flow tests prove it is
    sent in the same single settings write."""

    def pick(self, chosen, settings, inventory=INVENTORY):
        return default_output_for(chosen, settings, inventory)

    def test_fewer_than_two_names_nobody(self):
        self.assertIsNone(self.pick([], dj()))
        self.assertIsNone(self.pick([WEB], dj()))
        self.assertIsNone(self.pick([WEB, WEB, " "], dj()), "one speaker, however it is spelled")

    def test_two_with_nobody_followed_name_the_first_awake_single_speaker(self):
        self.assertEqual(self.pick([DEN, WEB], dj()), DEN)
        self.assertEqual(self.pick([WEB, DEN], dj()), WEB, "the order chosen, not the listing's")

    def test_an_explicit_choice_still_chosen_is_left_alone(self):
        self.assertIsNone(self.pick([DEN, WEB], dj([DEN, WEB], WEB)))
        self.assertIsNone(self.pick([DEN, WEB, UTILITY], dj([WEB], WEB)))

    def test_the_one_speaker_already_followed_stays_followed(self):
        self.assertEqual(self.pick([DEN, WEB], dj([WEB])), WEB)
        # asleep is not gone: the station does not move off it for that
        self.assertEqual(self.pick([DEN, UTILITY], dj([UTILITY])), UTILITY)

    def test_an_unticked_selection_moves_to_the_first_awake_single_speaker(self):
        self.assertEqual(self.pick([UTILITY, WEB], dj([DEN, UTILITY, WEB], DEN)), WEB)

    def test_asleep_and_unlisted_speakers_are_never_newly_picked(self):
        self.assertEqual(self.pick(["ghost", UTILITY, WEB], dj()), WEB)
        self.assertIsNone(self.pick(["ghost", UTILITY], dj()))
        self.assertIsNone(self.pick([DEN, WEB], dj(), {"ok": True, "outputs": []}),
                          "no listing: nothing is known to be awake")

    def test_a_single_speaker_beats_a_group_and_a_group_is_never_named(self):
        # NMD-02 (Carbon High): the selection is where the next station
        # starts, and a station never starts on a group -- nor on its
        # speakers while the group is named. A group is never chosen for the
        # owner: with no awake single speaker, nobody is named.
        self.assertEqual(self.pick([GROUP, WEB], dj()), WEB)
        self.assertIsNone(self.pick(["group_asleep", GROUP], dj()), "was GROUP before NMD-02")
        self.assertIsNone(self.pick(["group_asleep", UTILITY], dj()))

    def test_asleep_single_speakers_and_an_awake_group_name_nobody_until_one_wakes(self):
        # NMD-02 scenario B: the Cast speakers asleep at that moment, the
        # Cast group awake -- then a speaker wakes
        self.assertIsNone(self.pick([GROUP, UTILITY], dj()))
        awake = {"ok": True, "outputs": [dict(o, available=True) if o["player_id"] == UTILITY
                                         else o for o in INVENTORY["outputs"]]}
        self.assertEqual(self.pick([GROUP, UTILITY], dj(), awake), UTILITY)

    def test_a_followed_group_is_not_carried_over_but_a_chosen_one_is_kept(self):
        # the ONE previously enabled output was a group: adding a speaker
        # names the speaker, never the group
        self.assertEqual(self.pick([GROUP, WEB], dj([GROUP])), WEB)
        self.assertIsNone(self.pick([GROUP, UTILITY], dj([GROUP])))
        # a group the owner picked on purpose, still chosen, is left alone
        self.assertIsNone(self.pick([GROUP, WEB], dj([GROUP, WEB], GROUP)))

    def test_malformed_settings_or_listing_never_raise(self):
        self.assertEqual(self.pick([DEN, WEB], None), DEN)
        self.assertEqual(self.pick([DEN, WEB], {"outputs": None}), DEN)
        self.assertIsNone(self.pick([DEN, WEB], dj(), None))
        self.assertEqual(self.pick([DEN, WEB], dj(), {"outputs": [None, {}, {"player_id": WEB}]}), WEB)


def field(form, key):
    for marker in form["data_schema"].schema:
        if getattr(marker, "schema", marker) == key:
            return marker, form["data_schema"].schema[marker]
    return None, None


class OptionsFlowTests(unittest.IsolatedAsyncioTestCase):
    async def flow(self, transport, loaded=True):
        hass, entry = make_hass(transport)
        if loaded:
            await hass.config_entries.async_setup(entry.entry_id)
        f = ParlorwaveRadioOptionsFlow()
        f.hass, f.config_entry = hass, entry
        return f, hass, entry

    async def test_the_form_offers_ma_outputs_with_the_current_selection(self):
        f, hass, entry = await self.flow(FakeTransport(enabled=[DEN, WEB]))
        form = await f.async_step_init()
        self.assertEqual(form["type"], "form")
        marker, sel = field(form, CONF_DJ_OUTPUTS)
        self.assertIsNotNone(marker)
        self.assertEqual(marker.description, {"suggested_value": [DEN, WEB]})
        self.assertTrue(sel.config["multiple"])
        self.assertEqual([o["value"] for o in sel.config["options"]], [DEN, UTILITY, WEB])
        for key in (CONF_WEATHER_ENTITY, CONF_CALENDAR_ENTITIES):
            self.assertIsNotNone(field(form, key)[0])

    async def test_submit_is_exactly_one_settings_write(self):
        t = FakeTransport(enabled=[DEN])
        f, hass, entry = await self.flow(t)
        before = len(t.calls)
        result = await f.async_step_init({CONF_DJ_OUTPUTS: [UTILITY, WEB],
                                          CONF_WEATHER_ENTITY: "weather.home",
                                          CONF_CALENDAR_ENTITIES: ["calendar.a"]})
        self.assertEqual(result["type"], "create_entry")
        writes = [c for c in t.calls[before:] if c["method"] != "GET"]
        # F-02-01: DEN, the one speaker being followed, is unticked and two
        # are left with nobody selected. Before, that left the DJ following
        # nobody ("selection untouched"). The same single write now names
        # the first awake one; UTILITY is asleep.
        self.assertEqual(writes, [{"method": "PUT", "path": "/settings/dj",
                                   "json": {"outputs": {"enabled": [UTILITY, WEB],
                                                        "default_request_output": WEB}},
                                   "headers": {"X-Api-Key": "k"}}])
        self.assertEqual(t.dj["outputs"]["enabled"], [UTILITY, WEB], "persisted, multiple")
        self.assertEqual(t.dj["outputs"]["default_request_output"], WEB)
        # the entry's options hold the context sources and the Voice Control
        # choice (off unless ticked) ONLY
        self.assertEqual(result["data"], {CONF_WEATHER_ENTITY: "weather.home",
                                          CONF_CALENDAR_ENTITIES: ["calendar.a"],
                                          "voice_control": False})

    async def test_submit_never_overrides_the_owners_selection(self):
        t = FakeTransport(enabled=[DEN, WEB], selected=WEB)
        f, *_ = await self.flow(t)
        before = len(t.calls)
        await f.async_step_init({CONF_DJ_OUTPUTS: [DEN, UTILITY, WEB]})
        writes = [c["json"] for c in t.calls[before:] if c["method"] != "GET"]
        self.assertEqual(writes, [{"outputs": {"enabled": [DEN, UTILITY, WEB]}}])
        self.assertEqual(t.dj["outputs"]["default_request_output"], WEB)

    async def test_zero_outputs_is_valid_and_written(self):
        t = FakeTransport(enabled=[DEN])
        f, *_ = await self.flow(t)
        result = await f.async_step_init({CONF_DJ_OUTPUTS: []})
        self.assertEqual(result["type"], "create_entry")
        self.assertEqual(t.dj["outputs"]["enabled"], [])

    async def test_only_offered_ma_output_ids_are_accepted(self):
        t = FakeTransport(enabled=[DEN])
        f, *_ = await self.flow(t)
        await f.async_step_init({CONF_DJ_OUTPUTS: [DEN, "media_player.tv_not_ma", ""]})
        self.assertEqual(t.dj["outputs"]["enabled"], [DEN])

    async def test_an_unreachable_inventory_hides_the_field_and_never_wipes(self):
        t = FakeTransport(enabled=[DEN, WEB], ma_ok=False)
        f, *_ = await self.flow(t)
        form = await f.async_step_init()
        self.assertIsNone(field(form, CONF_DJ_OUTPUTS)[0])
        self.assertIsNotNone(field(form, CONF_WEATHER_ENTITY)[0])
        result = await f.async_step_init({CONF_WEATHER_ENTITY: "weather.home"})
        self.assertEqual(result["type"], "create_entry")
        self.assertEqual([c for c in t.calls if c["method"] == "PUT"], [])
        self.assertEqual(t.dj["outputs"]["enabled"], [DEN, WEB])

    async def test_a_refused_write_shows_an_error_and_creates_nothing(self):
        t = FakeTransport(enabled=[DEN], put_status=422)
        f, *_ = await self.flow(t)
        result = await f.async_step_init({CONF_DJ_OUTPUTS: [WEB]})
        self.assertEqual(result["type"], "form")
        self.assertEqual(result["errors"], {"base": "outputs_write_failed"})
        self.assertEqual(t.dj["outputs"]["enabled"], [DEN])

    async def test_the_flow_works_while_the_entry_is_not_loaded(self):
        t = FakeTransport(enabled=[])
        f, *_ = await self.flow(t, loaded=False)
        form = await f.async_step_init()
        self.assertIsNotNone(field(form, CONF_DJ_OUTPUTS)[0])
        await f.async_step_init({CONF_DJ_OUTPUTS: [DEN]})
        self.assertEqual(t.dj["outputs"]["enabled"], [DEN])


if __name__ == "__main__":
    unittest.main()
