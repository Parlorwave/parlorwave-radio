"""F-02-04: switching the DJ on is visible in Settings at once.

Settings' last setup step ("The DJ is switched on") reads the health
report, which the coordinator keeps for HEALTH_TTL_S. The DJ switch wrote
the setting and refreshed, but the refresh reused the cached report, so
Settings said "Next, switch the DJ on" for up to a minute after it was
(52 s measured in the HA OS rehearsal). The DJ switch now expires the
report before its refresh, as the Output select and the speaker save do.
A switch whose setting the report does not carry leaves it alone: a fresh
report is another round of the backend's live probes.
"""

import asyncio
import unittest

import harness
from harness import FakeTransport, make_hass
import custom_components.parlorwave_radio as integration
from custom_components.parlorwave_radio.switch import DjEnabledSwitch, DjSpeechSwitch


def health_reads(transport):
    return transport.count("GET", "/health/problems")


class TheDjSwitchAsksForAFreshReport(unittest.TestCase):
    def setUp(self):
        self.transport = FakeTransport(enabled=["media_player.den"])
        self.hass, self.entry = make_hass(self.transport)
        asyncio.run(integration.async_setup_entry(self.hass, self.entry))
        self.co = harness.coordinator_of(self.hass, self.entry)
        self.assertEqual(health_reads(self.transport), 1, "the first refresh read it")

    def flip(self, cls, on=True):
        switch = cls(self.co, self.entry.entry_id)
        asyncio.run(switch.async_turn_on() if on else switch.async_turn_off())

    def test_switching_the_dj_on_or_off_refreshes_with_a_new_report(self):
        self.flip(DjEnabledSwitch, True)
        self.assertEqual(health_reads(self.transport), 2)
        self.flip(DjEnabledSwitch, False)
        self.assertEqual(health_reads(self.transport), 3)

    def test_a_switch_the_report_does_not_carry_keeps_the_cached_one(self):
        self.flip(DjSpeechSwitch, True)
        self.assertEqual(health_reads(self.transport), 1)

    def test_a_refused_write_expires_nothing(self):
        self.transport.put_status = 500
        with self.assertRaises(Exception):
            self.flip(DjEnabledSwitch, True)
        # the refusal raises before any refresh; the NEXT ordinary poll is
        # what would re-read an expired report
        asyncio.run(self.co.async_refresh())
        self.assertEqual(health_reads(self.transport), 1, "the cached report stands")


if __name__ == "__main__":
    unittest.main()
