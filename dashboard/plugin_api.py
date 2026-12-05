"""Backend for the BRIMIND desktop plugin: /status (version + update notice + router) and /kind (sub-agent badge)."""
import importlib.util
import os
import sqlite3
import sys
from pathlib import Path

from fastapi import APIRouter

_p = Path(__file__).resolve().parent.parent
router = APIRouter()


def _pkg():
    """Load the plugin folder as a package (its modules use relative imports)."""
    name = "brimind_edition_pkg"
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, _p / "__init__.py", submodule_search_locations=[str(_p)])
        mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = mod
        spec.loader.exec_module(mod)
    return sys.modules[name]


@router.get("/status")
def status():
    pkg = _pkg()
    updater, client = pkg.updater, pkg.client
    s = updater.check()  # cached: network at most once a day
    st, j = client.call("GET", "/v1/status", auth=False, timeout=2)
    return {"installed": updater.installed_version(), "latest": s.get("latest"), "notice": updater.notice(),
            "router_up": st == 200, "skills": j.get("skills") if st == 200 else None}


@router.get("/kind")
def kind(session_id: str = ""):
    db = Path(os.environ.get("HERMES_HOME") or Path.home() / ".hermes") / "state.db"
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=1)
        row = con.execute("SELECT source, parent_session_id FROM sessions WHERE id=?", (session_id,)).fetchone()
        con.close()
    except Exception:
        row = None
    return {"subagent": bool(row and row[0] == "subagent"), "parent": row[1] if row else None}
