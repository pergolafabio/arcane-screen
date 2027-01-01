"""Exercise the intercom HTTP handlers without a physical screen."""
import asyncio
import json
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

from aiohttp import web

from custom_components.arcane_screen import feed


class Request(dict):
    remote = "192.168.1.20"
    content_type = "audio/webm"

    def __init__(self, hass, uid, tab="one"):
        super().__init__(hass_user=SimpleNamespace(id=uid, name=uid.title()))
        self.app = {feed.KEY_HASS: hass}
        self.headers = {"X-Arcane-Tab": tab}
        self.json = AsyncMock()
        self.content = self

    async def iter_chunked(self, size):
        yield b"clip"


class IntercomTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        hass = SimpleNamespace(data={}, loop=asyncio.get_running_loop(), async_create_task=asyncio.create_task)
        self.screen = SimpleNamespace(
            hass=hass, opts={"intercom_users": ["alice", "bob"]}, entry=SimpleNamespace(title="Hall"),
            volumes={"broadcast": 100, "call": 100},
            broadcast_url="https://ha.local", push=Mock(), screen=AsyncMock(), in_call=False, key="key",
        )
        hass.data[feed.DOMAIN] = {"hall": self.screen}
        self.a = Request(hass, "alice")
        self.b = Request(hass, "bob")
        self.view = feed.IntercomView()
        self.session = feed.UserSessionView()
        self.enterContext(patch.object(feed, "is_cloud_connection", return_value=False))

    async def status(self, request):
        return json.loads((await self.view.post(request, "status")).text)

    async def test_access(self):
        self.assertTrue(self.view.requires_auth)
        self.assertTrue(self.session.requires_auth)
        with self.assertRaises(web.HTTPForbidden):
            await self.status(Request(self.screen.hass, "eve"))
        await self.status(self.a)
        self.assertEqual(feed.online_targets(self.screen)[0]["name"], "Alice (HA)")
        self.screen.opts.clear()
        self.assertEqual(feed.online_targets(self.screen), [])
        with self.assertRaises(web.HTTPForbidden):
            await self.status(self.a)

    async def test_user_call(self):
        await self.status(self.b)
        self.a.json.return_value = {"target": "user:bob"}
        result = json.loads((await self.view.post(self.a, "call")).text)
        incoming = (await self.status(self.b))["incoming"]
        self.assertEqual(incoming["target"], "Alice")
        self.assertNotEqual(result["token"], incoming["token"])
        args = incoming["call"], incoming["token"]
        self.b.json.return_value = {"role": "callee", "type": "accept"}
        await self.session.post(self.b, *args)
        self.assertIsNone(self.session._session(Request(self.screen.hass, "bob", "two"), *args, "callee"))
        self.assertIsNone(self.session._session(self.a, *args, "callee"))
        self.assertIsNone((await self.status(self.b))["incoming"])
        self.a.json.return_value = {"role": "caller", "type": "offer", "data": {"sdp": "example"}}
        await self.session.post(self.a, result["call"], result["token"])
        self.b.query = {"role": "callee"}
        state = json.loads((await self.session.get(self.b, *args)).text)
        self.assertEqual(state["messages"][0]["type"], "offer")
        self.assertEqual(state["return_url"], "")
        self.b.json.return_value = {"role": "callee", "type": "hangup"}
        await self.session.post(self.b, *args)

    async def test_broadcast(self):
        await self.status(self.b)
        self.a.headers["X-Arcane-Targets"] = '["hall","user:bob"]'
        self.screen.screen.play_sound.return_value = True
        result = await self.view.post(self.a, "broadcast")
        self.assertEqual(json.loads(result.text)["delivered"], 2)
        self.assertEqual((await self.status(self.b))["clips"][0]["name"], "Alice")
        self.assertFalse((await self.status(self.b))["clips"])
        self.a.headers["X-Arcane-Targets"] = '["unknown"]'
        with self.assertRaises(web.HTTPBadRequest):
            await self.view.post(self.a, "broadcast")

    async def test_screen_to_user(self):
        await self._check_screen_to_user()

    async def _check_screen_to_user(self):
        await self.status(self.a)
        self.b.json.return_value = {"target": "user:alice"}
        result = await feed.CallStartView().post(self.b, "key", "hall")
        self.assertTrue(self.screen.in_call)
        incoming = (await self.status(self.a))["incoming"]
        self.assertEqual(incoming["target"], "Hall")
        self.a.json.return_value = {"role": "callee", "type": "decline"}
        await self.session.post(self.a, incoming["call"], incoming["token"])
        self.assertFalse(self.screen.in_call)
        self.b.query = {"role": "caller"}
        state = await feed.CallSessionView().get(self.b, incoming["call"], json.loads(result.text)["token"])
        self.assertEqual(json.loads(state.text)["state"], "declined")

    async def test_user_to_screen(self):
        await self._check_user_to_screen()

    async def _check_user_to_screen(self):
        from urllib.parse import parse_qs, urlsplit

        self.a.json.return_value = {"target": "hall"}
        result = json.loads((await self.view.post(self.a, "call")).text)
        url = self.screen.screen.show.await_args.args[0]
        params = parse_qs(urlsplit(url).query)
        self.assertEqual(params["caller"], ["Alice"])
        self.assertNotEqual(params["token"][0], result["token"])
        self.b.json.return_value = {"role": "callee", "type": "accept"}
        await feed.CallSessionView().post(self.b, result["call"], params["token"][0])
        self.a.query = {"role": "caller"}
        state = json.loads((await self.session.get(self.a, result["call"], result["token"])).text)
        self.assertEqual(state["state"], "accepted")
        self.assertEqual(state["return_url"], "")
        self.a.json.return_value = {"role": "caller", "type": "hangup"}
        await self.session.post(self.a, result["call"], result["token"])
        self.assertFalse(self.screen.in_call)

    async def test_card_only(self):
        self.screen.opts["intercom_sidebar"] = False
        self.a.headers["X-Arcane-Background"] = "1"
        with self.assertRaises(web.HTTPForbidden):
            await self.status(self.a)
        self.a.headers["X-Arcane-Background"] = "0"
        self.assertEqual((await self.status(self.a))["name"], "Alice")

    async def test_frontend_lifecycle(self):
        from homeassistant.components import frontend, panel_custom
        from custom_components.arcane_screen import _sync_intercom

        hass = self.screen.hass
        hass.config = SimpleNamespace(components={"frontend"})
        with (
            patch.object(frontend, "add_extra_js_url") as add,
            patch.object(frontend, "remove_extra_js_url") as remove,
            patch.object(frontend, "async_panel_exists", side_effect=[False, True]),
            patch.object(panel_custom, "async_register_panel") as register,
            patch.object(frontend, "async_remove_panel") as unregister,
        ):
            hass.data[feed.DOMAIN]["second"] = self.screen
            await _sync_intercom(hass)
            hass.data[feed.DOMAIN].pop("second")
            await _sync_intercom(hass)
            add.assert_called_once()
            register.assert_awaited_once()
            self.assertEqual(register.await_args.kwargs["module_url"], add.call_args.args[1])
            self.screen.opts["intercom_sidebar"] = False
            await _sync_intercom(hass)
            unregister.assert_called_once_with(hass, "arcane-intercom")
            remove.assert_not_called()
            self.screen.opts["intercom_users"] = []
            await _sync_intercom(hass)
            remove.assert_called_once_with(*add.call_args.args)

    async def test_recipient_broadcast_levels(self):
        hass = self.screen.hass
        hass.config = SimpleNamespace(components=set())
        other = SimpleNamespace(**vars(self.screen))
        other.screen = AsyncMock()
        other.volumes = {"broadcast": 0}
        hass.data[feed.DOMAIN]["office"] = other
        self.screen.volumes["broadcast"] = 200
        self.a.headers["X-Arcane-Targets"] = '["hall","office"]'
        with patch.object(feed, "_adjust_clip", return_value=b"boosted") as adjust:
            await self.view.post(self.a, "broadcast")
            adjust.assert_awaited_once_with("ffmpeg", b"clip", 200)
            other.screen.play_sound.assert_not_awaited()
            url = self.screen.screen.play_sound.await_args.args[0]
            clip = await feed.BroadcastAudioView().get(self.a, url.split("/")[-1])
            self.assertEqual(clip.body, b"boosted")
            self.assertEqual(clip.content_type, "audio/mpeg")

    async def test_call_popup_controls_only_its_screen(self):
        self.a.json.return_value = {"target": "hall"}
        result = json.loads((await self.view.post(self.a, "call")).text)
        session = feed._call_sessions(self.screen.hass)[result["call"]]
        self.addCleanup(session["ring_task"].cancel)
        self.screen.async_set_volume = AsyncMock(return_value=True)
        self.b.json.return_value = {"role": "callee", "type": "volume", "data": 170}
        await feed.CallSessionView().post(self.b, result["call"], session["callee_token"])
        self.screen.async_set_volume.assert_awaited_once_with("call", 170)
        self.a.json.return_value = {"role": "caller", "type": "volume", "data": 200}
        with self.assertRaises(web.HTTPBadRequest):
            await self.session.post(self.a, result["call"], result["token"])
        self.assertEqual(self.screen.async_set_volume.await_count, 1)

    async def test_volume_controls(self):
        from custom_components.arcane_screen.manager import ScreenManager
        from custom_components.arcane_screen.number import PlaybackVolume

        manager = object.__new__(ScreenManager)
        manager.entry = SimpleNamespace(entry_id="hall")
        manager.hass = self.screen.hass
        manager.volumes = {"broadcast": 100, "call": 100}
        manager._volume_store = AsyncMock()
        manager.push = Mock()
        slider = PlaybackVolume(manager, "broadcast")
        with patch("custom_components.arcane_screen.manager.async_dispatcher_send") as notify:
            await slider.async_set_native_value(200.0)
            self.assertEqual(slider.native_value, 200)
            for value in [-1, 401, True, "100"]:
                self.assertFalse(await manager.async_set_volume("call", value))
            await manager.async_page_action({"kind": "volume", "channel": "broadcast", "value": 50})
            self.assertEqual(slider.native_value, 50)
            self.assertEqual(notify.call_count, 2)
            manager._volume_store.async_save.assert_awaited_with({"broadcast": 50, "call": 100})
            manager._volume_store.async_load.return_value = {"broadcast": 220, "call": 900}
            await manager.async_load_volumes()
            self.assertEqual(manager.volumes, {"broadcast": 220, "call": 100})

    async def test_ha_to_screen_only(self):
        self.screen.opts[feed.SCREEN_TO_HA] = False
        self.assertEqual((await self.status(self.a))["targets"][0]["id"], "hall")
        self.assertEqual(feed.online_targets(self.screen), [])
        self.b.json.return_value = {"target": "user:alice"}
        self.b.headers["X-Arcane-Targets"] = '["user:alice"]'
        with self.assertRaises(web.HTTPBadRequest):
            await feed.CallStartView().post(self.b, "key", "hall")
        with self.assertRaises(web.HTTPBadRequest):
            await feed.BroadcastView().post(self.b, "key", "hall")
        self.a.headers["X-Arcane-Targets"] = '["hall"]'
        await self.view.post(self.a, "broadcast")
        self.screen.screen.play_sound.assert_awaited_once()
        await self._check_user_to_screen()

    async def test_screen_to_ha_only(self):
        self.screen.opts[feed.HA_TO_SCREEN] = False
        self.assertEqual((await self.status(self.a))["targets"], [])
        self.assertEqual(feed.online_targets(self.screen)[0]["id"], "user:alice")
        self.a.json.return_value = {"target": "hall"}
        self.a.headers["X-Arcane-Targets"] = '["hall"]'
        for action in ("call", "broadcast"):
            with self.assertRaises(web.HTTPBadRequest):
                await self.view.post(self.a, action)
        self.b.headers["X-Arcane-Targets"] = '["user:alice"]'
        await feed.BroadcastView().post(self.b, "key", "hall")
        self.assertEqual((await self.status(self.a))["clips"][0]["name"], "Hall")
        await self._check_screen_to_user()

    async def test_both_directions_disabled(self):
        await self.status(self.a)
        self.screen.opts.update({feed.SCREEN_TO_HA: False, feed.HA_TO_SCREEN: False})
        self.assertFalse(feed.intercom_enabled(self.screen))
        self.assertEqual(feed.online_targets(self.screen), [])
        with self.assertRaises(web.HTTPForbidden):
            await self.status(self.a)
