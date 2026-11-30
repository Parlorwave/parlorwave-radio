"""entity.ma_entity_for against Home Assistant's REAL entity registry
(A5-03 closeout). Entries are created the way Home Assistant's own Music
Assistant integration creates them: platform "music_assistant", and the MA
player id itself as the media_player's unique_id. A player id that is a
prefix of another's must find its own entity, never the other's."""

from homeassistant.helpers import entity_registry as er

from custom_components.parlorwave_radio.entity import ma_entity_for


def _ma_player(registry, player_id, object_id):
    return registry.async_get_or_create(
        "media_player", "music_assistant", player_id,
        suggested_object_id=object_id).entity_id


async def test_a_prefix_player_id_finds_its_own_entity(hass):
    registry = er.async_get(hass)
    display = _ma_player(registry, "media_player.atrium_console", "atrium_console_2")
    atrium = _ma_player(registry, "media_player.atrium", "atrium_2")
    registry.async_get_or_create("button", "music_assistant",
                                 "media_player.atrium_favorite_now_playing")
    assert ma_entity_for(hass, "media_player.atrium") == atrium
    assert ma_entity_for(hass, "media_player.atrium_console") == display


async def test_a_player_without_an_entity_borrows_none(hass):
    registry = er.async_get(hass)
    _ma_player(registry, "ma_web12", "chrome_tab")
    assert ma_entity_for(hass, "ma_web1") is None
