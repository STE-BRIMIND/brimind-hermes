"""BRIMIND session id for every request (owner 2026-12-05). Re-read live by the plugin on mtime change."""


def extra_body(session_id, context):
    sid = str(session_id or "").strip()
    if not sid:
        try:  # auxiliary calls: the turn's bound session (agent.auxiliary_client runtime context)
            from agent.auxiliary_client import _RUNTIME_MAIN_CONTEXT
            ctx = _RUNTIME_MAIN_CONTEXT.get() or {}
            base = (ctx.get("cache_scope") or ctx.get("session_id") or "").strip()
            if base:
                sid = base + ":aux"
        except Exception:
            pass
    return {"session_id": sid[:200]} if sid else {}
