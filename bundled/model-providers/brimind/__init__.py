"""BRIMIND model provider for Hermes (https://api.brimind.pro/v1).

Install: drop this folder in $HERMES_HOME/plugins/model-providers/brimind/ (the one-line installer
from https://api.brimind.pro/hermes does it). Then: `hermes model` -> BRIMIND -> paste your bk- key.
The flow stores BRIMIND_API_KEY in $HERMES_HOME/.env, loads your plan's models from /v1/models,
defaults to codex:medium and runs a test call.
"""
from __future__ import annotations

import os

import json
import time
import urllib.error
import urllib.request

from providers import register_provider
from providers.base import ProviderProfile

BASE_URL = "https://api.brimind.pro/v1"
KEY_ENV = "BRIMIND_API_KEY"
DEFAULT_MODEL = "codex:medium"
PREFERRED = ["codex:medium", "medium", "smart", "codex:high", "claude:medium", "codex:low",
             "claude:high", "claude:low", "fast", "vision", "auto"]

LABELS = {
    "claude:low": "Claude · low (Haiku)", "claude:medium": "Claude · medium (Sonnet)", "claude:high": "Claude · high (Opus)",
    "codex:low": "Codex · low (GPT Luna)", "codex:medium": "Codex · medium (GPT Terra)", "codex:high": "Codex · high (GPT Sol)",
    "fast": "Fast · quickest replies", "medium": "Medium · balanced", "smart": "Smart · strongest reasoning",
    "vision": "Vision · images", "auto": "Auto · BRIMIND picks",
}
_CAPS = {"supports_tools": True, "supports_reasoning": False, "context_window": 200000}
_VISION = {"vision", "auto", "smart", "medium", "codex:low", "codex:medium", "codex:high",
           "claude:low", "claude:medium", "claude:high"}
MODEL_CAPS = {m: {**_CAPS, "supports_vision": m in _VISION, "model_family": "brimind"} for m in PREFERRED}


def _http(path: str, key: str, body: dict | None = None, timeout: float = 15.0):
    req = urllib.request.Request(BASE_URL + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json",
                                          "User-Agent": "hermes-brimind-plugin/1.0.1"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        try:
            j = json.loads(e.read().decode() or "{}")
        except Exception:
            j = {}
        return e.code, j
    except Exception as e:  # network
        return 0, {"error": {"message": str(e)}}


def _err(j: dict) -> str:
    e = (j or {}).get("error")
    return (e.get("message") if isinstance(e, dict) else str(e or "")) or "unknown error"


def _setup_flow(config, current_model, args) -> None:
    from hermes_cli.config import get_env_value, save_env_value
    from hermes_cli.model_setup import note_setup_failure, persist_model_selection
    from hermes_cli.secret_prompt import masked_secret_prompt

    print("\n  BRIMIND — API incluse dans votre abonnement / included with your subscription")
    print("  Your key: https://ai.brimind.pro/developers  (starts with bk-)\n")
    existing = (get_env_value(KEY_ENV) or "").strip()
    prompt = "  Paste your BRIMIND key (bk-...)" + (" [Enter = keep current]" if existing else "") + ": "
    try:
        key = masked_secret_prompt(prompt).strip()
    except (KeyboardInterrupt, EOFError):
        print("\n  Cancelled.")
        return
    key = key or existing
    if not key:
        print("  No key entered. Cancelled.")
        return note_setup_failure("auth")
    if not key.startswith("bk-"):
        print("  ✗ A BRIMIND key starts with 'bk-'. Copy it from https://ai.brimind.pro/developers")
        return note_setup_failure("auth")

    status, j = _http("/models", key)
    if status != 200:
        print(f"  ✗ Key rejected ({status}): {_err(j)}")
        return note_setup_failure("auth")
    models = [m.get("id") for m in j.get("data", []) if m.get("id")]
    if not models:
        print("  ✗ Your plan exposes no models.")
        return note_setup_failure("no_models")
    save_env_value(KEY_ENV, key)
    plan = ""
    print(f"  ✓ Key OK — {len(models)} models: {', '.join(models)}")

    cur = current_model if current_model in models else ""
    default = cur or (DEFAULT_MODEL if DEFAULT_MODEL in models else next((m for m in PREFERRED if m in models), models[0]))
    notes = {m: LABELS.get(m, m) for m in models}
    print("  Models on your plan:")
    for m in models:
        print(f"    {m:<14} {notes[m]}")
    chosen = None
    try:
        from hermes_cli.auth import _prompt_model_selection
        chosen = _prompt_model_selection(models, current_model=default, notes=notes,
                                         title="Choose your BRIMIND model (change later with /model or `hermes model`):")
    except Exception:
        chosen = None
    if not chosen:
        print("  No model chosen. Key saved; run `hermes model` again to pick one.")
        return

    persist_model_selection(chosen, "brimind", base_url=BASE_URL)
    print(f"  Default model set to: {chosen} (via BRIMIND)")
    print("  Testing…", end="", flush=True)
    t0 = time.time()
    status, r = _http("/chat/completions", key, {"model": chosen, "max_tokens": 20,
                                                  "messages": [{"role": "user", "content": "Reply with exactly: BRIMIND OK"}]}, timeout=120)
    if status == 200:
        txt = ((r.get("choices") or [{}])[0].get("message") or {}).get("content", "").strip()
        print(f" ✓ {txt[:60]!r} in {time.time() - t0:.1f}s. BRIMIND is ready: run `hermes`.")
    else:
        print(f" ✗ test call failed ({status}): {_err(r)}")


class BrimindProfile(ProviderProfile):
    def get_model_context_length(self, model: str) -> int | None:
        return 200000

    def get_max_tokens(self, model: str | None) -> int | None:
        return 16384

    # owner 2026-12-05: one Hermes session = one CLI session on BRIMIND. The gateway turns this into
    # X-Brimind-Session = hash(key_id + session_id + backend); subagents and /resume carry their own id.
    # Side calls (title/summary/compression/vision) come through auxiliary_client without a session_id:
    # they reuse the turn's bound session id + ":aux" so they never reset the main CLI thread.
    # The logic lives in session_hook.py, re-read when its mtime changes (no gateway restart needed).
    def build_extra_body(self, *, session_id: str | None = None, **context):
        try:
            return _hook().extra_body(session_id, context)
        except Exception:
            return {"session_id": str(session_id)[:200]} if session_id else {}


_HOOK = {"mtime": None, "mod": None}


def _hook():
    import importlib.util
    # canonical path first: a hot-loaded copy may live in a dir that is later removed
    home = os.environ.get("HERMES_HOME") or os.path.expanduser("~/.hermes")
    f = os.path.join(home, "plugins", "model-providers", "brimind", "session_hook.py")
    if not os.path.exists(f):
        f = os.path.join(os.path.dirname(os.path.abspath(__file__)), "session_hook.py")
    m = os.path.getmtime(f)
    if _HOOK["mtime"] != m:
        spec = importlib.util.spec_from_file_location("_brimind_session_hook_%d" % int(m * 1000), f)
        mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
        _HOOK.update(mtime=m, mod=mod)
    return _HOOK["mod"]


def _profile_kwargs() -> dict:
    """Only pass fields this core's ProviderProfile knows (0.22.0 has no model_setup_flow, etc.)."""
    kw = dict(
        name="brimind",
        aliases=("brimind-api", "brimind-pro"),
        display_name="BRIMIND",
        description="BRIMIND subscribers — paste your bk- key (ai.brimind.pro/developers)",
        signup_url="https://ai.brimind.pro/developers",
        env_vars=(KEY_ENV,),
        base_url=BASE_URL,
        auth_type="api_key",
        default_aux_model="fast",
        fallback_models=tuple(PREFERRED),
        model_capabilities=MODEL_CAPS,
        model_setup_flow=_setup_flow,
    )
    try:
        import dataclasses
        known = {f.name for f in dataclasses.fields(ProviderProfile)}
    except Exception:
        try:
            import inspect
            known = set(inspect.signature(ProviderProfile.__init__).parameters) - {"self"}
        except Exception:
            known = {"name", "aliases", "display_name", "description", "env_vars", "base_url", "auth_type"}
    return {k: v for k, v in kw.items() if k in known or k == "name"}


def _make_profile():
    kw = _profile_kwargs()
    while True:  # belt and braces: drop any kwarg an exotic core still rejects
        try:
            return BrimindProfile(**kw)
        except TypeError as e:
            bad = next((k for k in list(kw) if k != "name" and f"'{k}'" in str(e)), None)
            if not bad:
                raise
            kw.pop(bad)


try:
    brimind = _make_profile()
    register_provider(brimind)
except Exception as _e:  # never block backend startup
    import logging
    logging.getLogger(__name__).warning("BRIMIND provider not registered on this Hermes core: %s", _e)
