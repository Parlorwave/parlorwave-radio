"""Switches: The DJ, whether it speaks, Endless Radio, and what breaks may
draw on.

Three deliberately separate ideas the backend also keeps separate: whether
the DJ is RUNNING at all (settings.dj.enabled), whether it SPEAKS its
breaks (settings.dj.speech_enabled), and whether the MUSIC keeps itself
going (settings.playback.keep_radio_playing). Turning the DJ off must
never silence the station, and vice versa. Turning DJ speech off keeps the
DJ running -- planning, the station, requests -- and silences only its
breaks; news and announcements are not DJ breaks and keep their own
switches.

The break-content switches (settings.dj.content) decide which standing
context -- weather, calendar, news headlines -- the next break may mention.
They shape what the DJ says, never whether music plays.

Music facts (settings.dj.nuggets, "off" by default) lets an ordinary break
share a fact taken from Music Assistant's own artist and album
descriptions, with no writing model. On writes "talk", the qualified Talk
path; off writes "off". The backend's other value, "floor" (an approved
fact pack joined to the plain break), also reads as on, and turning the
switch on never rewrites it. This is not the retired alpha.4 "Music
stories" switch (`<entry>_dj_stories`, removed on setup): Featured Stories
have no control here.

Announce now (settings.station.announcements.now_enabled, off by default)
is the one switch here that lets something INTERRUPT the music: with it on,
the announce_now service and a calendar `ANNOUNCE NOW ...` event stop the
song, speak, and resume it where it was. Off, the service refuses and a
calendar NOW event waits for the next song boundary."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.exceptions import HomeAssistantError

from .api import RadioServiceError
from .const import BREAK_CONTENT
from .entity import CatalogGatedEntity, ParlorwaveRadioEntity


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = hass.data["parlorwave_radio"][entry.entry_id]
    entities = [DjEnabledSwitch(coordinator, entry.entry_id),
                DjSpeechSwitch(coordinator, entry.entry_id),
                MusicFactsSwitch(coordinator, entry.entry_id),
                EndlessRadioSwitch(coordinator, entry.entry_id)]
    entities += [BreakContentSwitch(coordinator, entry.entry_id, key, name)
                 for key, name in BREAK_CONTENT.items()]
    entities.append(SameArtistSwitch(coordinator, entry.entry_id))
    entities.append(AnnounceNowSwitch(coordinator, entry.entry_id))
    async_add_entities(entities)


class _SettingsSwitch(ParlorwaveRadioEntity, SwitchEntity):
    #: Does the health report say what this switch just changed? Then it is
    #: out of date the moment the write lands, and the refresh below must
    #: ask again instead of waiting out its TTL. Only where it does: a
    #: fresh report is another round of the backend's live probes.
    _reported_in_health = False

    async def _write(self, call, value: bool) -> None:
        try:
            await call(value)
        except RadioServiceError as exc:
            raise HomeAssistantError(str(exc)) from exc
        if self._reported_in_health:
            expire = getattr(self.coordinator, "expire_health", None)
            if callable(expire):
                expire()
        # Immediate, not debounced: the requested kind of refresh waits
        # out the coordinator's cooldown when a poll has just run, which left the
        # DJ switch showing its old state for up to ten seconds after a
        # write the service had already accepted.
        await self.coordinator.async_refresh()


class DjEnabledSwitch(_SettingsSwitch):
    _attr_name = "DJ"
    _attr_icon = "mdi:account-voice"
    # Settings' last setup step reads "the DJ is switched on" from the
    # health report (features.outputs.dj_enabled): without this it said
    # "Next, switch the DJ on" for up to HEALTH_TTL_S after it was (F-02-04).
    _reported_in_health = True

    def __init__(self, coordinator, entry_id: str) -> None:
        super().__init__(coordinator, entry_id, "dj_enabled")

    @property
    def is_on(self) -> bool | None:
        settings = self.coordinator.data.get("dj_settings") or {}
        value = settings.get("enabled")
        return bool(value) if value is not None else None

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._write(self.coordinator.client.set_dj_enabled, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._write(self.coordinator.client.set_dj_enabled, False)


class DjSpeechSwitch(_SettingsSwitch):
    """Speak DJ breaks. Separate from the DJ switch on purpose: off keeps
    the DJ's planning and the station running and only stops the DJ
    talking between songs. A missing value (a service from before this
    setting existed) reads as unknown, never as a guess."""

    _attr_name = "Speak DJ breaks"
    _attr_icon = "mdi:microphone-message"

    def __init__(self, coordinator, entry_id: str) -> None:
        super().__init__(coordinator, entry_id, "dj_speech")

    @property
    def is_on(self) -> bool | None:
        settings = self.coordinator.data.get("dj_settings") or {}
        value = settings.get("speech_enabled")
        return bool(value) if value is not None else None

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._write(self.coordinator.client.set_dj_speech_enabled, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._write(self.coordinator.client.set_dj_speech_enabled, False)


class MusicFactsSwitch(_SettingsSwitch):
    """Music facts: may a break share a fact from Music Assistant's own
    artist and album descriptions (settings.dj.nuggets).

    "talk" and "floor" both read as on; "off" reads as off; a missing or
    unrecognised value (a service from before Talk) reads as unknown,
    never as a guess. Turning on writes "talk" only from off or unknown:
    a station already on "floor" keeps it. Turning off writes "off"."""

    _attr_name = "Music facts"
    _attr_icon = "mdi:book-music"

    ON_MODES = ("talk", "floor")

    def __init__(self, coordinator, entry_id: str) -> None:
        super().__init__(coordinator, entry_id, "music_facts")

    def _mode(self) -> str | None:
        settings = self.coordinator.data.get("dj_settings") or {}
        value = settings.get("nuggets")
        return value if value in self.ON_MODES + ("off",) else None

    @property
    def is_on(self) -> bool | None:
        mode = self._mode()
        return None if mode is None else mode in self.ON_MODES

    async def async_turn_on(self, **kwargs: Any) -> None:
        if self._mode() in self.ON_MODES:
            return              # already on ("floor" stays "floor")
        await self._write(self.coordinator.client.set_music_facts, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._write(self.coordinator.client.set_music_facts, False)


class EndlessRadioSwitch(CatalogGatedEntity, _SettingsSwitch):
    """Keeping the station playing means REFILLING it, which means picking
    music -- so it needs a local catalog to pick from. Unavailable without
    one; see entity.CatalogGatedEntity."""

    _attr_name = "Endless radio"
    _attr_icon = "mdi:infinity"

    def __init__(self, coordinator, entry_id: str) -> None:
        super().__init__(coordinator, entry_id, "endless_radio")

    @property
    def is_on(self) -> bool | None:
        settings = self.coordinator.data.get("playback_settings") or {}
        value = settings.get("keep_radio_playing")
        return bool(value) if value is not None else None

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._write(self.coordinator.client.set_keep_radio_playing, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._write(self.coordinator.client.set_keep_radio_playing, False)


class BreakContentSwitch(_SettingsSwitch):
    _attr_icon = "mdi:text-box-check"

    def __init__(self, coordinator, entry_id: str, key: str, name: str) -> None:
        super().__init__(coordinator, entry_id, f"content_{key}")
        self._key = key
        self._attr_name = name

    @property
    def is_on(self) -> bool | None:
        content = (self.coordinator.data.get("dj_settings") or {}).get(
            "content") or {}
        value = content.get(self._key)
        return bool(value) if value is not None else None

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._write(
            lambda on: self.coordinator.client.set_break_content(self._key, on),
            True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._write(
            lambda on: self.coordinator.client.set_break_content(self._key, on),
            False)


class SameArtistSwitch(CatalogGatedEntity, _SettingsSwitch):
    """Allow the DJ to place two tracks by the same artist back to
    back in the AUTONOMOUS runway. Off spreads artists apart. A settings
    write only; never touches manual/adopted/album playback -- which is
    also why it is unavailable with no catalog: the autonomous runway is
    the only thing it shapes, and that runway does not exist."""

    _attr_name = "Back-to-back same artist"
    _attr_icon = "mdi:account-music"

    def __init__(self, coordinator, entry_id: str) -> None:
        super().__init__(coordinator, entry_id, "same_artist")

    @property
    def is_on(self) -> bool | None:
        sa = (self.coordinator.data.get("station_settings") or {}).get(
            "same_artist") or {}
        value = sa.get("enabled")
        return bool(value) if value is not None else None

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._write(self.coordinator.client.set_same_artist_enabled,
                          True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._write(self.coordinator.client.set_same_artist_enabled,
                          False)


class AnnounceNowSwitch(_SettingsSwitch):
    """May an announcement interrupt the music right away. Off by default;
    a service from before the setting existed reads as unknown."""

    _attr_name = "Announce now"
    _attr_icon = "mdi:bullhorn"

    def __init__(self, coordinator, entry_id: str) -> None:
        super().__init__(coordinator, entry_id, "announce_now")

    @property
    def is_on(self) -> bool | None:
        ann = (self.coordinator.data.get("station_settings") or {}).get(
            "announcements") or {}
        value = ann.get("now_enabled")
        return bool(value) if value is not None else None

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._write(self.coordinator.client.set_announce_now_enabled, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._write(self.coordinator.client.set_announce_now_enabled, False)
