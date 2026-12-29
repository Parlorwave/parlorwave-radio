"""A Parlorwave Radio backend for REAL Home Assistant core tests.

Speaks the integration's documented transport seam (api.RadioServiceClient:
`request(method, url, json=, data=, headers=, timeout=)` -> an object with
`.status` and `async .json()`), so no aiohttp is mocked and the client's own
error mapping (connection refused, 401, 5xx) is what the integration sees.

The switches are the install lifecycle: `up` (the add-on is running and
answering), `api_key` (what it accepts), `instance_id` (which installation
answers at this address) and `version` (what /instance reports, or absent,
like every backend before version reporting existed).
"""

from __future__ import annotations

import json as _json
from typing import Any

INSTANCE = "f1e2d3c4b5a6978877665544332211aa"
ADDON_HOST = "local-parlorwave-radio"
ADDON_KEY = "k-from-addon"


class Response:
    def __init__(self, status: int, body: Any):
        self.status = status
        self._body = body
        # the client's binary calls (a voice recording) read the type
        self.headers = {"Content-Type": "application/json"}

    async def json(self):
        return self._body

    async def read(self):
        return _json.dumps(self._body).encode("utf-8")


class FakeBackend:
    def __init__(self, *, instance_id: str = INSTANCE, api_key: str = ADDON_KEY,
                 version: str | None = None, api: int | None = None,
                 api_min: int | None = None) -> None:
        self.instance_id = instance_id
        self.api_key = api_key
        self.version = version
        # The contract level and the oldest integration level it serves;
        # absent (None), like every add-on before levels (Alpha 5 and 6).
        self.api = api
        self.api_min = api_min
        self.up = True
        self.calls: list[tuple[str, str]] = []
        self.dj = {"enabled": False,
                   "outputs": {"enabled": ["media_player.kitchen"],
                               "default_request_output": None,
                               "auto_adopt_playback": True}}
        self.problems: list[dict[str, Any]] = []
        # ANNOUNCE NOW: the bodies posted, and a refusal reason to answer
        self.now_posts: list[dict[str, Any]] = []
        self.now_refuse: str | None = None
        # PUT /settings/dj bodies, in order; a `nuggets` write (Music facts)
        # is also applied to the document the next GET returns
        self.dj_puts: list[dict[str, Any]] = []
        # The Request Line's typed announcements (the announcement
        # scheduler): the bodies posted, and the one status view both routes
        # answer (GET /announcements/request/<id> names its own id)
        self.request_posts: list[dict[str, Any]] = []
        self.request_view: dict[str, Any] = {
            "id": "0123456789abcdef", "request_id": "rl-0123456789abcdef",
            "phase": "queued", "queue_id": "media_player.kitchen",
            "waiting_reason": "news_ahead", "payload": {"never": "passed on"}}
        # Programming Calendar E6: whether the calendar's admin doors exist
        # (GET /programming/admin), and the bodies the three services post
        self.programming_enabled = False
        self.voice_posts: list[dict[str, Any]] = []
        self.voice_answer = {"handled": True, "ok": True, "reason": "block_playing",
                             "reply": "Playing Lumen Row from Pandora."}
        self.mix_posts: list[dict[str, Any]] = []
        self.mix_answer = {"handled": False, "reason": "not_a_mix_request", "reply": ""}
        self.programming_posts: list[tuple[str, dict[str, Any]]] = []

    # the injected "session": RadioServiceClient calls this
    async def request(self, method, url, json=None, data=None, headers=None,
                      timeout=None):
        path = "/" + url.split("//", 1)[-1].split("/", 1)[-1].split("?", 1)[0]
        if path == "//":
            path = "/"
        self.calls.append((method, path))
        if not self.up:
            raise ConnectionRefusedError("the add-on is not answering")
        if path == "/":
            return Response(200, {"status": "online", "auth": "required"})
        if (headers or {}).get("X-Api-Key") != self.api_key:
            return Response(401, {"detail": "invalid or missing API key"})
        if path == "/instance":
            body = {"ok": True, "instance_id": self.instance_id,
                    "service": "ParlorWave Radio", "deployment": "addon"}
            if self.version is not None:
                body["version"] = self.version
            if self.api is not None:
                body["api"] = self.api
            if self.api_min is not None:
                body["api_min"] = self.api_min
            return Response(200, body)
        if path == "/dj/status":
            return Response(200, {"ok": True,
                                  "dj": {"status": "idle", "enabled": False},
                                  "station": {"active": None}})
        if path == "/settings/dj" and method == "GET":
            return Response(200, {"ok": True, "section": "dj", "settings": self.dj})
        if path == "/settings/dj" and method == "PUT":
            body = dict(json or {})
            self.dj_puts.append(body)
            if "nuggets" in body:
                self.dj["nuggets"] = body["nuggets"]
            return Response(200, {"ok": True, "settings": {}})
        if path == "/outputs":
            return Response(200, {"ok": True, "outputs": [
                {"player_id": "media_player.kitchen", "name": "Kitchen",
                 "available": True}], "selected": None})
        if path == "/health/problems":
            return Response(200, {"ok": True, "problems": list(self.problems),
                                  "fatal": [], "instance_id": self.instance_id,
                                  "features": {"observer": {"running": True}}})
        if path == "/announcements/now" and method == "POST":
            self.now_posts.append(dict(json or {}))
            if self.now_refuse:
                return Response(403, {"detail": {"refused": self.now_refuse}})
            return Response(202, {"id": "now_c0ffee", "state": "requested",
                                  "priority": (json or {}).get("priority"),
                                  "text": (json or {}).get("text")})
        if path == "/announcements/request" and method == "POST":
            self.request_posts.append(dict(json or {}))
            return Response(202, dict(self.request_view))
        if path.startswith("/announcements/request/") and method == "GET":
            return Response(200, dict(self.request_view, id=path.rsplit("/", 1)[-1]))
        # Universal Voice Control V1: play-now, the Request Line, normal radio
        if path == "/voice/play" and method == "POST":
            self.voice_posts.append(dict(json or {}))
            return Response(200, dict(self.voice_answer))
        if path == "/mix" and method == "POST":
            self.mix_posts.append(dict(json or {}))
            return Response(200, dict(self.mix_answer))
        if path == "/voice/normal" and method == "POST":
            return Response(200, {"ok": True, "reason": "already_normal",
                                  "reply": "You're already on your normal radio."})
        if path == "/programming/admin" and method == "GET":
            return Response(200, {"ok": True, "enabled": self.programming_enabled})
        if path.startswith("/programming/") and method == "POST":
            self.programming_posts.append((path, dict(json or {})))
            return Response(200, {"ok": True, "reason": None,
                                  "stored": bool((json or {}).get("confirm")),
                                  "read_back": "a read-back", "policy": {"id": "pc_0001"}})
        return Response(200, {"ok": True, "settings": {}})

    def count(self, path: str) -> int:
        return sum(1 for _m, p in self.calls if p == path)
