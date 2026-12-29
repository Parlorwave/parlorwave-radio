"""Universal Voice Control V1 on a REAL core: Assist's own conversation
agent runs the integration's ONE sentence trigger (hassil templates parsed
and matched by the core, not by us), the answer is ParlorWave's, words that
are not ParlorWave's never reach it, and unloading takes the trigger away.

Voice Control is OPT-IN (Owner 2026-12-21): a clean install claims no
Assist phrase, offers no Assist tool and registers no assist_request
service; turning it on in the options gives all three, and turning it off
again takes all three away at once, a pending question's answer trigger
included. Every name is invented."""

from homeassistant.components import conversation
from homeassistant.config_entries import SOURCE_HASSIO
from homeassistant.core import Context
from homeassistant.setup import async_setup_component

from test_smoke import DOMAIN, announcement


async def _install(hass, voice=True):
    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "conversation", {})
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_HASSIO}, data=announcement())
    await hass.config_entries.flow.async_configure(result["flow_id"], {})
    await hass.async_block_till_done()
    if voice:
        await _set_voice(hass, True)


async def _set_voice(hass, on):
    """Through the options form, as a person does it."""
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    done = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"voice_control": on})
    assert done["type"] == "create_entry", done
    await hass.async_block_till_done()
    assert entry.options.get("voice_control") is on


async def _tools(hass):
    from homeassistant.helpers import llm as hllm
    ctx = hllm.LLMContext(platform="test", context=Context(), language="en",
                          assistant="conversation", device_id=None)
    api = await hllm.async_get_api(hass, hllm.LLM_API_ASSIST, ctx)
    return {t.name for t in api.tools}


async def _say(hass, text):
    res = await conversation.async_converse(hass, text, None, Context(), language="en")
    return res.response.speech.get("plain", {}).get("speech", "")


async def test_play_reaches_parlorwave_through_the_trigger(hass, backend):
    await _install(hass)
    assert await _say(hass, "Play Lumen Row") == "Playing Lumen Row from Pandora."
    assert backend.voice_posts[0]["text"] == "Play Lumen Row"
    assert backend.voice_posts[0]["strict"] is True


async def test_every_family_sentence_is_matched(hass, backend):
    await _install(hass)
    for text in ("Play Black by Pine Harbor", "Play some Christmas music",
                 "Play some relaxing music", "Play more like this",
                 "I love this song", "I don't like this song",
                 "Play my Iron Hollow station on Pandora",
                 "Announce after 8 PM that Rufus needs to go outside"):
        before = len(backend.voice_posts)
        await _say(hass, text)
        assert len(backend.voice_posts) == before + 1, text


async def test_the_fixed_phrases_never_reach_the_play_door(hass, backend):
    await _install(hass)
    assert await _say(hass, "Go back to my normal radio station") == \
        "You're already on your normal radio."
    await _say(hass, "Stop the DJ for a while")
    assert {"speech_enabled": False} in backend.dj_puts
    await _say(hass, "Turn the DJ back on")
    assert backend.dj_puts[-1] == {"speech_enabled": True}
    # no ParlorWave speaker entity on this core: Home Assistant's own intent answers
    assert await _say(hass, "Skip") == "Nothing is playing here right now."
    assert backend.voice_posts == []
    for text in ("Which stations have I got saved on Pandora", "Any Pandora stations saved?"):
        await _say(hass, text)
    assert backend.count("/voice/stations") == 2


async def test_another_player_named_is_not_parlorwaves(hass, backend):
    await _install(hass)
    reply = await _say(hass, "Play cartoons on the TV")
    assert backend.voice_posts == [] and backend.mix_posts == []
    assert reply == "Sorry, I couldn't do that."


async def test_unloading_takes_the_trigger_away(hass, backend):
    await _install(hass)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    await _say(hass, "Play Lumen Row")
    assert backend.voice_posts == []


async def test_the_llm_tool_is_in_the_assist_api_and_answers(hass, backend):
    await _install(hass)
    from homeassistant.helpers import llm as hllm
    ctx = hllm.LLMContext(platform="test", context=Context(), language="en",
                          assistant="conversation", device_id=None)
    api = await hllm.async_get_api(hass, hllm.LLM_API_ASSIST, ctx)
    tool = next(t for t in api.tools if t.name == "parlorwave_radio__music")
    assert "ParlorWave" in api.api_prompt
    out = await api.async_call_tool(hllm.ToolInput(tool_name=tool.name,
                                                   tool_args={"request": "Play Lumen Row"}))
    data = getattr(out, "data", out)
    assert data == {"success": True, "reply": "Playing Lumen Row from Pandora."}


async def test_a_clean_install_claims_nothing(hass, backend):
    await _install(hass, voice=False)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert entry.options.get("voice_control") is not True
    await _say(hass, "Play Lumen Row")
    await _say(hass, "Stop the DJ for a while")
    assert backend.voice_posts == [] and backend.dj_puts == []
    assert not hass.services.has_service(DOMAIN, "assist_request")
    assert "parlorwave_radio__music" not in await _tools(hass)


async def test_turning_it_off_releases_every_command(hass, backend):
    await _install(hass)
    assert hass.services.has_service(DOMAIN, "assist_request")
    assert "parlorwave_radio__music" in await _tools(hass)
    assert await _say(hass, "Play Lumen Row") == "Playing Lumen Row from Pandora."
    # a question left pending registers its own answer trigger
    from custom_components.parlorwave_radio import voice
    state = voice.state_of(hass)
    state.expect("-", "conv-1", ["Copper Tide"])
    assert state._answer_unsub is not None

    await _set_voice(hass, False)
    posts = len(backend.voice_posts)
    await _say(hass, "Play Lumen Row")
    await _say(hass, "Copper Tide")
    assert len(backend.voice_posts) == posts
    assert not hass.services.has_service(DOMAIN, "assist_request")
    assert "parlorwave_radio__music" not in await _tools(hass)
    assert state.pending == {} and state._answer_unsub is None

    await _set_voice(hass, True)          # and back, without a restart
    assert await _say(hass, "Play Lumen Row") == "Playing Lumen Row from Pandora."
    assert hass.services.has_service(DOMAIN, "assist_request")


async def test_turning_it_off_leaves_the_dj_quiet_time_running(hass, backend):
    await _install(hass)
    await _say(hass, "Stop the DJ for a while")
    assert {"speech_enabled": False} in backend.dj_puts
    from custom_components.parlorwave_radio import voice
    state = voice.state_of(hass)
    await _set_voice(hass, False)
    assert state.quiet_until is not None     # the DJ still comes back on time
