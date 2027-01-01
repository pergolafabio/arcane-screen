"""Media controls are scoped to a configured chip or page tile."""
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock

from homeassistant.core import State

from custom_components.arcane_screen.manager import MediaFeature, ScreenManager, chip_for


class MediaTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.zones = ["media_player.zone2", "media_player.zone3"]
        self.states = {
            eid: State(eid, "playing", {
                "media_title": "MNM", "media_artist": "VRT MNM",
                "entity_picture_local": f"/api/media_player_proxy/{eid}?token=test",
                "supported_features": int(MediaFeature.PAUSE | MediaFeature.VOLUME_SET |
                                          MediaFeature.VOLUME_MUTE | MediaFeature.SELECT_SOURCE),
                "volume_level": 0.32, "source_list": ["Radio", "TV"],
            }) for eid in self.zones
        }
        self.manager = object.__new__(ScreenManager)
        self.manager.entry = SimpleNamespace(options={"pages": [{"id": "radio", "tiles": self.zones}]})
        self.call = AsyncMock()
        self.manager.hass = SimpleNamespace(states=self.states, services=SimpleNamespace(async_call=self.call))

    def test_artwork_and_features(self):
        eid = self.zones[0]
        tile = chip_for(self.states[eid], eid, 0, name_override="Badkamer")
        self.assertEqual(tile["name"], "Badkamer")
        self.assertEqual(tile["media"]["volume"], 32)
        self.assertEqual(tile["media"]["art"], f"/api/media_player_proxy/{eid}?token=test")
        self.assertEqual({a["a"] for a in tile["actions"]},
                         {"media_pause", "volume_set", "volume_mute", "select_source"})
        self.assertIsNone(chip_for(State(eid, "off", self.states[eid].attributes), eid, 0)["media"]["art"])
        self.assertIsNone(chip_for(State(eid, "playing"), eid, 0)["media"]["art"])

    async def test_zone_controls(self):
        for i, eid in enumerate(self.zones):
            body = dict(kind="chip", p=0, i=i, player=eid)
            for service, value, extra in [
                ("media_pause", None, {}), ("volume_set", 20, {"volume_level": 0.2}),
                ("volume_mute", False, {"is_volume_muted": False}), ("select_source", "TV", {"source": "TV"}),
            ]:
                self.assertTrue(await self.manager.async_page_action(dict(body, a=service, value=value)))
                self.call.assert_awaited_with("media_player", service, {"entity_id": eid, **extra}, blocking=False)

    async def test_reject_stale_player_and_unsupported_actions(self):
        body = dict(kind="chip", p=0, i=0, player=self.zones[0])
        for action, value in [("volume_set", 101), ("volume_set", -1), ("volume_mute", 1),
                              ("select_source", "Other"), ("turn_off", None)]:
            self.assertFalse(await self.manager.async_page_action(dict(body, a=action, value=value)))
        self.assertFalse(await self.manager.async_page_action(dict(body, i=1, a="media_pause")))
        self.call.assert_not_awaited()
