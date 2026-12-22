"""Small client for the Home Assistant REST and WebSocket API (like the UI)."""

import asyncio
import contextlib
import json
import sys
import time
from pathlib import Path

import aiohttp

URL = "http://127.0.0.1:8123"
import os

TOKEN_FILE = Path(os.environ.get("WORK", "/tmp")) / "e2e-token.txt"
RESULTS: list[tuple[bool, str]] = []


def check(ok: bool, text: str) -> bool:
    RESULTS.append((ok, text))
    print(("PASS " if ok else "FAIL ") + text, flush=True)
    return ok


def summary() -> None:
    failed = [t for ok, t in RESULTS if not ok]
    print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} passed")
    for t in failed:
        print("  FAILED:", t)


async def _body(response):
    """JSON of the answer; text for errors (e.g. "400: Bad Request" on HA 2025.11)."""
    text = await response.text()
    try:
        return json.loads(text) if text else None
    except ValueError:
        return {"message": text}


class HA:
    def __init__(self, session: aiohttp.ClientSession, token: str) -> None:
        self.s = session
        self.h = {"Authorization": f"Bearer {token}"}
        self.ws = None
        self.msg_id = 0

    @classmethod
    async def onboard(cls, session: aiohttp.ClientSession) -> str:
        cid = URL + "/"
        r = await session.post(URL + "/api/onboarding/users", json={
            "client_id": cid, "name": "E2E", "username": "e2e", "password": "e2e-pass",
            "language": "en"})
        code = (await r.json())["auth_code"]
        r = await session.post(URL + "/auth/token", data={
            "grant_type": "authorization_code", "code": code, "client_id": cid})
        tokens = await r.json()
        # long-lived token via websocket
        ha = cls(session, tokens["access_token"])
        token = await ha.call({"type": "auth/long_lived_access_token", "client_name": "e2e",
                               "lifespan": 30})
        TOKEN_FILE.write_text(token)
        return token

    async def get(self, path):
        r = await self.s.get(URL + path, headers=self.h)
        return r.status, await _body(r)

    async def post(self, path, data=None):
        r = await self.s.post(URL + path, headers=self.h, json=data or {})
        return r.status, await _body(r)

    async def call(self, msg: dict):
        # One connection per call: an idle connection is closed by Home
        # Assistant (heartbeat) while the test waits.
        if self.ws is not None:
            await self.ws.close()
            self.ws = None
        if self.ws is None:
            self.ws = await self.s.ws_connect(URL + "/api/websocket")
            await self.ws.receive_json()
            await self.ws.send_json({"type": "auth", "access_token": self.h["Authorization"][7:]})
            assert (await self.ws.receive_json())["type"] == "auth_ok"
        self.msg_id += 1
        await self.ws.send_json({"id": self.msg_id, **msg})
        while True:
            m = await self.ws.receive_json()
            if m.get("id") == self.msg_id:
                if not m.get("success"):
                    raise RuntimeError(m)
                return m["result"]

    async def state(self, entity_id):
        status, data = await self.get(f"/api/states/{entity_id}")
        return data if status == 200 else None

    async def value(self, entity_id):
        st = await self.state(entity_id)
        return st["state"] if st else None

    async def service(self, domain, service, data):
        status, result = await self.post(f"/api/services/{domain}/{service}", data)
        return status, result

    async def issues(self):
        return {i["issue_id"]: i for i in (await self.call({"type": "repairs/list_issues"}))["issues"]
                if i["domain"] == "goecharger"}

    async def entries(self):
        _, data = await self.get("/api/config/config_entries/entry?domain=goecharger")
        return {e["title"]: e for e in data}

    async def registry(self, entity_id):
        try:
            return await self.call({"type": "config/entity_registry/get", "entity_id": entity_id})
        except RuntimeError:
            return None

    async def refresh(self):
        """Read the status of all chargers now (e2e_helper), not at the next poll."""
        await self.service("e2e_helper", "refresh", {})

    async def wait(self, cond, timeout=60, step=1.0, what="", refresh=True):
        """Wait until cond() is true.

        refresh: read the status of the chargers before each try. False
        waits for the poll of the integration (tests polling itself).
        """
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            # Not ready yet (e.g. Home Assistant starting): try again
            with contextlib.suppress(Exception):
                if refresh:
                    await self.refresh()
                if await cond():
                    return True
            await asyncio.sleep(step)
        print(f"  (timeout waiting for {what})")
        return False


async def sim(session, port, **params):
    q = "&".join(f"{k}={v}" for k, v in params.items())
    r = await session.get(f"http://127.0.0.1:{port}/sim/{'set?' + q if q else 'state'}")
    return await r.json()


def token() -> str:
    return TOKEN_FILE.read_text().strip()


def run(main):
    async def _run():
        async with aiohttp.ClientSession() as s:
            await main(s)
        summary()
        sys.exit(1 if any(not ok for ok, _ in RESULTS) else 0)
    asyncio.run(_run())


def dump(x):
    print(json.dumps(x, indent=1)[:1500])
