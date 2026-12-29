"""Is the add-on answering this integration one it can work with?

The integration and the add-on are updated separately (the Marketplace and
the add-on store), in either order, so for a while they can be on different
releases. That is fine as long as they speak an overlapping contract. The
add-on reports, on /instance:

- ``version``: its release (absent on a backend from before reporting);
- ``api``: the contract level it implements (absent before levels: Alpha 5
  and Alpha 6, which are level 1);
- ``api_min``: the oldest integration contract it still serves.

This integration speaks ``API_LEVEL`` and needs an add-on of at least
``ADDON_API_MIN``. Nothing here imports Home Assistant: it is a pure
judgement, tested on its own (tests/test_compat.py) and used by __init__.py.
The add-on's half is its ``api_contract.py``.
"""
from __future__ import annotations

from dataclasses import dataclass

#: The contract this integration speaks.
API_LEVEL = 2
#: The oldest add-on contract this integration works with.
ADDON_API_MIN = 2
#: An add-on that reports a release but no level: Alpha 5 and Alpha 6.
LEGACY_API_LEVEL = 1

OK = "ok"
UNKNOWN = "unknown"                     # cannot be judged: say nothing
ADDON_TOO_OLD = "addon_too_old"         # update the add-on
INTEGRATION_TOO_OLD = "integration_too_old"  # update the integration


@dataclass(frozen=True)
class Verdict:
    kind: str
    addon_version: str = ""
    addon_api: int | None = None


def is_development(version: str) -> bool:
    return "-dev" in version or version.startswith("0.0.0")


def _level(value: object) -> int | None:
    """A contract level is a positive whole number; anything else is not one."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        return None
    return value


def judge(reported: dict | None) -> Verdict:
    """Judge what the add-on reported on /instance against this integration."""
    reported = reported if isinstance(reported, dict) else {}
    version = str(reported.get("version") or "").strip()
    if "api" in reported:
        api = _level(reported.get("api"))
        if api is None:
            return Verdict(UNKNOWN, version)
        serves_from = (_level(reported.get("api_min"))
                       if "api_min" in reported else LEGACY_API_LEVEL)
        if serves_from is None:
            return Verdict(UNKNOWN, version, api)
    else:
        # Before levels, the add-on reported only its release. Without one,
        # or on a development build, there is nothing to go by.
        if not version or is_development(version):
            return Verdict(UNKNOWN, version)
        api, serves_from = LEGACY_API_LEVEL, LEGACY_API_LEVEL
    if api < ADDON_API_MIN:
        return Verdict(ADDON_TOO_OLD, version, api)
    if API_LEVEL < serves_from:
        return Verdict(INTEGRATION_TOO_OLD, version, api)
    return Verdict(OK, version, api)
