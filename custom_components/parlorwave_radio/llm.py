"""ParlorWave's tool for Home Assistant's "Assist" LLM API (Universal Voice
Control V1, 2026-12-07).

One tool, `parlorwave_radio__music`: the listener's own words about music,
the radio, the DJ, Pandora stations or a house announcement, answered by
ParlorWave exactly as the sentence trigger answers them (voice.handle). The
model hands over the words; it never chooses songs, speakers or settings
itself, and nothing here is an administrator's.
"""
from __future__ import annotations

from typing import Any

import probatio

from homeassistant.components.llm import LLMTools
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.llm import LLM_API_ASSIST, LLMContext, Tool, ToolInput

try:  # Home Assistant 2026.10 and later describe a tool's behaviour
    from homeassistant.helpers.llm import ToolAnnotations
except ImportError:  # pragma: no cover - older cores
    ToolAnnotations = None

DOMAIN = "parlorwave_radio"

PROMPT = (
    "This home's music system is ParlorWave Radio, and you DO have access to it, to the "
    "user's Pandora stations and to the radio DJ through the tool parlorwave_radio__music. "
    "Never say you lack access to music, Pandora, stations, the DJ or what is playing: call "
    "the tool. Call parlorwave_radio__music for ANY request or question about music, songs, "
    "artists, genres, playing, skipping, pausing, resuming or the music's volume, what is "
    "playing, liking or disliking a song, the DJ, Pandora or radio stations, going back to "
    "the normal radio, or announcing something to the house. Pass the user's own words, "
    "unchanged, as `request`. Do not use media player tools for music. Say the tool's "
    "`reply` to the user as it is. If the reply is a question, ask it, and pass the user's "
    "answer to the tool, unchanged."
)


class MusicTool(Tool):
    """The listener's words to ParlorWave."""

    name = f"{DOMAIN}__music"
    title = "ParlorWave music"
    description = (
        "The home's music system (ParlorWave Radio). Call it for every music request or "
        "question: play an artist, song, genre or mood, or more like this; skip, pause, resume, "
        "louder, quieter; what song is playing; like or dislike the song; stop the DJ for a "
        "while or turn it back on; list or start the user's Pandora stations; go back to the "
        "normal radio; announce something to the house. Pass the user's words unchanged as "
        "`request`; say the returned `reply`."
    )
    parameters = probatio.Schema(
        {
            probatio.Required(
                "request",
                description="The user's request, word for word, e.g. 'Play Lumen Row'",
            ): cv.string,
        }
    )
    if ToolAnnotations is not None:
        annotations = ToolAnnotations(read_only=False, destructive=False, idempotent=False,
                                      open_world=True)
    integration = DOMAIN

    async def async_call(
        self, hass: HomeAssistant, tool_input: ToolInput, llm_context: LLMContext
    ) -> dict[str, Any]:
        from . import _coordinator
        from .voice import handle

        text = str(tool_input.tool_args.get("request") or "").strip()
        if not text:
            return {"success": False, "reply": "What would you like to hear?"}
        coordinator = _coordinator(hass)
        res = await handle(hass, coordinator, text, device_id=llm_context.device_id,
                           context=llm_context.context)
        if res.get("native"):
            return {"success": False,
                    "reply": "No ParlorWave music is playing here. Use the media player tools "
                             "for other players."}
        if not res.get("handled"):
            # a question, not an action: what the music system is doing,
            # for the model to answer from (never "no access")
            from .voice import music_context
            return {"success": True, "reply": None,
                    "music_system": await music_context(hass, coordinator, llm_context.device_id),
                    "note": "Nothing was changed. Answer the user's question from music_system, "
                            "or ask what they would like to hear."}
        return {"success": bool(res.get("ok")), "reply": res.get("reply") or "Done."}


@callback
def async_get_tools(
    hass: HomeAssistant, llm_context: LLMContext, api_id: str
) -> LLMTools | None:
    """The tool for the Assist API, while ParlorWave is set up AND Voice
    Control is turned on in Settings (opt-in; __init__._apply_voice_option)."""
    if api_id != LLM_API_ASSIST or not hass.data.get(DOMAIN):
        return None
    if not (hass.data.get(f"{DOMAIN}_voice") or {}).get("enabled"):
        return None
    return LLMTools(tools=[MusicTool()], prompt=PROMPT)
