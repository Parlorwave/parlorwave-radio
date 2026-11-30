"""Featured Stories are not offered on a public installation (Owner decision
2026-11-18, Alpha 5 item 3): nothing the integration ships -- no entity,
service, websocket command, translation or panel control -- reaches the
story rollout gate or the editorial ledger. Those stay operator-only, behind
the add-on's API key, which is how an operator uses them; the backend side is
pinned by backend tests/test_public_stories_off.py.

The one shipped mention allowed is the RB-09 cleanup that REMOVES alpha.4's
retired "Music stories" switch (`_dj_stories` in __init__.py).
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "custom_components" / "parlorwave_radio"

#: What would put a story control in a listener's hands.
FORBIDDEN = re.compile(r"stories_rollout|stories_enabled|/dj/stories|story_ledger|"
                       r"set_dj_stories|DjStoriesSwitch", re.IGNORECASE)


def shipped_files():
    for p in sorted(ROOT.rglob("*")):
        if p.is_file() and p.suffix in (".py", ".js", ".json", ".yaml", ".yml"):
            yield p


class NoPublicStoryControls(unittest.TestCase):

    def test_the_tree_is_there(self):
        names = {p.name for p in shipped_files()}
        for expected in ("switch.py", "api.py", "services.yaml", "parlorwave-radio-panel.js"):
            self.assertIn(expected, names)

    def test_nothing_shipped_reaches_the_story_gate_or_the_ledger(self):
        hits = []
        for p in shipped_files():
            for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
                if FORBIDDEN.search(line):
                    hits.append(f"{p.relative_to(ROOT)}:{n}: {line.strip()[:120]}")
        self.assertEqual(hits, [], "a story control reached the public integration:\n" + "\n".join(hits))

    def test_the_only_stories_unique_id_is_the_rb09_cleanup(self):
        # an entity key or unique_id literal -- "dj_stories" or f"..._dj_stories"
        # -- not prose that names the retired switch
        keyed = re.compile(r"""["']dj_stories["']|_dj_stories["']""")
        uses = [(p.name, line.strip()) for p in shipped_files()
                for line in p.read_text(encoding="utf-8").splitlines() if keyed.search(line)]
        self.assertTrue(uses, "the RB-09 cleanup of the retired switch is gone")
        self.assertEqual({name for name, _ in uses}, {"__init__.py"}, uses)


if __name__ == "__main__":
    unittest.main()
