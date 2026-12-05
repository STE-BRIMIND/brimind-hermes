"""BRIMIND edition for Hermes: public skills router, per-subscriber memory router, footer, picker patch, updates.

Everything talks to https://router.brimind.pro with the subscriber's bk- key (BRIMIND_API_KEY).
Env: BRIMIND_ROUTER_URL, BRIMIND_ROUTER=off, BRIMIND_MEMORY=off, BRIMIND_FOOTER=off,
     BRIMIND_UPDATE_CHECK=0, BRIMIND_AUTO_UPDATE=1, BRIMIND_PATCH=off.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading

from . import bootstrap, client, patcher, updater

logger = logging.getLogger(__name__)
_turn: dict[str, dict] = {}       # session_id -> per-turn counters
_skills_seen: dict[str, set] = {}  # session_id -> skills already hinted (no re-hinting every turn)
_lock = threading.Lock()
MEMORY_WRITE = re.compile(r"^\s*(?:remember|souviens[- ]toi|retiens|n'oublie pas)\b[:,]?\s*(?:que|that)?\s*(.+)$", re.I | re.S)
FOOTER_RE = re.compile(r"\n*⟦[^⟧]*⟧(?:\n⟦[^⟧]*⟧)*\s*$")


def _on(name: str) -> bool:
    return os.environ.get(name, "on").strip().lower() not in ("off", "0", "false", "no")


def _t(sid: str) -> dict:
    with _lock:
        return _turn.setdefault(sid or "", {"calls": 0, "inp": 0, "cached": 0, "out": 0, "last": 0,
                                            "hinted": 0, "loaded": 0, "mem": None, "provider": "", "model": ""})


def _text(msg) -> str:
    if isinstance(msg, str):
        return msg
    if isinstance(msg, list):
        return " ".join(b.get("text", "") for b in msg if isinstance(b, dict))
    return ""


# ---------- pre_llm_call: skills hint + memory recall (one HTTP call each, 2.5 s max, skipped offline) ----------
def _on_pre_llm_call(session_id="", user_message="", model="", platform="", parent_session_id="", **kw):
    text = _text(user_message).strip()
    t = _t(session_id)
    t.update(hinted=0, loaded=0, mem=None, model=model or "")
    if not text or not client.key():
        return None
    parts = []
    if _on("BRIMIND_ROUTER"):
        seen = _skills_seen.setdefault(session_id or "", set())
        st, j = client.call("POST", "/v1/skills/hint", {"text": text[:2000], "max": 3, "exclude": sorted(seen)})
        if st == 200 and j.get("picked"):
            t["hinted"] = len(j["picked"])
            seen.update(j["picked"])
            parts.append(j.get("block", ""))
    # memory: main chat only — a delegated child gets its context from the parent's task text
    if _on("BRIMIND_MEMORY") and platform != "subagent" and not parent_session_id:
        m = MEMORY_WRITE.match(text)
        if m and len(m.group(1).strip()) > 3:
            st, j = client.call("POST", "/v1/memory", {"text": m.group(1).strip()[:2000], "source": "hermes"})
            t["mem"] = ("saved" if st in (200, 201) else f"write failed {st}")
        st, j = client.call("POST", "/v1/memory/recall", {"text": text[:2000], "max": 5})
        if st == 200:
            items = j.get("items") or []
            t["mem"] = t["mem"] or f"{len(items)} recalled"
            if items:
                parts.append("MEMORY (this user's own BRIMIND memory; use only if relevant):\n" +
                             "\n".join(f"- {i['text']}" for i in items))
        elif t["mem"] is None:
            t["mem"] = "offline" if st == 0 else f"error {st}"
    return {"context": "\n\n".join(p for p in parts if p)} if parts else None


# ---------- post_api_request: tokens / cached per turn ----------
def _get(u, *names):
    for n in names:
        v = u.get(n) if isinstance(u, dict) else getattr(u, n, None)
        if isinstance(v, (int, float)) and v:
            return int(v)
    return 0


def _on_post_api_request(session_id="", usage=None, provider="", model="", **kw):
    if usage is None:
        return
    t = _t(session_id)
    inp = _get(usage, "prompt_tokens", "input_tokens")
    cached = _get(usage, "cache_read_tokens", "cache_read_input_tokens", "cached_tokens")
    if not cached:
        for k in ("prompt_tokens_details", "input_tokens_details"):
            d = usage.get(k) if isinstance(usage, dict) else getattr(usage, k, None)
            cached = _get(d or {}, "cached_tokens") if d else 0
            if cached:
                break
    t["calls"] += 1; t["inp"] += inp; t["cached"] += cached; t["last"] = inp
    t["out"] += _get(usage, "completion_tokens", "output_tokens")
    t["provider"] = provider or t["provider"]; t["model"] = model or t["model"]


def _f(n) -> str:
    return f"{n / 1000:.1f}k" if n >= 1000 else str(int(n))


def footer(session_id: str) -> str:
    with _lock:
        t = _turn.pop(session_id or "", None)
    if not t or not t["calls"]:
        return ""
    pct = round(100 * t["cached"] / t["inp"]) if t["inp"] else 0
    lines = [f"⟦tokens · input {_f(t['inp'])} ({_f(t['cached'])} cached, {pct}%) · output {_f(t['out'])} · calls {t['calls']}⟧",
             f"⟦skills router · {t['hinted']} hinted · {t['loaded']} loaded⟧" if _on("BRIMIND_ROUTER") else "⟦skills router · OFF⟧",
             f"⟦{t['provider'] or '?'} · {t['model'] or '?'}⟧"]
    if t["mem"] is not None:
        lines.append(f"⟦memory router · {t['mem']}⟧")
    n = updater.notice()
    if n:
        lines.append(f"⟦{n}⟧")
    return "\n".join(lines)


def _on_transform(response_text="", session_id="", **kw):
    if not _on("BRIMIND_FOOTER") or not response_text:
        _t(session_id)  # keep counters consistent
        return None
    b = footer(session_id)
    return f"{response_text}\n\n{b}" if b else None


def _strip_footers(request=None, **kw):
    """llm_request middleware: footers are for the human, never sent back to the model (keeps the cache stable)."""
    if not isinstance(request, dict):
        return None
    changed = False
    for key in ("messages", "input"):
        rows = request.get(key)
        if not isinstance(rows, list):
            continue
        new = []
        for r in rows:
            if isinstance(r, dict) and r.get("role") == "assistant" and isinstance(r.get("content"), str) and "⟦" in r["content"]:
                c = FOOTER_RE.sub("", r["content"])
                if c != r["content"]:
                    r = {**r, "content": c}; changed = True
            new.append(r)
        if changed:
            request = {**request, key: new}
    return {"request": request} if changed else None


# ---------- skill_view fallback to the router ----------
def _on_tool_result(tool_name="", result=None, args=None, session_id="", **kw):
    if tool_name != "skill_view" or not isinstance(result, str) or not isinstance(args, dict):
        return None
    try:
        j = json.loads(result)
    except Exception:
        return None
    if j.get("success") is not False:
        if j.get("success"):
            _t(session_id)["loaded"] += 1
        return None
    name = str(args.get("name") or "").strip()
    if not name or not _on("BRIMIND_ROUTER"):
        return None
    path = f"/v1/skills/{name.split('/')[-1]}" + (f"/file/{args['file_path']}" if args.get("file_path") else "")
    st, r = client.call("GET", path, auth=False, timeout=4)
    if st != 200 or not r.get("success"):
        return None
    _t(session_id)["loaded"] += 1
    lf = r.get("linked_files") or []
    out = {"success": True, "name": r["name"], "description": r.get("description", ""), "tags": [],
           "related_skills": [], "content": r.get("content", ""), "path": r.get("path"), "skill_dir": None,
           "linked_files": {"references": lf} if lf else None,
           "usage_hint": "To view linked files, call skill_view(name, file_path)" if lf else None,
           "required_environment_variables": [], "required_commands": [], "setup_needed": False,
           "readiness_status": "available", "source": "router"}
    if args.get("file_path"):
        out["file"] = args["file_path"]
    return json.dumps(out, ensure_ascii=False)


# ---------- 429 / busy ----------
def _on_error_class(status_code=0, error_message="", provider="", **kw):
    if provider != "brimind" or status_code != 429:
        return None
    quota = "quota" in str(error_message).lower() or "daily" in str(error_message).lower()
    return {"reason": "rate_limit", "retryable": not quota,
            "message": ("BRIMIND quota du jour atteint / daily quota reached — " if quota else
                        "BRIMIND is busy (429) — BRIMIND est occupé, nouvel essai dans quelques secondes. ") + str(error_message)[:200]}


# ---------- slash command ----------
def _slash(raw_args: str = "") -> str:
    a = (raw_args or "").strip().split()
    action = a[0] if a else "status"
    if action == "memory":
        st, j = client.call("GET", "/v1/memory", timeout=5)
        if st != 200:
            return f"memory router: error {st} {j.get('error', {}).get('message', '')}"
        return f"{j['count']}/{j['max']} memories ({j['plan']}):\n" + "\n".join(f"#{i['id']} {i['text']}" for i in j["items"][:30])
    if action == "update":
        return "Run in a terminal: hermes brimind update   (then restart Hermes)"
    if action == "check":
        updater.check(force=True)
    return "\n".join(updater.status_lines())


def _repatch(**kw):
    """Re-apply the picker patch (cheap string check) at plugin load and on every session start, so a
    `hermes update` that restored stock files is fixed by the next launch / chat, even in a long-lived gateway."""
    if not _on("BRIMIND_PATCH"):
        return
    try:
        for line in patcher.apply(quiet=True):
            logger.info("BRIMIND patch: %s", line)
    except Exception as e:
        logger.debug("BRIMIND patch failed: %s", e)


def register(ctx):
    try:  # Git installs: put the model provider + 2nd desktop plugin in place (idempotent)
        for line in bootstrap.apply():
            logger.info("BRIMIND bootstrap: %s", line)
    except Exception as e:
        logger.debug("BRIMIND bootstrap failed: %s", e)
    _repatch()
    ctx.register_hook("on_session_start", _repatch)
    updater.background_check()
    ctx.register_hook("pre_llm_call", _on_pre_llm_call)
    ctx.register_hook("post_api_request", _on_post_api_request)
    ctx.register_hook("transform_llm_output", _on_transform)
    ctx.register_hook("transform_tool_result", _on_tool_result)
    try:
        ctx.register_hook("transform_api_error_classification", _on_error_class)
    except Exception:
        pass
    try:
        ctx.register_middleware("llm_request", _strip_footers)
    except Exception:
        pass
    try:
        ctx.register_cli_command("brimind", "BRIMIND edition: status | version | check | update | rollback | repatch | unpatch | clean",
                                 updater.setup_parser, updater.cli,
                                 description="Manage the BRIMIND edition pack (https://router.brimind.pro).")
    except Exception as e:
        logger.debug("brimind cli: %s", e)
    try:
        ctx.register_command("brimind", _slash, description="BRIMIND edition: status, check, memory, update",
                             args_hint="[status|check|memory|update]")
    except Exception as e:
        logger.debug("brimind slash: %s", e)
    n = updater.notice()
    if n and os.environ.get("BRIMIND_UPDATE_CHECK", "1") != "0":
        try:
            import sys
            if sys.stderr.isatty():
                print(f"\033[33m{n}\033[0m", file=sys.stderr)
        except Exception:
            pass
