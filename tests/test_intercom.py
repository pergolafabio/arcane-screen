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
