"""The open line from Home Assistant to each screen's page (server-sent events), and the page's way back (taps).

The page is loaded ONCE and keeps this line open; Home Assistant pushes new data down it, so the page is never
re-sent (re-sending made PiPup rebuild its window: white flashes and memory growth).

Who can use either address: only a device on the local network, and only with that screen's key. Everyone else gets
a plain 404.
"""
from __future__ import annotations

import asyncio
import hmac
import json
import logging
import secrets
import time
from ipaddress import ip_address
from typing import TYPE_CHECKING, Any
from urllib.parse import quote

from aiohttp import web

from homeassistant.components.http import KEY_HASS, HomeAssistantView
from homeassistant.components.http.const import KEY_HASS_USER
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.network import is_cloud_connection
from homeassistant.util.network import is_local

from .const import (
    HA_TO_SCREEN,
    SCREEN_TO_HA,
    ACT_URL,
    BROADCAST_AUDIO_URL,
    BROADCAST_URL,
    CALL_SESSION_URL,
    CALL_START_URL,
    CAM_URL,
    DOMAIN,
    FEED_URL,
    STATIC_URL,
)

if TYPE_CHECKING:
    from .manager import ScreenManager

_LOGGER = logging.getLogger(__name__)
MAX_LISTENERS = 4
KEEPALIVE = 25
BROADCAST_AUDIO_TTL = 360
BROADCAST_AUDIO_MAX = 8 * 1024 * 1024
_AUDIO_TYPES = {"audio/webm", "audio/ogg", "audio/mp4", "audio/wav", "audio/x-wav"}
CALL_TTL = 7200
CALL_RING_INTERVAL = 3


def _call_sessions(hass: Any) -> dict[str, dict[str, Any]]:
    return hass.data.setdefault(f"{DOMAIN}_calls", {})


def _stop_call_chime(hass: Any, session: dict[str, Any]) -> None:
    task = session.get("ring_task")
    if task and task is not asyncio.current_task() and not task.done():
        task.cancel()
    callee = _managers_for_hass(hass).get(session["callee"])
    if callee:
        hass.async_create_task(callee.screen.stop_chime())


def _finish_call(hass: Any, session: dict[str, Any], state: str) -> None:
    session["state"] = state
    session["updated"] = time.monotonic()
    _stop_call_chime(hass, session)
    managers = _managers_for_hass(hass)
    for screen_id in (session["caller"], session["callee"]):
        if screen_id in managers:
            managers[screen_id].in_call = False


def _managers_for_hass(hass: Any) -> dict[str, ScreenManager]:
    return hass.data.get(DOMAIN, {})


def _expire_calls(hass: Any) -> None:
    now = time.monotonic()
    for call_id, session in list(_call_sessions(hass).items()):
        age = now - session["created"]
        state = session["state"]
        if state == "ringing" and age > 60:
            _finish_call(hass, session, "missed")
        elif state in {"ended", "declined", "missed"} and now - session["updated"] > 30:
            _call_sessions(hass).pop(call_id, None)
        elif state == "accepted" and now - session["updated"] > 90:
            _finish_call(hass, session, "ended")
        elif age > CALL_TTL:
            _finish_call(hass, session, "ended")
            _call_sessions(hass).pop(call_id, None)


class Line:
    """Listeners and the latest data for one screen."""

    def __init__(self) -> None:
        self.latest: bytes | None = None
        self.queues: set[asyncio.Queue] = set()
        # The last banner and when it ends: a screen that (re)connects while it is still up gets it too,
        # so a banner sent while the page was loading (e.g. right after a restart) isn't lost.
        self._banner: dict[str, Any] | None = None
        self._banner_until = 0.0

    @callback
    def send(self, frame: bytes | None) -> None:
        for q in self.queues:
            if q.full():
                q.get_nowait()
            q.put_nowait(frame)

    @callback
    def publish(self, data: dict[str, Any]) -> None:
        frame = b"data: " + json.dumps(data, separators=(",", ":"), default=str).encode() + b"\n\n"
        if data.get("lightweight") and frame == self.latest:
            return
        self.latest = frame
        self.send(self.latest)

    @callback
    def event(self, name: str, data: dict[str, Any] | None = None) -> None:
        if name == "banner" and data:
            self._banner, self._banner_until = dict(data), time.monotonic() + float(data.get("seconds", 15))
        self.send(_frame(name, data))

    def pending_banner(self) -> bytes | None:
        left = self._banner_until - time.monotonic()
        if not self._banner or left < 2:
            return None
        return _frame("banner", {**self._banner, "seconds": int(left)})


def _frame(name: str, data: dict[str, Any] | None) -> bytes:
    return f"event: {name}\ndata: {json.dumps(data or {}, separators=(',', ':'))}\n\n".encode()


def _managers(request: web.Request) -> dict[str, ScreenManager]:
    return request.app[KEY_HASS].data.get(DOMAIN, {})


def _find(request: web.Request, key: str, screen: str) -> ScreenManager | None:
    # Local network only. A request through Home Assistant Cloud (remote UI) can carry a local address, so those are
    # refused too, as core does for local-only webhooks.
    try:
        if not is_local(ip_address(request.remote)) or is_cloud_connection(request.app[KEY_HASS]):
            return None
    except ValueError:
        return None
    mgr = _managers(request).get(screen)
    if mgr is None or not hmac.compare_digest(key.encode(), mgr.key.encode()):
        return None
    return mgr


class FeedView(HomeAssistantView):
    url = FEED_URL
    name = "api:arcane_screen:feed"
    requires_auth = False

    async def get(self, request: web.Request, key: str, screen: str) -> web.StreamResponse:
        mgr = _find(request, key, screen)
        if mgr is None or len(mgr.line.queues) >= MAX_LISTENERS:
            raise web.HTTPNotFound
        resp = web.StreamResponse(
            headers={"Content-Type": "text/event-stream", "Cache-Control": "no-store", "X-Accel-Buffering": "no"}
        )
        await resp.prepare(request)
        q: asyncio.Queue = asyncio.Queue(maxsize=8)
        mgr.line.queues.add(q)
        mgr.listeners_changed()
        try:
            await resp.write(b"retry: 5000\n\n")
            if mgr.line.latest:
                await resp.write(mgr.line.latest)
            if pending := mgr.line.pending_banner():
                await resp.write(pending)
            while True:
                try:
                    frame = await asyncio.wait_for(q.get(), KEEPALIVE)
                except asyncio.TimeoutError:
                    await resp.write(b": keep\n\n")
                    continue
                if frame is None:
                    break
                await resp.write(frame)
        except (ConnectionResetError, ConnectionError):
            pass
        finally:
            mgr.line.queues.discard(q)
            mgr.listeners_changed()
        return resp


class ActView(HomeAssistantView):
    url = ACT_URL
    name = "api:arcane_screen:act"
    requires_auth = False

    async def post(self, request: web.Request, key: str, screen: str) -> web.Response:
        mgr = _find(request, key, screen)
        if mgr is None:
            raise web.HTTPNotFound
        try:
            body = await request.json()
        except ValueError:
            raise web.HTTPBadRequest from None
        if not isinstance(body, dict):
            raise web.HTTPBadRequest
        ok = await mgr.async_page_action(body)
        return web.json_response({"ok": ok}, status=200 if ok else 409)


class CamView(HomeAssistantView):
    """A welcome-screen camera picture (the page asks again for each frame), only while the welcome screen is up."""

    url = CAM_URL
    name = "api:arcane_screen:cam"
    requires_auth = False

    async def get(self, request: web.Request, key: str, screen: str, i: str) -> web.StreamResponse:
        from homeassistant.components import camera  # noqa: PLC0415 - only needed for this view

        mgr = _find(request, key, screen)
        source = request.query.get("source", "welcome")
        try:
            eid = (mgr.configured_camera(int(i)) if source == "main" else mgr.welcome_camera(int(i))) if mgr else None
        except ValueError:
            eid = None
        if eid is None:
            raise web.HTTPNotFound
        hass = request.app[KEY_HASS]
        # Small pictures, a few a second: these screens decode JPEGs slowly. The big tile asks for 640 px, the small ones 320.
        try:
            width = max(160, min(1280, int(request.query.get("w", "640"))))
        except ValueError:
            width = 640

        async def frame() -> bytes | None:
            current = mgr.configured_camera(int(i)) if source == "main" else mgr.welcome_camera(int(i))
            if current != eid:
                return None
            try:
                return (await camera.async_get_image(hass, eid, timeout=10, width=width)).content
            except HomeAssistantError as err:
                _LOGGER.debug("Camera %s for the welcome screen: %s", eid, err)
                return None

        body = await frame()
        if body is None:
            raise web.HTTPNotFound
        return web.Response(body=body, content_type="image/jpeg", headers={"Cache-Control": "private, max-age=30"})


class BroadcastView(HomeAssistantView):
    """Receive a short voice clip and ask selected Arcane Screens to play it through PiPup."""

    url = BROADCAST_URL
    name = "api:arcane_screen:broadcast"
    requires_auth = False

    async def post(self, request: web.Request, key: str, screen: str) -> web.Response:
        source = _find(request, key, screen)
        if source is None or not source.broadcast_url:
            raise web.HTTPNotFound
        targets = {**_managers(request), **_people(source)}
        return await _broadcast(request, screen, source.entry.title, source.broadcast_url, targets)


async def _adjust_clip(binary: str, clip: bytes, volume: int) -> bytes:
    """Limit input to recorded audio containers and output to one minute of mono speech."""
    process = await asyncio.create_subprocess_exec(
        binary, "-nostdin", "-v", "error", "-protocol_whitelist", "pipe",
        "-format_whitelist", "matroska,webm,ogg,wav,mov,mp4,m4a,3gp,3g2,mj2",
        "-threads", "1", "-i", "pipe:0", "-map", "0:a:0", "-t", "60",
        "-af", f"volume={volume / 100},alimiter=limit=0.95:level=false",
        "-ac", "1", "-ar", "24000", "-b:a", "80k", "-f", "mp3", "pipe:1",
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        async with asyncio.timeout(12):
            output, _ = await process.communicate(clip)
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
    if process.returncode or not output:
        raise ValueError("Unable to adjust broadcast audio")
    return output


async def _broadcast(request, screen, name, origin, managers):
    content_type = request.content_type.lower()
    if content_type not in _AUDIO_TYPES:
        raise web.HTTPUnsupportedMediaType
    try:
        targets = json.loads(request.headers.get("X-Arcane-Targets", "[]"))
    except ValueError:
        raise web.HTTPBadRequest from None
    if not isinstance(targets, list) or not targets or len(targets) > 16 or any(
        not isinstance(target, str) or target not in managers or target == screen for target in targets
    ):
        raise web.HTTPBadRequest
    try:
        repeats = int(request.headers.get("X-Arcane-Repeats", "1"))
        clip_seconds = int(request.headers.get("X-Arcane-Duration", "1"))
    except ValueError:
        raise web.HTTPBadRequest from None
    if not 1 <= repeats <= 5 or not 1 <= clip_seconds <= 60:
        raise web.HTTPBadRequest

    chunks: list[bytes] = []
    length = 0
    async for chunk in request.content.iter_chunked(64 * 1024):
        length += len(chunk)
        if length > BROADCAST_AUDIO_MAX:
            raise web.HTTPRequestEntityTooLarge(max_size=BROADCAST_AUDIO_MAX, actual_size=length)
        chunks.append(chunk)
    if not length:
        raise web.HTTPBadRequest

    hass = request.app[KEY_HASS]
    token = secrets.token_urlsafe(32)
    audio_store = hass.data.setdefault(f"{DOMAIN}_broadcast_audio", {})
    now = time.monotonic()
    for old_token, (expires, _, _) in list(audio_store.items()):
        if expires <= now:
            audio_store.pop(old_token, None)
    clip = b"".join(chunks)
    audio_store[token] = (now + BROADCAST_AUDIO_TTL, clip, content_type)
    hass.loop.call_later(BROADCAST_AUDIO_TTL, audio_store.pop, token, None)
    audio_path = BROADCAST_AUDIO_URL.format(token=token)
    selected = []
    queued = 0
    for target in dict.fromkeys(targets):
        if target.startswith("user:"):
            inbox = managers[target]["clips"]
            inbox[:] = [clip for clip in inbox if clip["expires"] > now][-7:]
            inbox.append({"source": screen, "url": BROADCAST_AUDIO_URL.format(token=token), "name": name,
                          "repeats": repeats, "expires": now + BROADCAST_AUDIO_TTL})
            queued += 1
        else:
            selected.append(managers[target])

    # PiPup plays the supplied file directly. Encode once per distinct receiver level.
    paths = {100: audio_path}
    levels = [(target, target.volumes["broadcast"]) for target in selected]
    for level in {value for _, value in levels} - {0, 100}:
        try:
            binary = "ffmpeg"
            if "ffmpeg" in hass.config.components:
                from homeassistant.components.ffmpeg import get_ffmpeg_manager

                binary = get_ffmpeg_manager(hass).binary
            async with hass.data.setdefault(f"{DOMAIN}_audio_lock", asyncio.Lock()):
                adjusted = await _adjust_clip(binary, clip, level)
        except (OSError, TimeoutError, ValueError) as err:
            _LOGGER.warning("Broadcast volume %s%% unavailable, check FFmpeg: %s", level, err)
            # Never substitute louder audio when the recipient requested attenuation.
            if level > 100:
                paths[level] = audio_path
            continue
        key = secrets.token_urlsafe(32)
        audio_store[key] = (time.monotonic() + BROADCAST_AUDIO_TTL, adjusted, "audio/mpeg")
        hass.loop.call_later(BROADCAST_AUDIO_TTL, audio_store.pop, key, None)
        paths[level] = BROADCAST_AUDIO_URL.format(token=key)

    async def send_repeated(target: ScreenManager, level: int) -> bool:
        if level not in paths:
            return False
        audio_url = (target.broadcast_url or origin) + paths[level]
        for attempt in range(repeats):
            if not await target.screen.play_sound(audio_url, name):
                return False
            if attempt + 1 < repeats:
                # Let PiPup finish the current clip before starting it again.
                await asyncio.sleep(clip_seconds + 1)
        return True

    results = await asyncio.gather(
        *(send_repeated(target, level) for target, level in levels),
        return_exceptions=True,
    )
    delivered = queued + sum(result is True for result in results)
    return web.json_response({"delivered": delivered, "total": len(set(targets)), "repeats": repeats})


class BroadcastAudioView(HomeAssistantView):
    """Serve a short-lived audio clip to PiPup on the local network."""

    url = BROADCAST_AUDIO_URL
    name = "api:arcane_screen:broadcast_audio"
    requires_auth = False

    async def get(self, request: web.Request, token: str) -> web.Response:
        try:
            if not is_local(ip_address(request.remote)) or is_cloud_connection(request.app[KEY_HASS]):
                raise web.HTTPNotFound
        except ValueError:
            raise web.HTTPNotFound from None
        audio_store = request.app[KEY_HASS].data.get(f"{DOMAIN}_broadcast_audio", {})
        now = time.monotonic()
        for old_token, (expires, _, _) in list(audio_store.items()):
            if expires <= now:
                audio_store.pop(old_token, None)
        item = audio_store.get(token)
        if item is None or item[0] <= now:
            raise web.HTTPNotFound
        return web.Response(
            body=item[1],
            content_type=item[2],
            headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
        )


class CallStartView(HomeAssistantView):
    """Start a WebRTC call from a screen."""

    url = CALL_START_URL
    name = "api:arcane_screen:call_start"
    requires_auth = False

    async def post(self, request: web.Request, key: str, screen: str) -> web.Response:
        caller = _find(request, key, screen)
        if caller is None or not caller.broadcast_url:
            raise web.HTTPNotFound
        targets = {**_managers(request), **_people(caller)}
        return await _start_call(request, screen, caller.entry.title, targets, caller)


async def _start_call(request, source_id, name, managers, caller=None, tab=None):
    try:
        body = await request.json()
    except ValueError:
        raise web.HTTPBadRequest from None
    target_id = body.get("target") if isinstance(body, dict) else None
    if not isinstance(target_id, str) or target_id not in managers or target_id == source_id:
        raise web.HTTPBadRequest
    target = managers[target_id]
    callee = None if target_id.startswith("user:") else target
    target_name = callee.entry.title if callee else target["name"]
    if callee and not callee.broadcast_url:
        raise web.HTTPBadRequest
    _expire_calls(request.app[KEY_HASS])
    if any(
        session["state"] in ("ringing", "accepted")
        and {source_id, target_id}.intersection((session["caller"], session["callee"]))
        for session in _call_sessions(request.app[KEY_HASS]).values()
    ) or (caller and caller.in_call) or (callee and callee.in_call):
        return web.json_response({"error": "busy"}, status=409)

    call_id = secrets.token_urlsafe(12)
    token = secrets.token_urlsafe(32)
    now = time.monotonic()
    session = {
        "caller": source_id,
        "callee": target_id,
        "caller_name": name,
        "callee_name": target_name,
        "caller_tab": tab,
        "token": token,
        "callee_token": secrets.token_urlsafe(32),
        "created": now,
        "updated": now,
        "state": "ringing",
        "sequence": 0,
        "messages": [],
        "ring_lock": asyncio.Lock(),
        "ring_task": None,
    }
    _call_sessions(request.app[KEY_HASS])[call_id] = session
    if caller:
        caller.in_call = True
    if not callee:
        return web.json_response({"call": call_id, "token": token, "target": target_name})
    callee.in_call = True
    call_url = (
        f"{callee.broadcast_url}{STATIC_URL}/call.html?call={call_id}&token={session['callee_token']}"
        f"&role=callee&caller={quote(name)}"
    )
    width = int(callee.opts.get("width", 1024))
    height = int(callee.opts.get("height", 600))
    if not await callee.screen.wake():
        _finish_call(request.app[KEY_HASS], session, "ended")
        _call_sessions(request.app[KEY_HASS]).pop(call_id, None)
        return web.json_response({"error": "unreachable"}, status=502)
    # PiPup intentionally doesn't replay a popup sound when updating the same popup id in place.
    # Remove the dashboard popup first so the incoming call is a fresh popup and its chime plays.
    if not await callee.screen.dismiss() or not await callee.screen.show(call_url, width, height, sound="default"):
        _finish_call(request.app[KEY_HASS], session, "ended")
        _call_sessions(request.app[KEY_HASS]).pop(call_id, None)
        return web.json_response({"error": "unreachable"}, status=502)
    session["ring_task"] = asyncio.create_task(_repeat_call_chime(callee, session))
    return web.json_response({"call": call_id, "token": token, "target": callee.entry.title})


async def _repeat_call_chime(callee: ScreenManager, session: dict[str, Any]) -> None:
    """Repeat PiPup's native chime without rebuilding the incoming-call popup."""
    try:
        while session["state"] == "ringing":
            await asyncio.sleep(CALL_RING_INTERVAL)
            async with session["ring_lock"]:
                if session["state"] != "ringing":
                    return
                if not await callee.screen.play_chime():
                    _LOGGER.warning(
                        "%s: PiPup did not accept sound-only playback; repeat ringing needs an app build with POST /sound",
                        callee.entry.title,
                    )
                    return
    except asyncio.CancelledError:
        return


def _valid_token(session, role, token):
    if not session or role not in ("caller", "callee"):
        return False
    expected = session["callee_token" if role == "callee" else "token"]
    return hmac.compare_digest(token.encode(), expected.encode())


class CallSessionView(HomeAssistantView):
    """Short-polling WebRTC signaling endpoint for one local screen call."""

    url = CALL_SESSION_URL
    name = "api:arcane_screen:call_session"
    requires_auth = False

    def _session(self, request: web.Request, call_id: str, token: str, role: str) -> dict[str, Any] | None:
        hass = request.app[KEY_HASS]
        try:
            if not is_local(ip_address(request.remote)) or is_cloud_connection(hass):
                return None
        except ValueError:
            return None
        _expire_calls(hass)
        session = _call_sessions(hass).get(call_id)
        if not _valid_token(session, role, token):
            return None
        screen_id = session[role]
        manager = _managers_for_hass(hass).get(screen_id)
        if manager is None or manager.broadcast_url == "":
            return None
        return session

    async def get(self, request: web.Request, call_id: str, token: str) -> web.Response:
        role = request.query.get("role", "")
        session = self._session(request, call_id, token, role)
        if session is None:
            raise web.HTTPNotFound
        if session["state"] == "accepted":
            session["updated"] = time.monotonic()
        try:
            after = max(0, int(request.query.get("after", "0")))
        except ValueError:
            raise web.HTTPBadRequest from None
        messages = [m for m in session["messages"] if m["to"] == role and m["seq"] > after]
        callee = _managers_for_hass(request.app[KEY_HASS]).get(session["callee"])
        return web.json_response({
            "state": session["state"], "messages": messages,
            "call_volume": manager.volumes["call"] if (manager := _managers(request).get(session[role])) else None,
            "sequence": session["sequence"], "caller": session["caller_name"],
            "return_url": callee.page_url() if callee and role == "callee" else "",
        }, headers={"Cache-Control": "no-store"})

    async def post(self, request: web.Request, call_id: str, token: str) -> web.Response:
        try:
            body = await request.json()
        except ValueError:
            raise web.HTTPBadRequest from None
        if not isinstance(body, dict):
            raise web.HTTPBadRequest
        role, kind = body.get("role"), body.get("type")
        if not isinstance(role, str) or not isinstance(kind, str):
            raise web.HTTPBadRequest
        session = self._session(request, call_id, token, role)
        if session and kind == "volume" and session["state"] in ("ringing", "accepted"):
            manager = _managers(request).get(session[role])
            if not manager or not await manager.async_set_volume("call", body.get("data")):
                raise web.HTTPBadRequest
            return web.json_response({"call_volume": manager.volumes["call"]})
        if session is None or kind not in {"accept", "decline", "offer", "answer", "hangup"}:
            raise web.HTTPNotFound
        if kind in {"offer", "answer"}:
            data = body.get("data")
            if not isinstance(data, dict) or len(json.dumps(data)) > 64_000:
                raise web.HTTPBadRequest
        else:
            data = None

        hass = request.app[KEY_HASS]
        if kind == "accept" and role == "callee":
            async with session["ring_lock"]:
                if session["state"] != "ringing":
                    return web.json_response({"error": "invalid_state"}, status=409)
                session["state"] = "accepted"
                session["callee_tab"] = request.headers.get("X-Arcane-Tab")
                ring_task = session.get("ring_task")
                if ring_task and not ring_task.done():
                    ring_task.cancel()
            callee = _managers_for_hass(hass).get(session["callee"])
            if callee:
                await callee.screen.stop_chime()
        elif kind == "decline" and role == "callee":
            if session["state"] != "ringing":
                return web.json_response({"error": "invalid_state"}, status=409)
            _finish_call(hass, session, "declined")
        elif kind == "hangup" and session["state"] in ("accepted", "ringing"):
            _finish_call(hass, session, "ended")
        elif kind == "offer" and role == "caller" and session["state"] in ("ringing", "accepted"):
            session["sequence"] += 1
            session["messages"].append({
                "seq": session["sequence"], "to": "callee", "type": kind, "data": data,
            })
            if len(session["messages"]) > 32:
                session["messages"] = session["messages"][-32:]
        elif kind == "answer" and role == "callee" and session["state"] == "accepted":
            session["sequence"] += 1
            session["messages"].append({
                "seq": session["sequence"], "to": "caller", "type": kind, "data": data,
            })
            if len(session["messages"]) > 32:
                session["messages"] = session["messages"][-32:]
        else:
            return web.json_response({"error": "invalid_state"}, status=409)
        session["updated"] = time.monotonic()
        return web.json_response({"state": session["state"]}, headers={"Cache-Control": "no-store"})


def intercom_enabled(manager):
    return bool(manager.broadcast_url and manager.opts.get("intercom_users") and (
        manager.opts.get(HA_TO_SCREEN, True) or manager.opts.get(SCREEN_TO_HA, True)
    ))


def _people(manager, *, from_screen=True):
    """Only show active cards explicitly allowed on this screen."""
    if from_screen and not manager.opts.get(SCREEN_TO_HA, True):
        return {}
    online = manager.hass.data.get(f"{DOMAIN}_online", {})
    return {
        "user:" + uid: online[uid]
        for uid in manager.opts.get("intercom_users", [])
        if uid in online and online[uid]["until"] > time.monotonic()
    }


def online_targets(manager):
    return [{"id": uid, "name": person["name"] + " (HA)"} for uid, person in _people(manager).items()]


def _access(request):
    hass = request.app[KEY_HASS]
    user = request[KEY_HASS_USER]
    screens = {
        key: mgr for key, mgr in _managers(request).items()
        if intercom_enabled(mgr) and user.id in mgr.opts["intercom_users"]
    }
    if not screens or is_cloud_connection(hass) or not is_local(ip_address(request.remote)):
        raise web.HTTPForbidden
    return user, screens


def _heartbeat(hass, user):
    online = hass.data.setdefault(f"{DOMAIN}_online", {})
    name = user.name or "HA user"
    person = online.setdefault(user.id, {"clips": [], "name": None})
    changed = person["name"] != name
    person.update(name=name, until=time.monotonic() + 15)

    def notify():
        for mgr in _managers_for_hass(hass).values():
            if user.id in mgr.opts.get("intercom_users", []):
                mgr.push()

    def expire():
        remaining = person["until"] - time.monotonic()
        if remaining > 0:
            hass.loop.call_later(remaining, expire)
            return
        online.pop(user.id, None)
        for session in _call_sessions(hass).values():
            if session["state"] in ("ringing", "accepted") and "user:" + user.id in (
                session["caller"], session["callee"]
            ):
                _finish_call(hass, session, "ended")
        notify()

    if changed:
        notify()
    if not person.get("scheduled"):
        person["scheduled"] = True
        hass.loop.call_later(15, expire)
    return person


class IntercomView(HomeAssistantView):
    """Authenticated dashboard access. Never expose a PiPup feed key."""

    url = "/api/arcane_screen/intercom/{action}"
    name = "api:arcane_screen:intercom"
    requires_auth = True

    async def post(self, request, action):
        hass = request.app[KEY_HASS]
        user, screens = _access(request)
        if request.headers.get("X-Arcane-Background") == "1" and not any(
            mgr.opts.get("intercom_sidebar", True) for mgr in screens.values()
        ):
            raise web.HTTPForbidden
        source = "user:" + user.id
        # User-to-user calls stay available through a shared enabled screen.
        people = {
            uid: person for mgr in screens.values()
            for uid, person in _people(mgr, from_screen=False).items() if uid != source
        }
        outgoing = {key: mgr for key, mgr in screens.items() if mgr.opts.get(HA_TO_SCREEN, True)}
        incoming_ids = {key for key, mgr in screens.items() if mgr.opts.get(SCREEN_TO_HA, True)}
        incoming_ids.update(people)
        targets = {**outgoing, **people}
        tab = request.headers.get("X-Arcane-Tab")
        if not tab or len(tab) > 64:
            raise web.HTTPBadRequest
        person = _heartbeat(hass, user)
        name = person["name"]
        if action == "call":
            return await _start_call(request, source, name, targets, tab=tab)
        if action == "broadcast":
            origin = next(iter(screens.values())).broadcast_url
            return await _broadcast(request, source, name, origin, targets)
        if action != "status":
            raise web.HTTPNotFound
        _expire_calls(hass)
        incoming = next((
            {"call": key, "token": session["callee_token"], "target": session["caller_name"]}
            for key, session in _call_sessions(hass).items()
            if session["callee"] == source and session["state"] == "ringing"
            and session["caller"] in incoming_ids
        ), None)
        clips = [
            clip for clip in person["clips"] if clip["expires"] > time.monotonic()
            and (clip["source"] in incoming_ids or clip["source"].startswith("user:"))
        ]
        person["clips"].clear()
        return web.json_response({
            "name": name, "incoming": incoming, "clips": clips,
            "targets": [{"id": key, "name": mgr.entry.title} for key, mgr in outgoing.items()]
            + [{"id": key, "name": peer["name"] + " (HA)"} for key, peer in people.items()],
        }, headers={"Cache-Control": "no-store"})


class UserSessionView(CallSessionView):
    """Bind each dashboard participant to its authenticated account and answering tab."""

    url = "/api/arcane_screen/intercom-session/{call_id}/{token}"
    name = "api:arcane_screen:intercom_session"
    requires_auth = True

    def _session(self, request, call_id, token, role):
        user, screens = _access(request)
        hass = request.app[KEY_HASS]
        _expire_calls(hass)
        session = _call_sessions(hass).get(call_id)
        tab = request.headers.get("X-Arcane-Tab")
        if not tab or not _valid_token(session, role, token):
            return None
        if session[role] != "user:" + user.id:
            return None
        other = session["callee" if role == "caller" else "caller"]
        if other in screens:
            direction = HA_TO_SCREEN if role == "caller" else SCREEN_TO_HA
            if not screens[other].opts.get(direction, True):
                return None
        elif not any(
            other.startswith("user:") and other[5:] in mgr.opts.get("intercom_users", [])
            for mgr in screens.values()
        ):
            return None
        if session.get(role + "_tab", tab) != tab:
            return None
        return session
