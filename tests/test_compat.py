"""The add-on and the integration are judged by contract level, not release.

From 0.7.0 the two are updated separately -- the integration from the
Marketplace, the add-on from the add-on store -- in either order, and a
maintenance release may update only one of them. Alpha 5 and Alpha 6 warned
whenever the two releases differed at all, which would put a warning on every
installation after any one-sided release. This pins the rule that replaced it
(compat.py): a warning only when the contracts do not overlap, saying which
piece to update, and nothing at all when the add-on cannot be judged.

The installations that exist today are the first rows: an Alpha 6 add-on
reports `0.1.0-alpha.6` and no level.
"""

import unittest

import harness  # noqa: F401  -- puts the fakes and the package on sys.path

from custom_components.parlorwave_radio import compat
from custom_components.parlorwave_radio.compat import (
    ADDON_TOO_OLD, INTEGRATION_TOO_OLD, OK, UNKNOWN, judge)


def report(**fields):
    body = {"ok": True, "instance_id": "f1e2d3c4b5a6978877665544332211aa",
            "service": "ParlorWave Radio", "deployment": "addon"}
    body.update(fields)
    return body


class TheLevelsOfThisRelease(unittest.TestCase):

    def test_this_integration_needs_a_levelled_add_on(self):
        # 0.7.0 is the first levelled release; an Alpha 5/6 add-on (level 1)
        # does not have what it calls.
        self.assertEqual(compat.API_LEVEL, 2)
        self.assertEqual(compat.ADDON_API_MIN, 2)
        self.assertLess(compat.LEGACY_API_LEVEL, compat.ADDON_API_MIN)


class LegacyInstallations(unittest.TestCase):
    """Add-ons from before levels: Alpha 5 and Alpha 6."""

    def test_an_alpha_6_add_on_is_too_old_for_this_integration(self):
        v = judge(report(version="0.1.0-alpha.6"))
        self.assertEqual(v.kind, ADDON_TOO_OLD)
        self.assertEqual(v.addon_version, "0.1.0-alpha.6")
        self.assertEqual(v.addon_api, compat.LEGACY_API_LEVEL)

    def test_an_alpha_5_add_on_too(self):
        self.assertEqual(judge(report(version="0.1.0-alpha.5")).kind, ADDON_TOO_OLD)

    def test_a_backend_that_reports_no_release_cannot_be_judged(self):
        self.assertEqual(judge(report()).kind, UNKNOWN)
        self.assertEqual(judge(report(version="")).kind, UNKNOWN)
        self.assertEqual(judge(report(version=None)).kind, UNKNOWN)

    def test_an_unlevelled_development_build_cannot_be_judged(self):
        for version in ("0.1.0-alpha.1-dev.3", "0.0.0-dev", "0.0.0"):
            with self.subTest(version=version):
                self.assertEqual(judge(report(version=version)).kind, UNKNOWN)

    def test_nothing_reported_at_all(self):
        self.assertEqual(judge(None).kind, UNKNOWN)
        self.assertEqual(judge({}).kind, UNKNOWN)
        self.assertEqual(judge("not a dict").kind, UNKNOWN)


class LevelledAddOns(unittest.TestCase):

    def test_the_same_level_is_compatible_whatever_the_releases(self):
        for version in ("0.7.0", "0.7.1", "0.7.9", "0.8.0", "", "0.0.0-dev"):
            with self.subTest(version=version):
                self.assertEqual(judge(report(version=version, api=2, api_min=2)).kind, OK)

    def test_a_newer_add_on_that_still_serves_this_level_is_compatible(self):
        self.assertEqual(judge(report(version="0.9.0", api=4, api_min=2)).kind, OK)

    def test_a_newer_add_on_that_no_longer_serves_this_level(self):
        v = judge(report(version="0.9.0", api=4, api_min=3))
        self.assertEqual(v.kind, INTEGRATION_TOO_OLD)
        self.assertEqual((v.addon_version, v.addon_api), ("0.9.0", 4))

    def test_a_levelled_add_on_below_what_this_integration_needs(self):
        # (A level-1 add-on that reports a level does not exist; the rule
        # holds for any level below ADDON_API_MIN.)
        self.assertEqual(judge(report(version="0.6.5", api=1, api_min=1)).kind,
                         ADDON_TOO_OLD)

    def test_an_add_on_that_names_no_floor_serves_every_integration(self):
        self.assertEqual(judge(report(version="0.7.0", api=2)).kind, OK)

    def test_a_level_that_is_not_a_positive_whole_number_is_not_one(self):
        for bad in (0, -1, "2", 2.0, True, None, [2]):
            with self.subTest(api=bad):
                self.assertEqual(judge(report(version="0.7.0", api=bad, api_min=2)).kind,
                                 UNKNOWN)
            with self.subTest(api_min=bad):
                self.assertEqual(judge(report(version="0.7.0", api=2, api_min=bad)).kind,
                                 UNKNOWN)


class BothUpgradeOrders(unittest.TestCase):
    """From an Alpha 6 pair to a 0.7 pair, one piece at a time.

    The Alpha 6 integration's own check (an exact release match) is what
    users see when the add-on goes first; it is frozen in their installation
    and not judged here. This integration's half is."""

    def test_integration_first_asks_for_the_add_on_then_is_satisfied(self):
        self.assertEqual(judge(report(version="0.1.0-alpha.6")).kind, ADDON_TOO_OLD)
        self.assertEqual(judge(report(version="0.7.0", api=2, api_min=2)).kind, OK)

    def test_a_maintenance_release_of_either_piece_raises_nothing(self):
        self.assertEqual(judge(report(version="0.7.1", api=2, api_min=2)).kind, OK)
        self.assertEqual(judge(report(version="0.7.0", api=2, api_min=2)).kind, OK)


if __name__ == "__main__":
    unittest.main()
