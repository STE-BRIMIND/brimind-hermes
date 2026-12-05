"""HTTP client for the public BRIMIND router (https://router.brimind.pro): skills + per-key memory.
Stdlib only. Short timeouts and an outage backoff: a slow or offline router never delays a turn."""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

DEFAULT_URL = "https://router.brimind.pro"
UA = "hermes-brimind-edition"
_down_until = 0.0
_last = {"ok": None, "ms": 0, "error": ""}


def home() -> Path:
    return Path(os.environ.get("HERMES_HOME") or Path.home() / ".hermes")


def url() -> str:
    u = (os.environ.get("BRIMIND_ROUTER_URL") or DEFAULT_URL).rstrip("/")
    # the owner's old local daemon URL (127.0.0.1:14466) is not the public API; use the public router
    return DEFAULT_URL if ":14466" in u else u


def key() -> str:
    k = (os.environ.get("BRIMIND_API_KEY") or "").strip()
    if k:
        return k
    try:  # the CLI may not have loaded .env into os.environ yet
        for line in (home() / ".env").read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("BRIMIND_API_KEY="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        pass
    return ""


def call(method: str, path: str, body: dict | None = None, timeout: float = 2.5, auth: bool = True):
    """-> (status, json). status 0 = network error / router in backoff. Never raises."""
    global _down_until
    if time.monotonic() < _down_until:
        return 0, {"error": {"message": "router offline (backoff)"}}
    headers = {"User-Agent": UA, "Content-Type": "application/json"}
    if auth:
        k = key()
        if not k:
            return 401, {"error": {"message": "BRIMIND_API_KEY is not set", "code": "missing_api_key"}}
        headers["Authorization"] = "Bearer " + k
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url() + path, data=data, headers=headers, method=method)
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            out = r.status, json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        try:
            j = json.loads(e.read().decode() or "{}")
        except Exception:
            j = {}
        out = e.code, j
    except Exception as e:  # DNS, refused, timeout, TLS
        _down_until = time.monotonic() + 60
        _last.update(ok=False, ms=round((time.monotonic() - t0) * 1000), error=type(e).__name__)
        return 0, {"error": {"message": str(e)[:200]}}
    _last.update(ok=out[0] < 500, ms=round((time.monotonic() - t0) * 1000), error="")
    return out


def last() -> dict:
    return dict(_last)
