"""Parlorwave Radio -- native Home Assistant integration for the the Parlorwave Radio service.

Structure: one config entry -> one RadioServiceClient (HA's shared aiohttp
session) -> one ParlorwaveRadioCoordinator -> switch/select/number/sensor entities
plus the domain services (const.SERVICES), plus the Parlorwave Radio sidebar panel.

Lifecycle: services, the websocket commands and the static panel path are
domain-global. Services are registered by the first entry and removed by
the last unload (every one of them: pinned by the lifecycle tests) and
resolve the live coordinator per call, so a reload never leaves a service
bound to a dead client. The static path and websocket commands cannot be
unregistered in Home Assistant, so they are registered exactly once per
process. The sidebar panel and the context publisher are per-setup and
torn down on unload; publisher work runs as entry-tracked background
tasks, cancelled with the entry.

No inference host is named or assumed anywhere in this integration: it
consumes the service's settings/status contract and nothing else, so where
the words come from stays a backend concern (pinned by a source-level test).
"""

from __future__ import annotations

import logging
from typing import Any
import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import (ConfigEntryError, HomeAssistantError,
                                      ServiceValidationError)
from homeassistant.helpers.aiohttp_client import async_get_clientsession
import homeassistant.helpers.config_validation as cv
from homeassistant.helpers.service import async_register_admin_service

from .api import (RadioServiceClient, RadioServiceError, RefusedError,
                  VoiceEngineError)
from .const import (CONF_ANNOUNCEMENT_CALENDAR, CONF_API_KEY, CONF_CALENDAR_ENTITIES, CONF_HOST, CONF_PORT,
                    CONF_VOICE_CONTROL, CONF_WEATHER_ENTITY, DATA_STATIC_REGISTERED,
                    DATA_VERSION, DATA_VIEW_REGISTERED, ISSUES_COMPAT,
                    DATA_WS_REGISTERED, DOMAIN, PANEL_STATIC_BASE, PANEL_TITLE,
                    PANEL_URL_PATH, PROGRAMMING_SERVICES, SERVICE_ANNOUNCE_NOW,
                    SERVICE_ANNOUNCE_NOW_CANCEL, SERVICE_ASSIST_REQUEST, SERVICE_MIX,
                    SERVICE_PROGRAMMING_CANCEL,
                    SERVICE_PROGRAMMING_SAVE_POLICY, SERVICE_PROGRAMMING_SUSPEND,
                    SERVICE_REQUEST, SERVICE_START_RADIO,
                    SERVICE_THUMBS_DOWN, SERVICE_THUMBS_UP, SERVICE_VOICE_DELETE,
                    SERVICE_VOICE_NOTE, SERVICE_VOICE_RENAME, SERVICE_VOICE_TUNING,
                    SERVICE_VOICE_UPLOAD, SERVICES, VOICE_CONSENT_VERSION,
                    VOICE_PREVIEW_MAX_CHARS, VOICE_SCOPES, VOICE_SERVICES)
from . import compat
from .coordinator import ParlorwaveRadioCoordinator, is_service_failure, output_names
from .entity import ma_entity_for
from .panel_assets import PANEL_FILE, panel_asset_version

_LOGGER = logging.getLogger(__name__)
PLATFORMS = ["switch", "select", "number", "sensor"]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    base = f"http://{entry.data[CONF_HOST]}:{entry.data[CONF_PORT]}"
    client = RadioServiceClient(async_get_clientsession(hass), base,
                              entry.data.get(CONF_API_KEY, ""))
    coordinator = ParlorwaveRadioCoordinator(hass, client, entry)
    # the connection this client was built from: an entry update that
    # changes it needs a new client (a reload); one that does not, does not
    coordinator.connection = _connection_of(entry)
    await coordinator.async_config_entry_first_refresh()
    await _check_installation(hass, entry, client)

    _async_cleanup_orphaned_entities(hass, entry)

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await _remember_version(hass)
    _register_services(hass)
    await _restore_dj_quiet(hass)
    _apply_voice_option(hass)
    await _register_programming_services(hass, client)
    _register_websocket(hass)
    _register_views(hass)
    await _register_panel(hass)
    # Grounded context (weather / sun / calendar) is published by THIS
    # integration; no automation or rest_command outside it is needed.
    from .context_publisher import ContextPublisher
    coordinator.context_publisher = ContextPublisher(hass, entry, client, coordinator)
    await coordinator.context_publisher.async_start()
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    return True


def voice_control_wanted(hass: HomeAssistant) -> bool:
    """Is Voice Control turned on? Opt-in (Owner 2026-12-21): only a loaded
    entry whose options say `voice_control: true` turns it on; a clean
    install and an upgrade from a release without the option are off."""
    for entry_id in list(hass.data.get(DOMAIN) or {}):
        entry = hass.config_entries.async_get_entry(entry_id)
        if entry is not None and entry.options.get(CONF_VOICE_CONTROL) is True:
            return True
    return False


def _apply_voice_option(hass: HomeAssistant) -> None:
    """Universal Voice Control V1, registered while it is turned on and
    released the moment it is not. Three things answer for it, and all
    three come and go together:

      * ONE Assist sentence trigger (voice.TRIGGER_SENTENCES);
      * the Assist LLM tool (llm.async_get_tools asks voice.enabled);
      * the `assist_request` service.

    Releasing also withdraws any answer trigger a pending question
    registered. A DJ quiet time a voice command set is NOT a command and
    keeps running (_restore_dj_quiet), so turning Voice Control off never
    leaves the DJ silent for good. Idempotent: called at setup, from the
    options listener and from the Settings write."""
    from . import voice
    data = hass.data.setdefault(f"{DOMAIN}_voice", {})
    if voice_control_wanted(hass):
        data["enabled"] = True
        if not data.get("unsub_trigger"):
            data["unsub_trigger"] = voice.register_trigger(hass) or (lambda: None)
        _register_voice_services(hass)
        return
    _release_voice_commands(hass)


def _release_voice_commands(hass: HomeAssistant) -> None:
    data = hass.data.setdefault(f"{DOMAIN}_voice", {})
    data["enabled"] = False
    unsub = data.pop("unsub_trigger", None)
    if unsub:
        unsub()
    st = data.get("state")
    if st is not None:
        st.forget_all()           # its answer trigger with it
    for service in VOICE_SERVICES:
        if hass.services.has_service(DOMAIN, service):
            hass.services.async_remove(DOMAIN, service)


async def _restore_dj_quiet(hass: HomeAssistant) -> None:
    """A "DJ off for a while" that outlived a restart is turned back on on
    time, whether or not Voice Control is on now. Once per process."""
    data = hass.data.setdefault(f"{DOMAIN}_voice", {})
    if data.get("quiet_restored"):
        return
    data["quiet_restored"] = True
    from . import voice

    async def _dj_on() -> None:
        await _coordinator(hass).client.set_dj_speech_enabled(True)
    try:
        await voice.state_of(hass).async_load(_dj_on)
    except Exception as exc:  # noqa: BLE001 - the quiet time is a convenience
        _LOGGER.warning("ParlorWave voice: the DJ quiet time was not restored: %s", exc)


def _register_voice_services(hass: HomeAssistant) -> None:
    if hass.services.has_service(DOMAIN, SERVICE_ASSIST_REQUEST):
        return

    async def assist_request(call: ServiceCall) -> dict[str, Any]:
        """Universal Voice Control V1: the words a voice device heard, as the
        sentence trigger answers them (voice.handle). A listener, always."""
        from .voice import handle
        res = await handle(hass, _coordinator(hass), call.data["text"],
                           device_id=call.data.get("device_id"), context=call.context)
        return {"reply": str(res.get("reply") or ""), "handled": bool(res.get("handled")),
                "ok": bool(res.get("ok")), "action": res.get("action"),
                "native": res.get("native"), "delegate": bool(res.get("delegate"))}

    hass.services.async_register(
        DOMAIN, SERVICE_ASSIST_REQUEST, assist_request,
        schema=vol.Schema({vol.Required("text"): vol.All(cv.string, vol.Length(min=1, max=300)),
                           vol.Optional("device_id"): cv.string}),
        supports_response=SupportsResponse.ONLY)


def _unregister_voice(hass: HomeAssistant) -> None:
    """The last entry is gone: every voice command, and the quiet timer."""
    _release_voice_commands(hass)
    data = hass.data.get(f"{DOMAIN}_voice") or {}
    data.pop("quiet_restored", None)
    st = data.get("state")
    if st is not None:
        st.cancel_quiet()


def _async_cleanup_orphaned_entities(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Remove obsolete Parlorwave entities (e.g. chattiness) from the entity registry.

    Chattiness was decoupled from personality in alpha; it is no longer an
    entity in select.py or number.py. On upgrade, any orphaned chattiness entity
    belonging to this config entry is purged from Home Assistant's entity
    registry so it does not persist as an unavailable ghost control.
    Fresh installs never create it. Cleanup is idempotent and leaves all other
    entities completely untouched.

    The "Music stories" switch (`<entry>_dj_stories`) is retired the same way.
    Public alpha.4 had it; the development lineage this release's integration comes
    from never did (8c8aead), and stories are not offered in this release. An
    upgrade from alpha.4 otherwise left it behind as an unavailable entity
    (public-alpha audit RB-09).
    """
    try:
        from homeassistant.helpers import entity_registry as er
        registry = er.async_get(hass)
    except Exception:  # noqa: BLE001
        return

    chattiness_uid = f"{entry.entry_id}_chattiness"
    # (platforms, unique_id) of every entity a release retired
    retired = ((("select", "number"), chattiness_uid),
               (("switch",), f"{entry.entry_id}_dj_stories"))
    retired_uids = {uid for _domains, uid in retired}
    to_remove: set[str] = set()

    # Query registry by unique_id if supported
    if hasattr(registry, "async_get_entity_id"):
        for domains, uid in retired:
            for domain in domains:
                try:
                    eid = registry.async_get_entity_id(domain, DOMAIN, uid)
                    if eid:
                        to_remove.add(eid)
                except Exception:  # noqa: BLE001
                    pass

    # Inspect registry entries for this entry or domain
    entries = []
    if hasattr(er, "async_entries_for_config_entry"):
        try:
            entries.extend(er.async_entries_for_config_entry(registry, entry.entry_id))
        except Exception:  # noqa: BLE001
            pass
    if hasattr(registry, "entities") and isinstance(registry.entities, dict):
        entries.extend(registry.entities.values())

    for ent in entries:
        uid = getattr(ent, "unique_id", None)
        eid = getattr(ent, "entity_id", None)
        cid = getattr(ent, "config_entry_id", None)
        plat = getattr(ent, "platform", None)

        if uid in retired_uids:      # each carries this entry's own id
            if eid:
                to_remove.add(eid)
        elif uid == "chattiness" and (cid == entry.entry_id or plat == DOMAIN):
            if eid:
                to_remove.add(eid)

    for eid in to_remove:
        try:
            if hasattr(registry, "async_get") and not registry.async_get(eid):
                continue
            if hasattr(registry, "async_remove"):
                registry.async_remove(eid)
            elif hasattr(registry, "entities") and isinstance(registry.entities, dict):
                registry.entities.pop(eid, None)
            _LOGGER.info("Removed obsolete Parlorwave entity %s from entity registry", eid)
        except Exception:  # noqa: BLE001
            pass


async def _check_installation(hass: HomeAssistant, entry: ConfigEntry,
                              client: RadioServiceClient) -> None:
    """Is the backend answering at this entry's address the installation
    this entry belongs to, and one this integration can work with? One
    authenticated call, after the first refresh proved it answers.

    A DIFFERENT installation is a stop, not a reconnection: the add-on was
    reinstalled (its data -- and so its identity -- is new) or another
    service took the address. Carrying on would show and control somebody
    else's station under this entry's devices. The newly installed add-on
    is discovered as its own entry; this one says what happened.

    An incompatible add-on never stops anything either; it is a Repairs
    issue (compat.py). A different release on an overlapping contract is not
    reported at all."""
    try:
        reported = await client.instance()
    except RadioServiceError:
        return              # a backend from before /instance: nothing to compare
    answering = str(reported.get("instance_id") or "").strip()
    if answering and entry.unique_id and answering != entry.unique_id:
        raise ConfigEntryError(
            f"A different ParlorWave Radio installation now answers at "
            f"{entry.data.get(CONF_HOST)}. If the add-on was reinstalled, delete "
            f"this entry and confirm the newly discovered ParlorWave Radio.")
    await _remember_version(hass)
    _report_compatibility(hass, hass.data.get(DATA_VERSION) or "",
                          compat.judge(reported))


def _report_compatibility(hass: HomeAssistant, integration: str,
                          verdict: compat.Verdict) -> None:
    """At most one compatibility issue, the one the verdict names. The
    Alpha 5/6 issue (an exact release match, ISSUE_ADDON_VERSION) is always
    withdrawn: an installation updated from those releases may still carry
    it, and releases no longer have to match."""
    from homeassistant.helpers import issue_registry as ir
    raise_key = (verdict.kind if verdict.kind in (compat.ADDON_TOO_OLD,
                                                  compat.INTEGRATION_TOO_OLD)
                 else None)
    for key in ISSUES_COMPAT:
        if key != raise_key:
            ir.async_delete_issue(hass, DOMAIN, key)
    if raise_key is None:
        return
    ir.async_create_issue(
        hass, DOMAIN, raise_key, is_fixable=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key=raise_key,
        translation_placeholders={
            "addon_version": verdict.addon_version or "unknown",
            "integration_version": integration or "unknown"})


async def _remember_version(hass: HomeAssistant) -> None:
    """This integration's own version, read once from its manifest.

    Support detail, shown only under the advanced disclosure in Settings.
    Read from the manifest rather than restated in a constant, so there is
    one version in this integration and not two that can disagree."""
    if hass.data.get(DATA_VERSION) is not None:
        return
    import json
    import os

    def _read() -> str:
        path = os.path.join(os.path.dirname(__file__), "manifest.json")
        with open(path, encoding="utf-8") as fh:
            return str(json.load(fh).get("version") or "")
    try:
        hass.data[DATA_VERSION] = await hass.async_add_executor_job(_read)
    except Exception:  # noqa: BLE001 - an unreadable manifest is not a failure
        hass.data[DATA_VERSION] = ""


def _coordinator(hass: HomeAssistant,
                 entry_id: str | None = None) -> ParlorwaveRadioCoordinator:
    """The live coordinator for a service call: the named entry's, else the
    first loaded one. Resolved per call, never captured at registration,
    so a reloaded entry's services always talk to the current client."""
    entries = hass.data.get(DOMAIN) or {}
    if entry_id and entry_id in entries:
        return entries[entry_id]
    for coordinator in entries.values():
        return coordinator
    raise HomeAssistantError("ParlorWave Radio is not set up")


def _connection_of(entry: ConfigEntry) -> dict[str, Any]:
    """The three facts a client is built from. A change to any of them is
    a different backend, and only a reload builds a new client."""
    return {CONF_HOST: entry.data.get(CONF_HOST),
            CONF_PORT: entry.data.get(CONF_PORT),
            CONF_API_KEY: entry.data.get(CONF_API_KEY, "")}


async def _async_options_updated(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """The entry was updated -- from the options flow, from the panel's
    Settings screen, or by a flow that re-pointed the connection.

    A changed CONNECTION (host, port, key) is a different backend and the
    entry is reloaded, exactly as before. A changed context selection --
    the weather entity, the calendars; the only things the options hold --
    restarts the context publisher and nothing else. It used to reload the
    whole entry for that too, which unloaded every entity, re-registered
    the panel, and re-ran the first refresh: with the add-on mid-restart
    that first refresh fails and the entry sits in retry, so choosing a
    calendar at the wrong moment took the whole integration down for a
    while. The publisher is the only thing that reads those options.

    Idempotent: the panel's write applies the new selection itself and this
    listener, which Home Assistant schedules afterwards, finds nothing left
    to do."""
    coordinator = (hass.data.get(DOMAIN) or {}).get(entry.entry_id)
    if coordinator is None or getattr(coordinator, "connection", None) != _connection_of(entry):
        await hass.config_entries.async_reload(entry.entry_id)
        return
    await _apply_context_options(hass, entry, coordinator)
    _apply_voice_option(hass)


async def _apply_context_options(hass: HomeAssistant, entry: ConfigEntry,
                                 coordinator: ParlorwaveRadioCoordinator) -> None:
    """Make the context publisher read what the entry's options now say.
    A publisher already reading exactly that is left alone (so a write
    followed by the scheduled listener restarts it once, not twice);
    otherwise the old one is stopped -- its state listeners and its timer
    with it -- and a fresh one starts and publishes at once."""
    from .context_publisher import ContextPublisher
    old = getattr(coordinator, "context_publisher", None)
    weather = entry.options.get(CONF_WEATHER_ENTITY) or None
    calendars = list(entry.options.get(CONF_CALENDAR_ENTITIES) or [])
    designated = str(entry.options.get(CONF_ANNOUNCEMENT_CALENDAR) or "")
    if (old is not None and not old.stopped
            and old.weather_entity == weather and old.calendar_entities == calendars
            and getattr(old, "announcement_calendar", "") == designated):
        return
    if old is not None:
        await old.async_stop()
    publisher = ContextPublisher(hass, entry, coordinator.client, coordinator)
    coordinator.context_publisher = publisher
    await publisher.async_start()


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """A removed installation leaves no Repairs issue behind."""
    from homeassistant.helpers import issue_registry as ir
    for key in ISSUES_COMPAT:
        ir.async_delete_issue(hass, DOMAIN, key)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        coordinator = hass.data[DOMAIN].pop(entry.entry_id, None)
        publisher = getattr(coordinator, "context_publisher", None)
        if publisher is not None:
            await publisher.async_stop()
        if coordinator is not None:
            # the selected-output state listener is the entry's, and a
            # reload builds a fresh coordinator: stop this one or the old
            # listener keeps refreshing a coordinator nothing reads
            coordinator.async_stop()
        if not hass.data[DOMAIN]:
            _unregister_voice(hass)
            for service in SERVICES:
                if hass.services.has_service(DOMAIN, service):
                    hass.services.async_remove(DOMAIN, service)
            for service in PROGRAMMING_SERVICES:
                if hass.services.has_service(DOMAIN, service):
                    hass.services.async_remove(DOMAIN, service)
            _remove_panel(hass)
    return ok


# --- services -------------------------------------------------------------

REQUEST_SCHEMA = vol.Schema({
    vol.Required("request"): cv.string,
    vol.Optional("player"): cv.string,
    vol.Optional("count", default=30): vol.All(int, vol.Range(min=1, max=60)),
    vol.Optional("mode"): cv.string,
})
START_RADIO_SCHEMA = vol.Schema({
    vol.Optional("output"): cv.string,
    vol.Optional("count"): vol.All(int, vol.Range(min=1, max=30)),
})
# ANNOUNCE NOW: the backend bounds the words (240 characters) and the key
# (128) itself; the schema only keeps an automation from sending nonsense.
ANNOUNCE_NOW_SCHEMA = vol.Schema({
    vol.Required("text"): vol.All(cv.string, vol.Length(min=1, max=240)),
    vol.Optional("priority", default="normal"): vol.In(["normal", "urgent"]),
    vol.Optional("request_id"): vol.All(cv.string, vol.Length(min=1, max=128)),
    vol.Optional("voice"): cv.string,
})
ANNOUNCE_NOW_CANCEL_SCHEMA = vol.Schema({vol.Required("id"): cv.string})

# Each backend refusal reason, said for the person who wrote the automation.
ANNOUNCE_NOW_REFUSALS = {
    "disabled": "Announce now is switched off. Turn on the ParlorWave Radio "
                "\"Announce now\" switch to let announcements interrupt the music.",
    "busy": "Three announcements are already waiting. Try again in a moment.",
    "no_active_station": "Nothing is playing on a ParlorWave Radio station, so "
                         "there is no music to interrupt.",
    "dj_speaker_not_playing": "The speaker the DJ is on is not playing right now, so the "
                              "announcement was not sent. It is never sent to another speaker "
                              "instead. A paused speaker stays the DJ's for up to 30 minutes.",
    "dj_speaker_not_selected": "The DJ is still following a speaker that is no longer one of "
                               "its chosen speakers, so the announcement was not sent. It is "
                               "never sent to another speaker instead.",
    "empty": "The announcement has no words.",
    "too_long": "The announcement is longer than 240 characters.",
    "control_characters": "The announcement contains control characters.",
    "bad_priority": "Priority must be normal or urgent.",
    "bad_request_id": "request_id must be 1 to 128 characters.",
}
# What an automation may read back from the service response. A repeat of
# words that aired a moment ago is its own request, state `not_repeated`,
# with `reason` already_announced and `repeat_of` the request that aired
# them (D7-1): never that request's `completed`.
ANNOUNCE_NOW_RESPONSE = ("id", "state", "priority", "replayed", "duplicate_of",
                         "reason", "repeat_of")
# What the Request Line may read back about a typed announcement
# (announce_request / announce_request_status): its phase, why it waits or
# ended, and when it aired. Nothing else of the backend's record.
ANNOUNCE_REQUEST_VIEW = ("id", "request_id", "phase", "queue_id", "waiting_reason",
                         "expire_reason", "reason", "aired_at", "wait_until",
                         "replayed", "duplicate_of", "delivery", "plan", "carrier")

FEEDBACK_SCHEMA = vol.Schema({
    vol.Optional("artist", default=""): cv.string,
    vol.Optional("title", default=""): cv.string,
    vol.Optional("path", default=""): cv.string,
    vol.Optional("player"): cv.string,
})


def _register_services(hass: HomeAssistant) -> None:
    if hass.services.has_service(DOMAIN, SERVICE_REQUEST):
        return

    def _player(call: ServiceCall, key: str = "player") -> str:
        coordinator = _coordinator(hass)
        player = call.data.get(key) or coordinator.selected_output(
            coordinator.data or {})
        if not player:
            raise HomeAssistantError(
                "no output selected -- set the ParlorWave Radio output first")
        return player

    def _ma_entity_for(player_id: str) -> str:
        """Service-side mapping: entity id or a clear HomeAssistantError.

        Shared logic lives in entity.ma_entity_for so the Output select can
        publish the same answer as an attribute for the panel's Now Playing.
        """
        entity_id = ma_entity_for(hass, player_id)
        if entity_id is None:
            raise HomeAssistantError(
                f"no Music Assistant entity found for output {player_id!r} -- "
                "is that output a Music Assistant player?")
        return entity_id

    async def request(call: ServiceCall) -> None:
        """The text-request flow, natively: the Parlorwave Radio service builds the
        session + station, then the returned tracks are enqueued through
        Music Assistant (replace on the first track, add for the rest)."""
        coordinator = _coordinator(hass)
        player = _player(call)
        try:
            result = await coordinator.client.request_station(
                call.data["request"], player, count=call.data["count"],
                mode=call.data.get("mode"))
        except RadioServiceError as exc:
            raise HomeAssistantError(f"request failed: {exc}") from exc
        tracks = result.get("queue") or []
        if not tracks:
            raise HomeAssistantError(
                result.get("queue_error") or "no tracks came back for that request")
        target_entity = _ma_entity_for(player)
        # Per-track tolerance, like the voice flow always had: one track MA
        # cannot resolve must not abort the batch (resolution loss is
        # normal). Only a fully empty enqueue is an error. "replace" applies
        # to the first track that actually lands, so a miss on track one
        # cannot wipe the queue without starting anything.
        landed = 0
        for track in tracks:
            try:
                await hass.services.async_call(
                    "music_assistant", "play_media",
                    {"media_id": track.get("title") or "",
                     "artist": track.get("artist") or "",
                     "media_type": "track",
                     "enqueue": "replace" if landed == 0 else "add",
                     "radio_mode": False},
                    target={"entity_id": target_entity}, blocking=True)
                landed += 1
            except Exception:  # noqa: BLE001 -- any single-track failure
                _LOGGER.debug("request: track did not enqueue: %s - %s",
                              track.get("artist"), track.get("title"))
        if not landed:
            raise HomeAssistantError(
                "none of the requested tracks could be enqueued")
        _LOGGER.info("request enqueued %d/%d tracks on %s", landed,
                     len(tracks), target_entity)
        await coordinator.async_request_refresh()

    async def start_radio(call: ServiceCall) -> None:
        coordinator = _coordinator(hass)
        try:
            result = await coordinator.client.start_radio_from_current(
                queue_id=call.data.get("output"), count=call.data.get("count"))
        except RadioServiceError as exc:
            raise HomeAssistantError(f"start radio failed: {exc}") from exc
        if not result.get("ok"):
            # A refusal the service already wrote for a person (an install
            # with no local music catalog, say) travels VERBATIM; anything
            # else keeps its machine-readable reason, which is all there is.
            raise HomeAssistantError(
                result.get("message")
                or f"start radio refused: {result.get('reason') or result.get('error')}")
        await coordinator.async_request_refresh()

    def _feedback(action: str):
        async def handler(call: ServiceCall) -> None:
            coordinator = _coordinator(hass)
            player = call.data.get("player") or coordinator.selected_output(
                coordinator.data or {})
            title = call.data.get("title", "")
            try:
                result = await coordinator.client.feedback(
                    action, artist=call.data.get("artist", ""),
                    title=title,
                    path=call.data.get("path", ""), player=player)
            except RadioServiceError as exc:
                raise HomeAssistantError(f"feedback failed: {exc}") from exc
            # A THUMB THAT CHANGED NOTHING IS NOT A THUMB. Taste learning
            # writes a track's standing into the local Parlorwave catalog,
            # and the service answers how many rows it changed. Zero means
            # the song that is playing is not in that catalog -- it came
            # from a provider Music Assistant serves, or there is no
            # catalog at all -- and there is nowhere for the rating to go.
            # Music Assistant has no feedback capability to fall back on
            # (verified against MA 2.10: no provider advertises a feedback,
            # rating or favourite feature), so the honest answer is to say
            # so. Reporting success here would be the panel showing a green
            # Done for a rating nothing recorded.
            # A song from a service that takes thumbs through Music
            # Assistant (Pandora) is rated there instead: the add-on sends it
            # and names the service in `sent_to`. That rating went somewhere.
            if isinstance(result, dict) and (result.get("sent_to") or result.get("rated")):
                return
            if isinstance(result, dict) and result.get("updated_rows") == 0:
                raise HomeAssistantError(
                    (f"\u201c{title}\u201d is not in your ParlorWave music "
                     "catalog, so there is nothing to rate. Taste learning "
                     "only covers music the catalog holds.") if title else
                    ("That song is not in your ParlorWave music catalog, so "
                     "there is nothing to rate."))
        return handler

    hass.services.async_register(DOMAIN, SERVICE_REQUEST, request,
                                 schema=REQUEST_SCHEMA)

    async def mix(call: ServiceCall) -> dict[str, Any]:
        """Assist's door to mix directives: the same backend reader as the
        panel's Request Line. It returns the reply, so a conversation
        automation can say it (response_variable +
        set_conversation_response). It never enqueues anything itself.
        It says who is asking (mix_caller), so standing programming stays
        an administrator's (OD-A6-01)."""
        coordinator = _coordinator(hass)
        is_admin, source = await mix_caller(hass, call.context)
        try:
            result = await coordinator.client.mix(
                call.data["text"], call.data.get("player") or "",
                caller_is_admin=is_admin, caller_source=source)
            result = await _mix_with_calendar(hass, coordinator, result,
                                              caller_is_admin=is_admin, caller_source=source)
        except RadioServiceError as exc:
            raise HomeAssistantError(f"mix request failed: {exc}") from exc
        result = result if isinstance(result, dict) else {}
        return {"reply": str(result.get("reply") or (
                    "That isn't something I can do with the mix."
                    if result.get("handled") is False else "")),
                "handled": bool(result.get("handled")),
                "ok": bool(result.get("ok")),
                "reason": result.get("reason"),
                "mix": result.get("mix")}

    hass.services.async_register(
        DOMAIN, SERVICE_MIX, mix,
        schema=vol.Schema({vol.Required("text"): vol.All(cv.string, vol.Length(min=1, max=300)),
                           vol.Optional("player"): cv.string}),
        supports_response=SupportsResponse.OPTIONAL)

    hass.services.async_register(DOMAIN, SERVICE_START_RADIO, start_radio,
                                 schema=START_RADIO_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_THUMBS_UP,
                                 _feedback("thumbs_up"), schema=FEEDBACK_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_THUMBS_DOWN,
                                 _feedback("thumbs_down"), schema=FEEDBACK_SCHEMA)

    # --- Custom-voice management -------------------------------------------
    # Mutations ride services (auditable, schema-validated). The frontend
    # never names a path, an asset, or a backend URL. The RECORDING itself
    # does not come this way any more -- bytes belong in an authenticated
    # view (http.py), not in a base64 field on the websocket that also
    # carries every state update in the house -- but voice_upload stays
    # registered for automations that already use it.
    def _voice_error(what: str, exc: RadioServiceError) -> HomeAssistantError:
        """A refusal the backend already wrote for a person travels
        VERBATIM; anything else gets the context it needs to be debugged.
        Prefixing "delete failed:" onto a finished sentence would undo the
        work of writing one."""
        if isinstance(exc, VoiceEngineError):
            return HomeAssistantError(str(exc))
        return HomeAssistantError(f"{what} failed: {exc}")

    async def voice_rename(call: ServiceCall) -> None:
        coordinator = _coordinator(hass)
        try:
            await coordinator.client.voice_rename(call.data["voice_id"],
                                                  call.data["name"])
        except RadioServiceError as exc:
            raise _voice_error("rename", exc) from exc
        # the select entity lists voices BY NAME: its options just changed
        coordinator.invalidate_voice_library()
        await coordinator.async_request_refresh()

    async def voice_delete(call: ServiceCall) -> None:
        coordinator = _coordinator(hass)
        try:
            await coordinator.client.voice_delete(call.data["slot"])
        except RadioServiceError as exc:
            raise _voice_error("delete", exc) from exc
        # the select lists voices by name: a deleted one must leave it now,
        # not when the shelf's five-minute clock runs out (Custom Voice
        # Reliability V1, row 6)
        coordinator.invalidate_voice_library()
        await coordinator.async_request_refresh()

    async def voice_upload(call: ServiceCall) -> None:
        import base64
        try:
            sample = base64.b64decode(call.data["sample_b64"],
                                      validate=True)
        except Exception as exc:
            raise HomeAssistantError("sample_b64 is not valid base64") from exc
        if call.data.get("authorized") is not True:
            # the same acknowledgement the Booth asks for, and the same
            # refusal: nothing is stored without it
            raise HomeAssistantError(
                "Confirm that you have permission to create and use this "
                "voice (authorized: true) before it is saved.")
        coordinator = _coordinator(hass)
        try:
            await coordinator.client.voice_upload(
                call.data["slot"], sample,
                consent_version=VOICE_CONSENT_VERSION)
        except RadioServiceError as exc:
            raise _voice_error("upload", exc) from exc
        # a recording just put into a slot is on the shelf now (row 6)
        coordinator.invalidate_voice_library()
        await coordinator.async_request_refresh()

    async def voice_tuning(call: ServiceCall) -> None:
        coordinator = _coordinator(hass)
        try:
            await coordinator.client.voice_tuning(call.data["voice_id"],
                                                  call.data["speed"],
                                                  call.data["pause"])
        except RadioServiceError as exc:
            raise _voice_error("tuning", exc) from exc
        coordinator.invalidate_voice_library()
        await coordinator.async_request_refresh()

    async def voice_note(call: ServiceCall) -> None:
        coordinator = _coordinator(hass)
        try:
            await coordinator.client.voice_note(call.data["voice_id"],
                                                  call.data["note"])
        except RadioServiceError as exc:
            raise _voice_error("note", exc) from exc
        await coordinator.async_request_refresh()

    # --- ANNOUNCE NOW --------------------------------------------------------
    # The exact words, right away: the backend holds the queue, Music
    # Assistant speaks them, the queue resumes where it was. No idempotency
    # key is invented here: one automation run may announce twice on
    # purpose, and a context id shared by both would swallow the second.
    async def announce_now(call: ServiceCall) -> dict[str, Any]:
        coordinator = _coordinator(hass)
        try:
            rec = await coordinator.client.announce_now(
                call.data["text"], priority=call.data.get("priority", "normal"),
                request_id=call.data.get("request_id"),
                voice=call.data.get("voice"))
        except RefusedError as exc:
            # A refusal is something the caller can correct (the switch is
            # off, the DJ's speaker is paused, the words are too long), so it
            # is a ServiceValidationError: Home Assistant answers a REST caller
            # 400 and shows it as the caller's to fix, never as an internal
            # error. A service that cannot be reached stays a HomeAssistantError.
            raise ServiceValidationError(ANNOUNCE_NOW_REFUSALS.get(
                exc.reason, f"Announce now refused: {exc.reason}")) from exc
        except RadioServiceError as exc:
            raise _voice_error("announce now", exc) from exc
        return {k: rec.get(k) for k in ANNOUNCE_NOW_RESPONSE if k in rec}

    async def announce_now_cancel(call: ServiceCall) -> dict[str, Any]:
        coordinator = _coordinator(hass)
        try:
            rec = await coordinator.client.announce_now_cancel(call.data["id"])
        except RadioServiceError as exc:
            raise _voice_error("announce now cancel", exc) from exc
        # a request already handed to Music Assistant cannot be stopped:
        # its state says so, the call does not pretend otherwise
        return {k: rec.get(k) for k in ("id", "state")}

    hass.services.async_register(
        DOMAIN, SERVICE_ANNOUNCE_NOW, announce_now, schema=ANNOUNCE_NOW_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL)
    hass.services.async_register(
        DOMAIN, SERVICE_ANNOUNCE_NOW_CANCEL, announce_now_cancel,
        schema=ANNOUNCE_NOW_CANCEL_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL)

    # THE FIVE VOICE MUTATIONS ARE AN ADMINISTRATOR'S (TASK-A5-01B,
    # A5-01-F4), as every voice-library change over the websocket and the
    # upload view already are (F-01-02): they rename, retune, annotate,
    # replace and delete station-wide voices. Home Assistant's own admin
    # service gate decides, exactly as for its core admin services:
    #   * a call made BY A PERSON (context.user_id set) runs only for an
    #     administrator; a non-administrator is refused Unauthorized, and
    #     an id that resolves to no user (deleted, stale) is refused too
    #     (UnknownUser, an Unauthorized) -- before the backend is asked;
    #   * a call with NO user -- an automation, a script, a scene, Home
    #     Assistant itself -- runs: only an administrator can write one.
    #     An automation a person starts (automation.trigger) can run in a
    #     fresh context with no user, so it reaches the service as the
    #     automation, not as that person (E6 review N-6; accepted by the
    #     Owner 12-01: the administrator wrote it, and the gate for a
    #     person's own call is unchanged).
    # announce_now / announce_now_cancel, the request and feedback services
    # are listener actions and stay open (household automations, voice
    # assistants). Ids, schemas and responses are unchanged.
    slot_schema = vol.In(["custom_1", "custom_2", "custom_3"])
    # any shelved voice may be renamed; the backend refuses unknown ids
    async_register_admin_service(
        hass, DOMAIN, SERVICE_VOICE_RENAME, voice_rename,
        schema=vol.Schema({vol.Required("voice_id"): cv.string,
                           vol.Required("name"): cv.string}))
    async_register_admin_service(
        hass, DOMAIN, SERVICE_VOICE_DELETE, voice_delete,
        schema=vol.Schema({vol.Required("slot"): slot_schema}))
    # any shelved voice may carry a note; the backend refuses unknown ids
    async_register_admin_service(
        hass, DOMAIN, SERVICE_VOICE_NOTE, voice_note,
        schema=vol.Schema({vol.Required("voice_id"): cv.string,
                           vol.Required("note"): cv.string}))
    # built-in voices only; the backend refuses a cloned voice
    async_register_admin_service(
        hass, DOMAIN, SERVICE_VOICE_TUNING, voice_tuning,
        schema=vol.Schema({vol.Required("voice_id"): cv.string,
                           vol.Required("speed"): vol.Coerce(float),
                           vol.Required("pause"): vol.Coerce(float)}))
    async_register_admin_service(
        hass, DOMAIN, SERVICE_VOICE_UPLOAD, voice_upload,
        schema=vol.Schema({vol.Required("slot"): slot_schema,
                           vol.Required("sample_b64"): cv.string,
                           # "I have permission to create and use this
                           # voice in Parlorwave." -- required, and only
                           # true will do
                           vol.Required("authorized"): cv.boolean}))


async def calendar_follow(hass: HomeAssistant, coordinator, result, *, caller_is_admin: bool,
                          caller_source: str) -> tuple[bool, str | None, str, dict | None]:
    """A backend answer that carries `calendar_write` -- a change to make on
    the dedicated ParlorWave Announcements calendar -- is made HERE, in Home
    Assistant (calendar_write.perform: that one calendar, refused by entity
    for every other), then the backend is told it is made and its store
    follows; its answer is the one returned. (ok, reason, sentence, the
    backend's follow-up answer). A refusal has changed nothing."""
    from . import calendar_write
    plan = result.get("calendar_write") if isinstance(result, dict) else None
    publisher = getattr(coordinator, "context_publisher", None)
    selected = list(getattr(publisher, "calendar_entities", None) or [])
    designated = getattr(publisher, "announcement_calendar", "")
    done = await calendar_write.perform(hass, selected, plan, designated)
    if not done.get("ok"):
        return False, done.get("reason"), str(done.get("message") or ""), None
    if not plan.get("entry_id"):
        # a new announcement, a move or a change to every later one: the
        # calendar IS the record; the backend's copy follows at this sync
        if publisher is not None:
            await publisher.async_refresh_announcements()
        return True, done.get("reason") or plan.get("reason"), str(plan.get("said") or "Done."), None
    try:
        follow = await coordinator.client.programming_act(
            plan.get("entry_id"), plan.get("action"), confirm=True,
            caller_is_admin=caller_is_admin, caller_source=caller_source,
            text=plan.get("text"), calendar_written=True)
    except RadioServiceError:
        follow = None
    if publisher is not None:
        await publisher.async_refresh_announcements()
    if not isinstance(follow, dict) or not follow.get("ok"):
        return True, "calendar_changed_store_behind", (
            "The ParlorWave Announcements calendar has the change; the station catches up "
            "within a few minutes."), follow if isinstance(follow, dict) else None
    return True, follow.get("reason"), str(follow.get("message") or "Done."), follow


async def _act_with_calendar(hass: HomeAssistant, coordinator, msg, *, caller_is_admin: bool,
                             caller_source: str) -> dict[str, Any]:
    """The card's control: one POST /programming/act; an announcement on the
    dedicated calendar is then changed there (calendar_follow)."""
    result = await coordinator.client.programming_act(
        msg["entry_id"], msg["action"], confirm=bool(msg.get("confirm")),
        caller_is_admin=caller_is_admin, caller_source=caller_source, text=msg.get("text"))
    if not (isinstance(result, dict) and isinstance(result.get("calendar_write"), dict)):
        return result
    ok, reason, said, follow = await calendar_follow(
        hass, coordinator, result, caller_is_admin=caller_is_admin, caller_source=caller_source)
    if ok and follow:
        return follow
    return {"ok": ok, "reason": reason, "message": said, "stored": ok}


async def _mix_with_calendar(hass: HomeAssistant, coordinator, result, *,
                             caller_is_admin: bool, caller_source: str):
    """The mix door's answer, with a yes to an announcement change on the
    dedicated calendar made there; the reply is the outcome."""
    if not (isinstance(result, dict) and isinstance(result.get("calendar_write"), dict)):
        return result
    ok, reason, said, _ = await calendar_follow(
        hass, coordinator, result, caller_is_admin=caller_is_admin, caller_source=caller_source)
    out = {k: v for k, v in result.items() if k != "calendar_write"}
    out.update(ok=ok, reason=reason, reply=said)
    return out


async def mix_caller(hass: HomeAssistant, context) -> tuple[bool, str]:
    """Who is asking through the conversational `mix` service (OD-A6-01):
    in Home Assistant both an unattributed Assist voice satellite and an
    automation call with no user, so no user is a ROOM VOICE -- never an
    administrator ("assist_unattributed"). A user id is looked up: an
    administrator or not ("assist_user"); an id no user answers to (deleted,
    stale) fails closed to a listener ("assist_unknown_user"). Automations
    that administer programming use the admin services, never this door."""
    uid = getattr(context, "user_id", None)
    if not uid:
        return False, "assist_unattributed"
    try:
        user = await hass.auth.async_get_user(uid)
    except Exception:  # noqa: BLE001 - unreadable is unknown: fails closed
        user = None
    if user is None:
        return False, "assist_unknown_user"
    return bool(getattr(user, "is_admin", False)), "assist_user"


def _register_views(hass: HomeAssistant) -> None:
    """The authenticated upload view, once per process. Like static paths
    and websocket commands, a Home Assistant view cannot be unregistered,
    so it is registered once and resolves the live coordinator per request
    (never captured) -- a reloaded entry's uploads reach the current
    client."""
    if hass.data.get(DATA_VIEW_REGISTERED):
        return
    from .http import (BreakAudioView, BulletinAudioView, DiagnosticsExportView,
                       VoiceSampleView)
    hass.http.register_view(VoiceSampleView())
    hass.http.register_view(BulletinAudioView())
    hass.http.register_view(BreakAudioView())
    hass.http.register_view(DiagnosticsExportView())
    hass.data[DATA_VIEW_REGISTERED] = True


# --- panel ----------------------------------------------------------------

async def _register_panel(hass: HomeAssistant) -> None:
    from homeassistant.components import frontend, panel_custom

    root = hass.config.path("custom_components", DOMAIN, "panel")
    # The static path is process-global and cannot be unregistered: register
    # it exactly once, whatever the number of setups (options-triggered
    # reloads, unload/setup cycles) this process sees.
    if not hass.data.get(DATA_STATIC_REGISTERED):
        try:
            from homeassistant.components.http import StaticPathConfig
            await hass.http.async_register_static_paths(
                [StaticPathConfig(PANEL_STATIC_BASE, root, cache_headers=False)])
        except ImportError:  # older cores
            hass.http.register_static_path(PANEL_STATIC_BASE, root,
                                           cache_headers=False)
        hass.data[DATA_STATIC_REGISTERED] = True
    if PANEL_URL_PATH in hass.data.get("frontend_panels", {}):
        # A Lovelace dashboard (or another integration) owns the path. Say
        # so: a silently missing sidebar entry is hard to diagnose.
        _LOGGER.warning("panel path %r is already registered; the Parlorwave Radio "
                        "sidebar panel was NOT added", PANEL_URL_PATH)
        return
    # The panel is loaded as an ES module from a fixed URL. The static path
    # sends no Cache-Control, so browsers apply heuristic caching and keep
    # an old script across deploys until a hard refresh -- a redeployed
    # panel that nobody sees. Version the URL by what the route can actually
    # serve, and prune anything that would answer with something else; see
    # panel_asset_version. File I/O belongs off the event loop.
    digest, removed = await hass.async_add_executor_job(panel_asset_version, root)
    for name in removed:
        _LOGGER.warning("removed stale pre-compressed panel asset %r: it did not "
                        "match %s and Home Assistant would have served it to every "
                        "browser that accepts compression", name, PANEL_FILE)
    await panel_custom.async_register_panel(
        hass,
        webcomponent_name="parlorwave-radio-panel",
        frontend_url_path=PANEL_URL_PATH,
        module_url=f"{PANEL_STATIC_BASE}/{PANEL_FILE}?v={digest}",
        sidebar_title=PANEL_TITLE,
        sidebar_icon="mdi:radio-tower",
        require_admin=False,
        embed_iframe=False,
    )


def _remove_panel(hass: HomeAssistant) -> None:
    from homeassistant.components import frontend
    try:
        frontend.async_remove_panel(hass, PANEL_URL_PATH)
    except Exception:  # panel already gone; unload must not fail on this
        _LOGGER.debug("panel already removed")

# --- On-demand Booth data over the HA websocket --------------------------------
# Lyrics, the queue view, program history, the voice shelves, voice
# preview and the Newsroom are DEMAND data: fetched when a drawer opens or
# a button is pressed, never polled into entity attributes (lyrics alone
# can be kilobytes). Each command proxies ONE bounded Parlorwave Radio
# service call through the config entry's client; the browser never holds a
# Parlorwave Radio service credential.
#
# All but nine are read-only. The exceptions are the Newsroom's save and
# feed test, the on-air station's start and stop, the two voice settings
# (a voice's scope and the default announcement voice), Switch DJ, choosing
# the DJ voice by id, and Automatic DJ shifts, each named as such where it
# is registered. Only station_live_start can write
# to a queue -- one explicitly named, backend-proven isolated speaker --
# and no command here issues a transport action.

_WS_REGISTERED = DATA_WS_REGISTERED


def _ws_coordinator(hass: HomeAssistant) -> ParlorwaveRadioCoordinator | None:
    for coordinator in (hass.data.get(DOMAIN) or {}).values():
        return coordinator
    return None


def _key_refused(coordinator) -> bool:
    """Did the last refresh fail because the service REFUSED this entry's
    key (it answered: 401), rather than because it did not answer at all?
    The coordinator raises ConfigEntryAuthFailed for exactly that case and
    keeps it as its last_exception. A transport failure is anything else."""
    from homeassistant.exceptions import ConfigEntryAuthFailed
    return (not getattr(coordinator, "last_update_success", True)
            and isinstance(getattr(coordinator, "last_exception", None),
                           ConfigEntryAuthFailed))


#: what an automation may send programming_save_policy (the backend validates
#: every value again and refuses what it cannot keep)
PROGRAMMING_POLICY_FIELDS = ("subject", "mode", "every_n", "level", "date_start", "date_end",
                             "weekdays", "time_start", "time_end", "policy_id", "player",
                             "all_stations")


async def _register_programming_services(hass: HomeAssistant, client) -> None:
    """Programming Calendar E6 (OD-A6-01, PC-5): the administrator's three
    doors -- programming_save_policy / programming_cancel /
    programming_suspend -- exist only while the backend says its calendar is
    on (GET /programming/admin "enabled": true). An install without it never
    shows them; an older backend, or one that cannot be asked, is off (and a
    reload after the calendar was switched off takes them away again).

    Home Assistant's own admin service gate decides who may call them,
    exactly as for the voice services:
      * a person (context.user_id set) only as an administrator: a
        non-administrator is refused Unauthorized and an id no user answers
        to UnknownUser, before the backend is asked; such a call reaches the
        backend as "ha_admin";
      * no user -- an automation, a script, which only an administrator can
        write -- runs, as "ha_automation".
    Assist's conversation never calls them; a room voice uses the mix door,
    where standing programming is refused. The backend holds the same line
    (programming_calendar_off with its calendar off, admin_required for any
    other caller), and saving or cancelling without confirm: true is only a
    proposal there: the read-back, nothing stored -- as is a rest that lifts
    a keep-out on every station ("*", or an all-stations keep-out)."""
    try:
        st = await client.programming_admin_status()
        on = isinstance(st, dict) and st.get("enabled") is True
    except RadioServiceError:
        on = False
    if not on:
        for service in PROGRAMMING_SERVICES:
            if hass.services.has_service(DOMAIN, service):
                hass.services.async_remove(DOMAIN, service)
        return
    if hass.services.has_service(DOMAIN, SERVICE_PROGRAMMING_SAVE_POLICY):
        return

    def _source(call: ServiceCall) -> str:
        # the admin gate has already refused every person who is not an
        # administrator, and every id no user answers to
        return "ha_admin" if getattr(call.context, "user_id", None) else "ha_automation"

    async def _relay(what: str, fetch) -> dict[str, Any]:
        try:
            rec = await fetch()
        except RadioServiceError as exc:
            raise HomeAssistantError(f"{what} failed: {exc}") from exc
        rec = rec if isinstance(rec, dict) else {}
        if rec.get("ok") is not True:
            raise HomeAssistantError(rec.get("message") or f"{what} refused: "
                                                           f"{rec.get('reason') or 'unknown'}")
        return rec

    async def save_policy(call: ServiceCall) -> dict[str, Any]:
        coordinator = _coordinator(hass)
        fields = {k: call.data[k] for k in PROGRAMMING_POLICY_FIELDS if k in call.data}
        return await _relay("programming save policy", lambda: coordinator.client
                            .programming_save_policy(fields, confirm=bool(call.data.get("confirm")),
                                                     caller_source=_source(call)))

    async def cancel(call: ServiceCall) -> dict[str, Any]:
        coordinator = _coordinator(hass)
        return await _relay("programming cancel", lambda: coordinator.client.programming_cancel(
            call.data["policy_id"], confirm=bool(call.data.get("confirm")),
            caller_source=_source(call)))

    async def suspend(call: ServiceCall) -> dict[str, Any]:
        coordinator = _coordinator(hass)
        return await _relay("programming suspend", lambda: coordinator.client.programming_suspend(
            call.data.get("target") or "*", until=call.data.get("until"),
            hours=call.data.get("hours"), confirm=bool(call.data.get("confirm")),
            caller_source=_source(call)))

    async_register_admin_service(
        hass, DOMAIN, SERVICE_PROGRAMMING_SAVE_POLICY, save_policy,
        schema=vol.Schema({
            vol.Required("subject"): cv.string,
            vol.Required("mode"): vol.In(["cadence", "prefer", "avoid"]),
            vol.Optional("every_n"): vol.All(vol.Coerce(int), vol.Range(min=2, max=10)),
            vol.Optional("level"): vol.In(["light", "normal", "heavy"]),
            vol.Optional("date_start"): cv.string,
            vol.Optional("date_end"): cv.string,
            vol.Optional("weekdays"): [vol.Any(vol.Coerce(int), cv.string)],
            vol.Optional("time_start"): cv.string,
            vol.Optional("time_end"): cv.string,
            vol.Optional("policy_id"): cv.string,
            vol.Optional("player"): cv.string,
            vol.Optional("all_stations"): cv.boolean,
            vol.Optional("confirm", default=False): cv.boolean}),
        supports_response=SupportsResponse.OPTIONAL)
    async_register_admin_service(
        hass, DOMAIN, SERVICE_PROGRAMMING_CANCEL, cancel,
        schema=vol.Schema({vol.Required("policy_id"): cv.string,
                           vol.Optional("confirm", default=False): cv.boolean}),
        supports_response=SupportsResponse.OPTIONAL)
    async_register_admin_service(
        hass, DOMAIN, SERVICE_PROGRAMMING_SUSPEND, suspend,
        schema=vol.Schema({vol.Optional("target", default="*"): cv.string,
                           vol.Optional("until"): cv.string,
                           vol.Optional("hours"): vol.All(vol.Coerce(float),
                                                          vol.Range(min=0, max=168)),
                           vol.Optional("confirm", default=False): cv.boolean}),
        supports_response=SupportsResponse.OPTIONAL)


def _register_websocket(hass: HomeAssistant) -> None:
    if hass.data.get(_WS_REGISTERED):
        return
    hass.data[_WS_REGISTERED] = True
    from homeassistant.components import websocket_api

    def _command(ws_type: str, fetch, extra_schema=None, admin: bool = False,
                 with_user: bool = False):
        """One command. `admin` puts Home Assistant's own administrator
        gate in front of it (websocket_api.require_admin): a write that
        changes the config entry is the options flow's kind of change, and
        the options flow is an administrator's page. `with_user` hands
        `fetch` the signed-in user as a third argument (or None)."""
        schema = {vol.Required("type"): ws_type}
        schema.update(extra_schema or {})

        async def handler(hass, connection, msg):
            coordinator = _ws_coordinator(hass)
            if coordinator is None:
                connection.send_error(msg["id"], "not_ready",
                                      "ParlorWave Radio is not set up")
                return
            try:
                result = await (fetch(coordinator, msg, getattr(connection, "user", None))
                                if with_user else fetch(coordinator, msg))
            except RadioServiceError as exc:
                # a failure of the service itself is one Settings must not
                # keep calling Ready (coordinator.invalidate_health)
                if is_service_failure(exc):
                    coordinator.invalidate_health()
                connection.send_error(msg["id"], "backend", str(exc))
                return
            connection.send_result(msg["id"], result)
        handler = websocket_api.async_response(handler)
        if admin:
            handler = websocket_api.require_admin(handler)
        handler = websocket_api.websocket_command(schema)(handler)
        websocket_api.async_register_command(hass, handler)

    _command("parlorwave_radio/lyrics",
             lambda c, m: c.client.now_lyrics())
    _command("parlorwave_radio/queue",
             lambda c, m: c.client.now_queue(m.get("recent", 5),
                                             m.get("upcoming", 10)),
             {vol.Optional("recent"): int, vol.Optional("upcoming"): int})
    _command("parlorwave_radio/waveform",
             lambda c, m: c.client.current_waveform(m.get("queue_id")),
             {vol.Optional("queue_id"): str})
    _command("parlorwave_radio/history",
             lambda c, m: c.client.program_history(m.get("limit", 10)),
             {vol.Optional("limit"): int})
    # The programming agenda: what is on now, coming up, resting and just
    # finished, across announcements, the Programming Calendar and each
    # queue's temporary mix. A READ, and for every signed-in listener (the
    # calendar plan's UI-8: viewing is for everyone); nothing here changes
    # programming, and an older backend answers 404 as a backend error.
    _command("parlorwave_radio/programming",
             lambda c, m: c.client.programming_agenda())
    # The card's controls: Rest / Resume / Cancel on one agenda entry, or
    # back_to_normal for everything. For every signed-in listener (anyone may
    # cancel a scheduled song, rest tonight and resume); the backend holds
    # the administrator's actions to the signed-in user being one, exactly
    # as on the mix door (OD-A6-01).
    # Cancel and Edit on an announcement (slice 3b): a Request Line one is
    # changed in the backend's store; one on the dedicated ParlorWave
    # Announcements calendar is changed in that calendar, here
    # (_act_with_calendar). `text` is an edit's new words.
    _command("parlorwave_radio/programming_act",
             lambda c, m, user: _act_with_calendar(
                 hass, c, m, caller_is_admin=bool(user is not None and user.is_admin),
                 caller_source="panel"),
             {vol.Required("entry_id"): vol.All(str, vol.Length(min=1, max=200)),
              vol.Required("action"): vol.In(("rest", "resume", "cancel", "back_to_normal",
                                              "edit")),
              vol.Optional("confirm"): bool,
              vol.Optional("text"): vol.All(str, vol.Length(min=1, max=500))},
             with_user=True)
    # Broadcast Diagnostics (Settings, support details): why each DJ break
    # aired as written, aired as the station's own line, or did not air.
    # Read-only, and for administrators: it carries the drafts the station
    # refused, which the Air Check never shows. The id is the public 16-hex
    # one Air Check and Break History already carry, never a break's token.
    _command("parlorwave_radio/broadcast_diagnostics_list",
             lambda c, m: c.client.broadcast_diagnostics(
                 m.get("limit", 25), m.get("kind", "dj_break"), m.get("before"),
                 m.get("outcome"), m.get("reason")),
             {vol.Optional("limit"): vol.All(int, vol.Range(min=1, max=200)),
              vol.Optional("kind"): vol.In(["dj_break", "news_intro", "announcement", "all"]),
              vol.Optional("before"): str, vol.Optional("outcome"): str,
              vol.Optional("reason"): str},
             admin=True)
    _command("parlorwave_radio/broadcast_diagnostics_detail",
             lambda c, m: c.client.broadcast_diagnostic(m["opportunity_id"]),
             {vol.Required("opportunity_id"): vol.Match(r"^[0-9a-f]{16}$")},
             admin=True)
    _command("parlorwave_radio/voices",
             lambda c, m: c.client.voices_library())

    _command("parlorwave_radio/station_settings",
             lambda c, m: c.client.station_settings())

    async def _announcements(coordinator, msg):
        """The backend's announcements status, plus the one fact only this
        integration holds: WHICH calendars are being observed (the same
        selection the context publisher reads; there is no second
        selector)."""
        result = await coordinator.client.announcements_status()
        status = getattr(coordinator, "context_status", None) or {}
        calendar = status.get("calendar") or {}
        result["calendars"] = list(calendar.get("entities") or [])
        result["calendars_failed"] = list(calendar.get("failed") or [])
        return result
    _command("parlorwave_radio/announcements", _announcements)

    async def _station_save(coordinator, msg):
        result = await coordinator.client.save_station_settings(
            msg.get("station") or {})
        await coordinator.async_request_refresh()
        return result
    _command("parlorwave_radio/station_save", _station_save,
             {vol.Required("station"): dict})

    # Dial Stations. Configuration and a
    # dry run ONLY: none of the three reaches a player, a queue or the
    # coordinator's refresh -- a preview changes nothing there is to refresh.
    _command("parlorwave_radio/station_dial",
             lambda c, m: c.client.station_dial())
    _command("parlorwave_radio/station_dial_save",
             lambda c, m: c.client.save_station_dial(m.get("presets")),
             {vol.Required("presets"): list})
    _command("parlorwave_radio/station_preview",
             lambda c, m: c.client.station_preview(
                 m.get("intent"), m.get("count", 25), m.get("variant", 0)),
             {vol.Required("intent"): dict, vol.Optional("count"): int,
              vol.Optional("variant"): int})

    # The on-air station (Station Programmer, Mode 2). Two reads -- its state
    # and the speakers it may run on -- and the two commands that are NOT
    # read-only, named as such: START appends a station's opening runway to
    # the ONE speaker the request names (never an inferred one; the backend
    # proves it isolated first), and STOP ends programming and sends
    # nothing to Music Assistant. The target is required by the schema.
    # START is the one command for every way a station begins -- the
    # Station tab, the Request Line (an intent) and the Dial (a preset_id,
    # origin "dial") -- so no caller has a start path of its own.
    _command("parlorwave_radio/station_live",
             lambda c, m: c.client.station_live())
    _command("parlorwave_radio/station_live_targets",
             lambda c, m: c.client.station_live_targets())
    # `handover` is the house speaker's confirmed takeover: the token the
    # backend's handover_required answer gave, what happens to the songs
    # already queued there and, to replace any, each selected song's id. It
    # names nothing else and is checked again by the backend against the
    # queue as it is now.
    _command("parlorwave_radio/station_live_start",
             lambda c, m: c.client.station_live_start(
                 m["target"], preset_id=m.get("preset_id"),
                 intent=m.get("intent"), variant=m.get("variant"),
                 origin=m.get("origin"), handover=m.get("handover"),
                 takeover=m.get("takeover")),
             {vol.Required("target"): str, vol.Optional("preset_id"): str,
              vol.Optional("intent"): dict, vol.Optional("variant"): int,
              vol.Optional("origin"): vol.In(("station_tab", "dial")),
              vol.Optional("handover"): {
                  vol.Required("token"): vol.All(str, vol.Length(min=1, max=64)),
                  vol.Required("upcoming"): vol.In(("keep", "replace")),
                  # replace: the songs the person selected, each by id
                  vol.Optional("remove"): vol.All(
                      [vol.All(str, vol.Length(min=1, max=64))],
                      vol.Length(max=64))},
              # an idle house speaker playing another source: the token of
              # the takeover_required question the person confirmed
              vol.Optional("takeover"): vol.All(str, vol.Length(min=1, max=64))})
    _command("parlorwave_radio/station_live_stop",
             lambda c, m: c.client.station_live_stop())
    # The person's answer to a pending Autoplay restore after a house
    # handover (restore | dismiss). Writes at most that one queue's flag.
    _command("parlorwave_radio/station_live_autoplay",
             lambda c, m: c.client.station_live_autoplay(m["decision"]),
             {vol.Required("decision"): vol.In(("restore", "dismiss"))})
    # alpha.4: the Request Line's single song -- ONE item, next, on the
    # speaker the DJ is on now (the backend resolves the speaker and the
    # song; nothing here names a queue).
    # Mix directives: the Request Line's words about the MIX, read by the
    # backend (the same reader Assist reaches through the `mix` service).
    # mix writes only the directive; the backend's boundary pass is what
    # may put ONE song next, under every queue rule. mix_status is a read.
    # The panel's caller is the signed-in user: an administrator's words may
    # reach standing programming (OD-A6-01); everyone else's are a listener's.
    async def _mix(coordinator, msg, user):
        admin = bool(user is not None and user.is_admin)
        result = await coordinator.client.mix(msg["text"], caller_is_admin=admin,
                                              caller_source="panel")
        return await _mix_with_calendar(hass, coordinator, result, caller_is_admin=admin,
                                        caller_source="panel")
    _command("parlorwave_radio/mix",
             lambda c, m, user: _mix(c, m, user),
             {vol.Required("text"): vol.All(str, vol.Length(min=1, max=300))},
             with_user=True)
    _command("parlorwave_radio/mix_status",
             lambda c, m: c.client.mix_status())
    _command("parlorwave_radio/request_song",
             lambda c, m: c.client.request_song(m["title"], m.get("artist") or ""),
             {vol.Required("title"): vol.All(str, vol.Length(min=1, max=120)),
              vol.Optional("artist"): vol.All(str, vol.Length(max=120))})

    # The Request Line's typed announcement (owner 11-18): queued in the
    # backend's ANNOUNCEMENT SCHEDULER, not sent straight to Announce Now. It
    # waits behind News and program audio already on its way, follows the
    # Endless Mix wait, is bound to the DJ's speaker and session, and is one
    # announcement per request_id. A refusal is an ANSWER here ({"refused":
    # reason}), so the panel can say it in its own words.
    async def _announce_request(coordinator, msg):
        try:
            rec = await coordinator.client.announce_request(
                msg["text"], msg["request_id"], msg.get("delivery"))
        except RefusedError as exc:
            return {"refused": exc.reason}
        return {k: rec[k] for k in ANNOUNCE_REQUEST_VIEW if k in rec}
    _command("parlorwave_radio/announce_request", _announce_request,
             {vol.Required("text"): vol.All(str, vol.Length(min=1, max=240)),
              vol.Required("request_id"): vol.All(str, vol.Match(r"^rl-[0-9a-f]{16}$")),
              vol.Optional("delivery"): vol.In(("now", "next"))})

    # ... and followed to its outcome: a READ of that one announcement. The
    # announcement is named by `announcement_id`, never `id`: Home
    # Assistant's websocket owns `id` (its own integer message id), and a
    # command schema that redefines it rejects every message before this
    # handler runs ("expected str at 'id'", Lab HA OS rehearsal R-B1).
    async def _announce_request_status(coordinator, msg):
        rec = await coordinator.client.announce_request_get(msg["announcement_id"])
        return {k: rec[k] for k in ANNOUNCE_REQUEST_VIEW if k in rec}
    _command("parlorwave_radio/announce_request_status", _announce_request_status,
             {vol.Required("announcement_id"): vol.All(str, vol.Match(r"^[0-9a-f]{16}$"))})

    # A preview is audio for THIS browser and nothing else: the backend
    # synthesizes a line and hands the bytes back. It never reaches Music
    # Assistant, a queue, a break or an announcement. `text` is a short line
    # the owner typed (bounded here and again by the backend).
    async def _preview(coordinator, msg):
        audio, ctype = await coordinator.client.voice_preview(
            msg["voice_id"], msg.get("speed"), msg.get("pause"),
            msg.get("text"))
        import base64
        return {"content_type": ctype,
                "audio_b64": base64.b64encode(audio).decode("ascii")}
    _command("parlorwave_radio/voice_preview", _preview,
             {vol.Required("voice_id"): str,
              vol.Optional("speed"): vol.Coerce(float),
              vol.Optional("pause"): vol.Coerce(float),
              vol.Optional("text"): vol.All(
                  str, vol.Length(max=VOICE_PREVIEW_MAX_CHARS))})

    # NOT read-only, and named as such: the two voice SETTINGS the Booth
    # changes. What a voice is allowed for (dj / announcement / both) is
    # the owner's grant; which allowed voice reads an announcement that
    # names none is a preference that grants nothing. Neither reaches
    # playback. The select entity lists voices by name and scope, so both
    # invalidate the cached shelf.
    async def _voice_setting(coordinator, call):
        result = await call
        coordinator.invalidate_voice_library()
        await coordinator.async_request_refresh()
        return result
    _command("parlorwave_radio/voice_scope",
             lambda c, m: _voice_setting(c, c.client.voice_scope(
                 m["voice_id"], m["scope"])),
             {vol.Required("voice_id"): vol.All(str, vol.Length(min=1, max=64)),
              vol.Required("scope"): vol.In(VOICE_SCOPES)},
             admin=True)
    _command("parlorwave_radio/voice_announcement_default",
             lambda c, m: _voice_setting(c, c.client.voice_announcement_default(
                 m.get("voice_id") or "")),
             {vol.Optional("voice_id"): vol.All(str, vol.Length(max=64))},
             admin=True)
    # NOT read-only either: Switch DJ selects the next voice allowed to be
    # the DJ. It takes NO argument -- the backend decides the next voice
    # from its own lineup -- and it is the same dj.persona.voice write the
    # Voice select makes: nothing is spoken, no queue is touched, and the
    # next DJ break rendered uses the new voice. The select lists the
    # current voice by name, so the shelf is invalidated like the others.
    _command("parlorwave_radio/voice_switch_dj",
             lambda c, m: _voice_setting(c, c.client.voice_switch_dj()))

    # NOT read-only: choose the DJ voice BY ITS ID (Custom Voice Reliability
    # V1, Lab 9d42589 row 5a). The Booth's library radio and "Use this
    # voice" went through the Voice select entity by NAME, whose options are
    # the coordinator's cached shelf: a voice created a moment ago was in
    # the live library and not yet in the entity's options, so Home
    # Assistant refused it ("Almost there -- pick it from My Voices", where
    # the same refusal waited). The backend's /voices/select is the one
    # writer either way, and it proves a voice speaks before it changes
    # anything; its refusal comes back in its own words.
    _command("parlorwave_radio/voice_select",
             lambda c, m: _voice_setting(c, c.client.voices_select(
                 m["voice_id"])),
             {vol.Required("voice_id"): vol.All(str, vol.Length(min=1, max=64))})

    # --- Voice Library ----------------------------------------------------
    # Recordings kept apart from the three Custom slots. Listing and playing
    # are read-only for playback (listing may copy a slot's recording in from
    # the voice engine). Rename / archive / delete change only the library.
    # Assign puts a kept recording into a slot -- the same acknowledged,
    # staged replace the Booth makes -- and keeps the slot's previous
    # recording first. Deleting names the recording, to be sure.
    _command("parlorwave_radio/voice_collection",
             lambda c, m: c.client.voice_collection())

    async def _collection_audio(coordinator, msg):
        audio, ctype = await coordinator.client.voice_collection_audio(
            msg["entry_id"])
        import base64
        return {"content_type": ctype,
                "audio_b64": base64.b64encode(audio).decode("ascii")}
    _entry = vol.All(str, vol.Length(min=16, max=16))
    _command("parlorwave_radio/voice_collection_audio", _collection_audio,
             {vol.Required("entry_id"): _entry})
    _command("parlorwave_radio/voice_collection_rename",
             lambda c, m: c.client.voice_collection_action(
                 m["entry_id"], "rename", {"name": m["name"]}),
             {vol.Required("entry_id"): _entry,
              vol.Required("name"): vol.All(str, vol.Length(min=1, max=40))},
             admin=True)
    _command("parlorwave_radio/voice_collection_archive",
             lambda c, m: c.client.voice_collection_action(
                 m["entry_id"], "archive", {"archived": m["archived"]}),
             {vol.Required("entry_id"): _entry,
              vol.Required("archived"): bool},
             admin=True)
    _command("parlorwave_radio/voice_collection_assign",
             lambda c, m: _voice_setting(c, c.client.voice_collection_action(
                 m["entry_id"], "assign",
                 {"slot": m["slot"], "authorized": True,
                  "consent_version": m["consent_version"]})),
             {vol.Required("entry_id"): _entry,
              vol.Required("slot"): vol.In(("custom_1", "custom_2",
                                            "custom_3")),
              # the owner's acknowledgement, as at the upload door
              vol.Required("authorized"): True,
              vol.Required("consent_version"): VOICE_CONSENT_VERSION},
             admin=True)
    _command("parlorwave_radio/voice_collection_delete",
             lambda c, m: c.client.voice_collection_action(
                 m["entry_id"], "delete", {"confirm": m["confirm"]}),
             {vol.Required("entry_id"): _entry,
              vol.Required("confirm"): vol.All(str, vol.Length(min=1,
                                                               max=40))},
             admin=True)

    # NOT read-only: Automatic DJ shifts -- on/off and a voice id per shift
    # ("" = unassigned). The backend refuses a voice not allowed for the
    # DJ; switching on, or changing the current shift's voice, settles the
    # current shift through the same selection write. Nothing is spoken
    # and no queue is touched.
    _command("parlorwave_radio/voice_shifts",
             lambda c, m: _voice_setting(c, c.client.voice_shifts(
                 {k: m[k] for k in ("enabled", "morning", "afternoon", "night")
                  if k in m})),
             {vol.Optional("enabled"): bool,
              vol.Optional("morning"): vol.All(str, vol.Length(max=64)),
              vol.Optional("afternoon"): vol.All(str, vol.Length(max=64)),
              vol.Optional("night"): vol.All(str, vol.Length(max=64))},
             admin=True)

    # --- Newsroom ---------------------------------------------------------
    # The Newsroom's own commands. One of them is NOT read-only, and that
    # is deliberate and bounded: the bulletin settings are a nested
    # document (a feed URL, a name, a schedule minute) that no entity
    # platform models well, and the backend is the only validator either
    # way. No command can reach playback -- saving settings never fetches
    # or contacts Music Assistant, and testing a feed writes nothing --
    # and the browser still never sees a service credential.

    _command("parlorwave_radio/news_status",
             lambda c, m: c.client.news_status())

    async def _news_save(coordinator, msg):
        result = await coordinator.client.save_news_settings(
            msg.get("bulletins") or {})
        # The Newsroom shows live state; a save that changed the schedule
        # or the source must not leave the screen describing the old one.
        await coordinator.async_request_refresh()
        return result
    # The Newsroom's configuration write is an administrator's command,
    # as the options flow is: it chooses which public feeds the station
    # fetches and reads on air and (RSS Newsroom M7) which bulletins it
    # generates. Anybody signed in can still READ the Newsroom and run its
    # Tests; only an administrator can change it.
    _command("parlorwave_radio/news_save", _news_save,
             {vol.Required("bulletins"): dict},
             admin=True)

    _command("parlorwave_radio/news_history",
             lambda c, m: c.client.news_history(m.get("limit", 20)),
             {vol.Optional("limit"): int})

    _command("parlorwave_radio/news_test",
             lambda c, m: c.client.test_news_feed(m.get("bulletins")),
             {vol.Optional("bulletins"): dict})

    # A TEXT feed's Test (RSS Newsroom M7): the backend's own profile of a
    # story feed -- health, depth, cadence, declared terms, sample stories.
    # Read-only like news_test: it fetches one public feed and writes
    # nothing. The licence is the owner's declaration and travels with the
    # request so the answer says what those terms permit.
    _command("parlorwave_radio/news_profile",
             lambda c, m: c.client.profile_news_source(m.get("feed_url", ""),
                                                        m.get("licence")),
             {vol.Required("feed_url"): vol.All(str, vol.Length(max=500)),
              vol.Optional("licence"): vol.All(str, vol.Length(max=32))})

    # --- the two optional services ----------------------------------------
    # Reading, saving and testing a Chatterbox-compatible voice engine and
    # an external writing model. The save is a settings write and nothing
    # else; the test is one bounded probe. Neither can reach playback, and
    # the browser never holds a service credential -- it is stored in the
    # backend and never returned.

    async def _services_read(coordinator, _msg):
        """The settings, with the backend's credential vocabulary left
        behind. The panel learns only WHETHER a key is saved -- never the
        key, and never the word the store keeps it under."""
        data = await coordinator.client.services_settings()
        out = dict(data or {})
        # The backend answers {ok, section, settings:{...}, ...} like every
        # other settings route; the two service documents are INSIDE
        # `settings`, and reading them off the top level silently produced
        # an empty form with every box blank and every switch off.
        stored = dict(out.get("settings") or {})
        for kind in ("voice_engine", "writer"):
            cfg = dict(stored.get(kind) or {})
            cfg["key_saved"] = bool(cfg.pop("api_key_set", False))
            cfg.pop("api_key", None)
            stored[kind] = cfg
        out["settings"] = stored
        return out
    _command("parlorwave_radio/services", _services_read)

    _command("parlorwave_radio/services_status",
             lambda c, m: c.client.services_status())

    async def _services_save(coordinator, msg):
        # The panel speaks of a `key`; the backend stores an `api_key`. The
        # rename is deliberate and lives HERE: the panel is the one place a
        # credential must never look at home, and a source-level test bans
        # the backend's own vocabulary for a credential from appearing in
        # it at all.
        patch = {}
        for kind, cfg in (msg.get("services") or {}).items():
            if kind not in ("voice_engine", "writer"):
                continue
            cfg = dict(cfg or {})
            if "key" in cfg:
                cfg["api_key"] = cfg.pop("key")
            patch[kind] = cfg
        result = await coordinator.client.save_services_settings(patch)
        # A service switched on or off changes what Settings reports about
        # the station; a save that is not reflected reads as one that did
        # not happen. The health report rides its own TTL, so it is
        # expired first: without that the refresh reused the report from
        # before the save, and Settings said "Not answering" about a model
        # just switched off (Lab Alpha 5 customer test, F4).
        coordinator.expire_health()
        await coordinator.async_request_refresh()
        return result
    _command("parlorwave_radio/services_save", _services_save,
             {vol.Required("services"): dict},
             admin=True)

    # THE BUTTON SITS UNDER THE ADDRESS FIELD, so it answers for that field:
    # the address (and a key, if one was typed rather than already saved)
    # travel with the request, are used for one call and are stored nowhere.
    # Testing before saving is the ordinary way a person finds out whether
    # what they just typed is right.
    def _test_override(msg):
        """What is on the screen, in the store's vocabulary.

        The browser says `key`, as it does everywhere else: the store's own
        word for a credential is not a word the panel is allowed to learn,
        and this is the one place the two meet -- the same translation
        services_save does."""
        out = {k: msg[k] for k in ("base_url", "provider", "model", "voice")
               if msg.get(k)}
        if msg.get("key"):
            out["api_key"] = msg["key"]
        return out or None

    _command("parlorwave_radio/service_test",
             lambda c, m: c.client.test_service(m["kind"], _test_override(m)),
             {vol.Required("kind"): vol.In(("voice_engine", "writer")),
              vol.Optional("base_url"): vol.All(cv.string, vol.Length(max=500)),
              vol.Optional("key"): vol.All(cv.string, vol.Length(max=500)),
              vol.Optional("provider"): vol.All(cv.string, vol.Length(max=60)),
              vol.Optional("model"): vol.All(cv.string, vol.Length(max=120)),
              vol.Optional("voice"): vol.All(cv.string, vol.Length(max=120))},
             admin=True)

    # Finding a writing model: a short list of named addresses, tried in
    # order. Bounded on the backend and never a network scan.
    _command("parlorwave_radio/writer_find",
             # The protocol is whichever the BACKEND offered in
             # writer_providers; naming a default here would bake an
             # inference host into the integration.
             lambda c, m: c.client.find_writer(m.get("base_url") or "",
                                               m.get("provider") or ""),
             {vol.Optional("base_url"): vol.All(cv.string, vol.Length(max=500)),
              vol.Optional("provider"): vol.All(cv.string, vol.Length(max=60))},
             admin=True)

    # --- Test Calendar -----------------------------------------------------
    # Answers ONE question honestly: what can Parlorwave see of this
    # calendar right now? Both halves of the path are reported, because
    # they fail differently and were previously indistinguishable --
    # Home Assistant may have no calendar selected or an unavailable one,
    # and the backend may simply never have received a snapshot.
    #
    # It republishes first, so the answer describes the calendar as it is
    # now rather than as it was up to ten minutes ago. Publishing stores
    # facts and nothing else: it plans no break, renders nothing and never
    # touches a queue. Event summaries come back for the screen because the
    # person who pressed the button owns the calendar; they are not logged.

    async def _calendar_test(coordinator, msg):
        publisher = getattr(coordinator, "context_publisher", None)
        # The publisher's OWN list, not the entry's: it is what actually
        # gets read every ten minutes, and a diagnostic that consults a
        # different copy can say "configured" about a calendar nothing is
        # reading.
        selected = list(getattr(publisher, "calendar_entities", None) or [])
        out: dict[str, object] = {"selected": selected, "entities": [],
                                  "published": False, "backend": None}
        if not selected:
            out["state"] = "no_calendar_selected"
            return out
        for entity_id in selected:
            state = hass.states.get(entity_id)
            out["entities"].append({
                "entity_id": entity_id,
                "name": (state.attributes.get("friendly_name")
                         if state else None) or entity_id,
                "available": bool(state is not None
                                  and state.state not in ("unavailable",
                                                          "unknown")),
            })
        if publisher is not None and not publisher.stopped:
            await publisher.async_publish()
            out["published"] = bool((publisher.status or {}).get("ok"))
            out["publish_error"] = (publisher.status or {}).get("error")
        out["backend"] = (await coordinator.client.calendar_diagnosis()
                          ).get("calendar")
        if not any(e["available"] for e in out["entities"]):
            out["state"] = "calendar_unavailable"
        elif not out["published"]:
            out["state"] = "publish_failed"
        elif not (out["backend"] or {}).get("received"):
            out["state"] = "backend_has_no_context"
        else:
            out["state"] = "ok"
        return out
    _command("parlorwave_radio/calendar_test", _calendar_test, admin=True)

    async def _weather_test(coordinator, msg):
        """The same shape as the calendar test, for the other half of the
        context the DJ is given. Republish first, then ask the backend what
        it now holds -- the two fail differently and the answer has to say
        which: no entity chosen, the entity not reporting, the publish
        failing, the station holding no snapshot, or a working weather
        with the sentence a break would carry."""
        publisher = getattr(coordinator, "context_publisher", None)
        # The publisher's OWN entity, not the entry's: it is what actually
        # gets read, and a diagnostic that consults a different copy can
        # say "configured" about an entity nothing is reading.
        selected = getattr(publisher, "weather_entity", None) or None
        out: dict[str, object] = {"selected": selected, "entity": None,
                                  "published": False, "backend": None}
        if not selected:
            out["state"] = "no_weather_selected"
            return out
        state = hass.states.get(selected)
        available = bool(state is not None
                         and state.state not in ("unavailable", "unknown"))
        out["entity"] = {
            "entity_id": selected,
            "name": (state.attributes.get("friendly_name")
                     if state else None) or selected,
            "available": available,
        }
        if publisher is not None and not publisher.stopped:
            await publisher.async_publish()
            out["published"] = bool((publisher.status or {}).get("ok"))
            out["publish_error"] = (publisher.status or {}).get("error")
        out["backend"] = (await coordinator.client.weather_diagnosis()
                          ).get("weather")
        if not available:
            out["state"] = "weather_unavailable"
        elif not out["published"]:
            out["state"] = "publish_failed"
        elif not (out["backend"] or {}).get("received"):
            out["state"] = "backend_has_no_context"
        else:
            out["state"] = "ok"
        return out
    _command("parlorwave_radio/weather_test", _weather_test, admin=True)

    # --- DJ-enabled speakers ----------------------------------------------
    # WHICH SPEAKERS PARLORWAVE RADIO MAY DJ ON, read and written from the
    # panel's own Settings screen.
    #
    # This moves no store of record. `settings.dj.outputs.enabled` in the
    # backend has always been the one copy of this list -- the integration's
    # options form never held it either, it only read it over the API and
    # wrote it back through set_enabled_outputs. The options form was simply
    # where the UI happened to be, and that placement is what sent people to
    # Devices & services, past a device page whose "Output" selector looks
    # like speaker setup and is not, to a gear icon nothing told them to
    # press. Two commands later the same two API calls are reachable from
    # the screen that is already about setup, and the options form keeps
    # working unchanged for anyone who goes there instead.
    #
    # Because the store did not move, there is nothing to migrate and no
    # state that can disagree with itself: an installation that already had
    # a speaker enabled still has it, and either surface shows what the
    # other one wrote.

    async def _outputs(coordinator, msg):
        from .config_flow import output_choices
        outputs = await coordinator.client.outputs()
        if not isinstance(outputs, dict) or not outputs.get("ok"):
            # Music Assistant could not be read. Say so; do NOT return an
            # empty inventory that a save could then write over the list.
            return {"ok": False, "reason": str(outputs.get("reason") or "unavailable"),
                    "speakers": [], "enabled": [], "selected": ""}
        dj = (await coordinator.client.dj_settings()).get("settings") or {}
        # A chosen speaker the listing no longer has is offered by the name
        # it was last listed under, never by its id (F6).
        choices, enabled = output_choices(outputs, dj, _output_names(hass, coordinator))
        return {"ok": True,
                "speakers": [{"id": c["value"], "name": c["label"]} for c in choices],
                "enabled": list(enabled),
                "selected": str(outputs.get("selected") or "")}
    _command("parlorwave_radio/outputs", _outputs)

    # The music services Music Assistant connects (Pandora): read only. The
    # account, its plan and its quality are Music Assistant's settings; this
    # only says what was found and what the account was seen to allow.
    async def _music_services(coordinator, msg):
        res = await coordinator.client.providers_status()
        if not isinstance(res, dict) or res.get("ok") is False:
            return {"ok": False, "services": []}
        rows = [r for r in res.get("services") or [] if isinstance(r, dict)]
        return {"ok": True, "services": rows}
    _command("parlorwave_radio/music_services", _music_services)

    # Music knowledge: may discovery ADD streamed artists and albums to the
    # Music Assistant library (opt-in, Owner 2026-12-21)? Reusing what the
    # library already holds needs no switch.
    async def _music_knowledge(coordinator, msg):
        dj = (await coordinator.client.dj_settings()).get("settings") or {}
        return {"ok": True, "library_additions": dj.get("talk_library_additions") is True}
    _command("parlorwave_radio/music_knowledge", _music_knowledge)

    async def _music_knowledge_set(coordinator, msg):
        await coordinator.client.set_talk_library_additions(msg["library_additions"] is True)
        return await _music_knowledge(coordinator, msg)
    _command("parlorwave_radio/music_knowledge_set", _music_knowledge_set,
             {vol.Required("library_additions"): cv.boolean}, admin=True)

    # The Now Playing thumbs: one rating per song (the backend's
    # track_ratings), read for the speaker on show and set or cleared on
    # it. The speaker is the Music Assistant player behind the entity
    # (`mass_player_id`); without one the backend uses the DJ's speaker.
    def _rating_queue(msg) -> str:
        ent = msg.get("entity_id") or ""
        state = hass.states.get(ent) if ent else None
        return str(((state and state.attributes) or {}).get("mass_player_id") or "")

    async def _rating(coordinator, msg):
        return await coordinator.client.rating(_rating_queue(msg))
    _command("parlorwave_radio/rating", _rating,
             {vol.Optional("entity_id"): str})

    async def _rate(coordinator, msg):
        return await coordinator.client.rate(msg["rating"], queue_id=_rating_queue(msg),
                                             title=msg.get("title") or "")
    _command("parlorwave_radio/rate", _rate,
             {vol.Required("rating"): vol.In(["up", "down", "clear"]),
              vol.Optional("entity_id"): str, vol.Optional("title"): str})

    async def _outputs_set(coordinator, msg):
        """Write the allow-list. The ONE write path is the client method the
        options flow already used, so both surfaces reach the backend the
        same way. Ids are filtered against the inventory the backend just
        offered, exactly as the options flow filters them: a stale browser
        cannot introduce a player Music Assistant never reported.

        Two or more speakers with nobody to follow get a next station
        speaker in the same write (config_flow.default_output_for, F-02-01),
        picked from the inventory and settings already read here: no extra
        call, and never one that plays anything."""
        from .config_flow import default_output_for, output_choices
        outputs = await coordinator.client.outputs()
        if not isinstance(outputs, dict) or not outputs.get("ok"):
            raise RadioServiceError("Music Assistant could not be read")
        dj = (await coordinator.client.dj_settings()).get("settings") or {}
        choices, _enabled = output_choices(outputs, dj)
        offered = {c["value"] for c in choices}
        chosen = [str(pid) for pid in (msg.get("enabled") or []) if str(pid) in offered]
        await coordinator.client.set_enabled_outputs(
            chosen, default_output=default_output_for(chosen, dj, outputs))
        # The DJ status sensor carries the enabled list; a save that is not
        # reflected on screen reads as a save that did not happen. The
        # speaker step is read from the health report, which rides its own
        # TTL, so it is expired first (as services_save does, F4): without
        # that, Settings said "Next, choose a speaker" for about 40 s after
        # one was chosen (public-alpha audit RB-10; Lab O2 on alpha.4).
        coordinator.expire_health()
        await coordinator.async_request_refresh()
        return {"ok": True, "enabled": chosen}
    _command("parlorwave_radio/outputs_set", _outputs_set,
             {vol.Required("enabled"): [str]},
             admin=True)

    # --- the weather entity and the calendars ----------------------------
    # WHICH HOME ASSISTANT ENTITIES THE DJ MAY READ, chosen from the
    # panel's own Settings screen.
    #
    # The store of record is the config entry's OPTIONS (CONF_WEATHER_ENTITY
    # and CONF_CALENDAR_ENTITIES), exactly where the options flow has
    # always written them: nothing moves and nothing is copied, so the
    # options flow and this screen can never disagree. The write is Home
    # Assistant's own `async_update_entry(options=...)`, which is the one
    # supported way to change an entry's options from inside an
    # integration; it is gated as the options flow is (administrators).
    # The inventory is what Home Assistant currently has in the weather
    # and calendar domains -- names and availability only; no state, no
    # forecast, no event ever travels here.
    #
    # A selection is never made for anybody: a newly discovered calendar
    # is offered unticked, nothing selected is a valid state for both,
    # and an entity that was chosen and has since disappeared from Home
    # Assistant stays chosen (and is reported as missing) until a person
    # unticks it -- a stale selection is theirs to end, not this code's.

    def _entry_of(coordinator):
        for entry_id, c in (hass.data.get(DOMAIN) or {}).items():
            if c is coordinator:
                return hass.config_entries.async_get_entry(entry_id)
        return None

    def _context_inventory(coordinator, entry):
        options = entry.options if entry is not None else {}
        status = getattr(coordinator, "context_status", None) or {}
        publisher = getattr(coordinator, "context_publisher", None)
        weather_selected = str(options.get(CONF_WEATHER_ENTITY) or "")
        calendars_selected = [str(e) for e in (options.get(CONF_CALENDAR_ENTITIES) or []) if e]
        failed = {str(e) for e in ((status.get("calendar") or {}).get("failed") or [])}

        def row(state, entity_id, selected):
            name = (state.attributes.get("friendly_name") if state is not None else None) or entity_id
            return {"entity_id": entity_id, "name": str(name),
                    "available": bool(state is not None and state.state not in ("unavailable", "unknown")),
                    "selected": selected, "missing": state is None}

        def rows(domain, selected_ids):
            out = [row(st, st.entity_id, st.entity_id in selected_ids)
                   for st in hass.states.async_all(domain)]
            present = {r["entity_id"] for r in out}
            out.sort(key=lambda r: (r["name"].casefold(), r["entity_id"]))
            # chosen once, gone now: still listed, still chosen, said so
            out.extend(row(None, e, True) for e in selected_ids if e not in present)
            return out

        calendars = rows("calendar", calendars_selected)
        from . import calendar_write
        for r in calendars:
            r["failed"] = r["entity_id"] in failed
            # may it hold announcements ParlorWave writes? (its own word)
            r["can_write"] = calendar_write.allows(hass, r["entity_id"]).get("create", False)
        designated = str(options.get(CONF_ANNOUNCEMENT_CALENDAR) or "")
        return {
            "ok": True,
            "weather": {"selected": weather_selected,
                        "live": getattr(publisher, "weather_entity", None) or "",
                        "entities": rows("weather", [weather_selected] if weather_selected else [])},
            "calendars": {"selected": calendars_selected,
                          "live": list(getattr(publisher, "calendar_entities", None) or []),
                          "entities": calendars},
            # the one calendar announcements are written to (calendar_write)
            "announcement_calendar": calendar_write.designation_state(
                hass, calendars_selected, designated),
            # opt-in; off on a clean install and on an upgrade (Owner 12-21)
            "voice_control": {"enabled": options.get(CONF_VOICE_CONTROL) is True,
                              "active": bool((hass.data.get(f"{DOMAIN}_voice") or {})
                                             .get("enabled"))},
        }

    async def _pending_by_calendar(coordinator) -> tuple[dict[str, int], bool]:
        """(scheduled announcements per calendar, whether unticking a
        calendar cancels them). Best effort: a backend that cannot say is
        an empty answer, not a failed read.

        Only SCHEDULED occurrences count: a committed one is already with
        the player and an invalid one never airs, so neither is something
        unticking could cancel or keep.

        WHAT UNTICKING DOES DEPENDS ON THE BACKEND, and the screen must say
        the true one. The current backend
        keeps a scheduled occurrence whose calendar is no longer observed,
        and airs it. A backend that cancels them on deselection says so
        with `selection_enforced: true` in /announcements/status; anything
        else is read as keeping them. Erring that way is the safe direction: "they
        still air" about announcements that were in fact cancelled costs a
        person an unnecessary delete, the opposite costs an announcement
        nobody expected to hear."""
        try:
            status = await coordinator.client.announcements_status()
        except RadioServiceError:
            return {}, False
        if not isinstance(status, dict):
            return {}, False
        counts: dict[str, int] = {}
        for occ in status.get("upcoming") or []:
            if not isinstance(occ, dict) or occ.get("state") != "scheduled":
                continue
            source = str(occ.get("source") or "")
            if source:
                counts[source] = counts.get(source, 0) + 1
        return counts, status.get("selection_enforced") is True

    async def _context_sources(coordinator, msg):
        out = _context_inventory(coordinator, _entry_of(coordinator))
        out["pending"], out["deselect_cancels"] = await _pending_by_calendar(coordinator)
        return out
    _command("parlorwave_radio/context_sources", _context_sources)

    async def _context_sources_set(coordinator, msg):
        """Write the selection. `weather` (an entity id or "" for none) and
        `calendars` (a list) are each optional: a field left out, or sent
        as null, is left as it is, so the two selectors save independently.
        An entity that is not in Home Assistant is refused unless it is
        already chosen -- a stale browser cannot introduce one, and a
        chosen entity that has gone away may still be kept. The new
        selection is applied to the publisher before answering, so the
        read that follows sees it live."""
        entry = _entry_of(coordinator)
        if entry is None:
            raise RadioServiceError("ParlorWave Radio is not set up")
        options = dict(entry.options)
        current_weather = str(options.get(CONF_WEATHER_ENTITY) or "")
        current_calendars = [str(e) for e in (options.get(CONF_CALENDAR_ENTITIES) or []) if e]
        if msg.get("weather") is not None:
            want = str(msg["weather"]).strip()
            if want and (not want.startswith("weather.")
                         or (want != current_weather and hass.states.get(want) is None)):
                raise RadioServiceError("That weather entity is not in Home Assistant")
            options[CONF_WEATHER_ENTITY] = want
        if msg.get("calendars") is not None:
            want_list: list[str] = []
            for raw in msg["calendars"]:
                e = str(raw).strip()
                if not e or e in want_list:
                    continue
                if not e.startswith("calendar.") or (
                        e not in current_calendars and hass.states.get(e) is None):
                    raise RadioServiceError("That calendar is not in Home Assistant")
                want_list.append(e)
            options[CONF_CALENDAR_ENTITIES] = want_list
        if msg.get("announcement_calendar") is not None:
            # "" automatic, "none", or one calendar that is (or is now being)
            # selected: a calendar nobody reads is never the one written to
            want = str(msg["announcement_calendar"]).strip()
            selected_now = [str(e) for e in (options.get(CONF_CALENDAR_ENTITIES) or []) if e]
            if want not in ("", "none") and (not want.startswith("calendar.")
                                             or want not in selected_now):
                raise RadioServiceError("Choose the announcements calendar from the selected "
                                        "calendars")
            options[CONF_ANNOUNCEMENT_CALENDAR] = want
        if msg.get("voice_control") is not None:
            options[CONF_VOICE_CONTROL] = msg["voice_control"] is True
        changed = bool(hass.config_entries.async_update_entry(entry, options=options))
        if changed:
            await _apply_context_options(hass, entry, coordinator)
        _apply_voice_option(hass)
        out = _context_inventory(coordinator, entry)
        out["changed"] = changed
        out["pending"], out["deselect_cancels"] = await _pending_by_calendar(coordinator)
        return out
    _command("parlorwave_radio/context_sources_set", _context_sources_set,
             {vol.Optional("weather"): vol.Any(None, cv.string),
              vol.Optional("calendars"): vol.Any(None, [cv.string]),
              vol.Optional("announcement_calendar"): vol.Any(None, cv.string),
              vol.Optional("voice_control"): vol.Any(None, cv.boolean)},
             admin=True)

    # --- entity identity ---------------------------------------------------
    # WHICH ENTITY IS WHICH, answered by the registry instead of by reading
    # names off a screen.
    #
    # The panel used to find its entities by matching `friendly_name`
    # against the string "parlorwave radio" plus a hint. Home Assistant
    # composes that name from the DEVICE's name, which a person may change
    # in one click and which several people reasonably do -- and every
    # control on every screen disappeared when they did, because nothing
    # was called "Parlorwave Radio ..." any more.
    #
    # `unique_id` is the identity that cannot drift: entity.py mints it as
    # f"{entry_id}_{key}", it survives renames, reloads and entity-id
    # changes, and it is already the integration's own vocabulary. This
    # command publishes the key -> entity_id map from the entity registry
    # and nothing else. Read-only; no state, no attributes, no names.

    async def _entities(coordinator, msg):
        from homeassistant.helpers import entity_registry as er
        registry = er.async_get(hass)
        out: dict[str, str] = {}
        for entry_id in list((hass.data.get(DOMAIN) or {}).keys()):
            prefix = f"{entry_id}_"
            for entity in list(getattr(registry, "entities", {}).values()):
                unique_id = str(getattr(entity, "unique_id", "") or "")
                if not unique_id.startswith(prefix):
                    continue
                if getattr(entity, "disabled_by", None):
                    continue
                out[unique_id[len(prefix):]] = entity.entity_id
        return {"entities": out}
    _command("parlorwave_radio/entities", _entities)

    # --- Settings ---------------------------------------------------------
    # ONE read-only command, and the whole Settings screen. It returns the
    # readiness view model (readiness.py) rather than the health report:
    # the panel is handed sentences, never the service's own diagnostic
    # vocabulary, and a token, a key, a filesystem path or an internal
    # hostname cannot reach a browser because none of them is ever put in
    # the document. Nothing here writes, and nothing here can reach
    # playback.

    async def _readiness(coordinator, msg):
        from . import readiness
        news = None
        try:
            news = await coordinator.client.news_status()
        except RadioServiceError:
            # The Newsroom is one optional row on this screen. Failing to
            # read it must not fail the screen that would have explained
            # what else is wrong.
            _LOGGER.debug("newsroom status unavailable for Settings")
        ctx = getattr(coordinator, "context_status", None) or {}
        named = [ctx.get("weather", {}).get("entity")] + list(
            (ctx.get("calendar") or {}).get("entities") or [])
        return {"readiness": readiness.build(
            coordinator.data or {},
            # The snapshot outlives the service: while it is not answering
            # the last good answer must not be presented as the current one.
            connected=bool(getattr(coordinator, "last_update_success", True)),
            key_refused=_key_refused(coordinator),
            context=ctx,
            news=news,
            entity_names=readiness.entity_names_for(
                hass.states.get, [e for e in named if e]),
            tts_entities=_tts_entity_count(hass),
            version=hass.data.get(DATA_VERSION),
            output_names=_output_names(hass, coordinator))}
    _command("parlorwave_radio/readiness", _readiness)


def _output_names(hass: HomeAssistant, coordinator) -> dict[str, str]:
    """player_id -> a name, for speakers Music Assistant may no longer list
    (coordinator.output_names; shared with the options flow)."""
    return output_names(hass, coordinator)


def _tts_entity_count(hass: HomeAssistant) -> int:
    """How many text-to-speech voices this Home Assistant actually has.

    The backend can say it is allowed to reach Home Assistant; only Home
    Assistant knows whether anything there can speak. A fresh Home
    Assistant OS install with no Piper and no Cloud has none, and that is
    the difference between "speech is configured" and "there is a voice",
    which is exactly what a first-run screen has to be able to say."""
    try:
        return sum(1 for state in hass.states.async_all()
                   if str(state.entity_id).startswith("tts."))
    except Exception:  # noqa: BLE001 - a count must never fail a status read
        return 0
