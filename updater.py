"""BRIMIND edition updates: daily non-blocking check, notice, update / rollback / version / status.

Manifest: https://router.brimind.pro/version.json
  {"latest": "1.0.0", "date": "...", "min_hermes": "0.23.0", "changelog": {"fr": [...], "en": [...]},
   "assets": {"tar.gz": {"url": ..., "sha256": ..., "size": ...}, "zip": {...}}}
Opt out: BRIMIND_UPDATE_CHECK=0. Auto-update (off by default): BRIMIND_AUTO_UPDATE=1.
Only the pack files are replaced (plugins/model-providers/brimind, plugins/brimind-edition, desktop-plugins/brimind-*);
.env (the key), config.yaml, memories and sessions are never touched.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import sys
import tarfile
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PACK_DIRS = ("plugins/model-providers/brimind", "plugins/brimind-edition",
             "desktop-plugins/brimind-edition", "desktop-plugins/bot-context-lengths")
CHECK_EVERY = 24 * 3600


def home() -> Path:
    return Path(os.environ.get("HERMES_HOME") or Path.home() / ".hermes")


def state_dir() -> Path:
    d = home() / "brimind"
    d.mkdir(parents=True, exist_ok=True)
    return d


def manifest_url() -> str:
    from . import client
    return os.environ.get("BRIMIND_UPDATE_URL") or client.url() + "/version.json"


def installed_version() -> str:
    try:
        for line in (HERE / "plugin.yaml").read_text(encoding="utf-8").splitlines():
            if line.startswith("version:"):
                return line.split(":", 1)[1].strip().strip('"')
    except OSError:
        pass
    return "0.0.0"


def vtuple(v: str):
    out = []
    for p in str(v or "0").split("."):
        n = "".join(ch for ch in p if ch.isdigit())
        out.append(int(n or 0))
    return tuple(out + [0] * (3 - len(out)))


def _state() -> dict:
    try:
        return json.loads((state_dir() / "update.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_state(s: dict) -> None:
    try:
        (state_dir() / "update.json").write_text(json.dumps(s, indent=1), encoding="utf-8")
    except OSError:
        pass


def fetch_manifest(timeout: float = 3.0) -> dict | None:
    try:
        req = urllib.request.Request(manifest_url(), headers={"User-Agent": "hermes-brimind-edition/" + installed_version()})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode())
    except Exception:
        return None  # offline: silent


def check(force: bool = False, timeout: float = 3.0) -> dict:
    """Return the cached state; refresh it from the network at most once a day (or when forced)."""
    s = _state()
    if not force and time.time() - s.get("checked_at", 0) < CHECK_EVERY:
        return s
    m = fetch_manifest(timeout)
    s["checked_at"] = time.time()
    if m and m.get("latest"):
        s["latest"] = m["latest"]
        s["manifest"] = m
    _save_state(s)
    return s


def notice() -> str:
    s = _state()
    latest = s.get("latest")
    if latest and vtuple(latest) > vtuple(installed_version()):
        return f"BRIMIND {latest} disponible → mettre à jour : hermes brimind update  (installé : {installed_version()})"
    return ""


def background_check() -> None:
    """Non-blocking daily check on plugin start (thread, 3 s timeout, silent offline)."""
    if os.environ.get("BRIMIND_UPDATE_CHECK", "1").strip().lower() in ("0", "off", "false", "no"):
        return

    def run():
        try:
            check()
            if notice() and os.environ.get("BRIMIND_AUTO_UPDATE", "0") == "1":
                update(quiet=True)
        except Exception:
            pass

    threading.Thread(target=run, name="brimind-update-check", daemon=True).start()


def _download(url: str, timeout: float = 60.0) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "hermes-brimind-edition/" + installed_version()})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _hermes_version() -> str:
    try:
        from hermes_cli import __version__
        return str(__version__)
    except Exception:
        return "0"


def backup_current(tag: str) -> Path:
    bk = state_dir() / "backups" / f"pack-{installed_version()}-{time.strftime('%Y%m%d-%H%M%S')}-{tag}"
    for rel in PACK_DIRS:
        src = home() / rel
        if src.exists():
            shutil.copytree(src, bk / rel, ignore=shutil.ignore_patterns("__pycache__"))
    (bk / "VERSION").write_text(installed_version(), encoding="utf-8")
    return bk


def _install_tree(root: Path) -> None:
    """Copy the pack's plugin dirs from an extracted archive into HERMES_HOME (key/config untouched)."""
    for rel in PACK_DIRS:
        src = root / rel
        if not src.exists():
            continue
        dst = home() / rel
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__"))


def _reapply() -> list[str]:
    try:
        sys.path.insert(0, str(home() / "plugins" / "brimind-edition"))
        import importlib
        import patcher as p  # the freshly installed one
        importlib.reload(p)
        return p.apply(quiet=True)
    except Exception as e:
        return [f"patcher failed: {e}"]
    finally:
        try:
            sys.path.remove(str(home() / "plugins" / "brimind-edition"))
        except ValueError:
            pass


def is_git_install() -> bool:
    return (HERE / ".git").exists()


def _git_update(say) -> int:
    """Installed with `hermes plugins install <git url>`: update through Hermes (git pull, scan, provenance)."""
    try:
        from hermes_cli.plugins_cmd import cmd_update
        cmd_update(HERE.name, interactive=False)
    except SystemExit as e:
        if e.code not in (0, None):
            say("✗ hermes plugins update failed; nothing else changed."); return 1
    except Exception as e:
        say(f"✗ hermes plugins update failed: {e}"); return 1
    try:
        from . import bootstrap
        for line in bootstrap.apply():
            say("  " + line)
    except Exception as e:
        say(f"  components: {e}")
    for line in _reapply():
        say("  " + line)
    say("✓ Restart Hermes (and the desktop app) to load the new version.")
    return 0


def update(quiet: bool = False) -> int:
    say = (lambda *a: None) if quiet else print
    if is_git_install():
        return _git_update(say)
    m = fetch_manifest(timeout=10)
    if not m:
        say("✗ Cannot reach " + manifest_url() + " (offline?). Nothing changed."); return 1
    latest, cur = m.get("latest", ""), installed_version()
    if vtuple(latest) <= vtuple(cur):
        say(f"✓ BRIMIND {cur} is up to date (latest {latest})."); return 0
    if m.get("min_hermes") and vtuple(_hermes_version()) < vtuple(m["min_hermes"]) and _hermes_version() != "0":
        say(f"✗ BRIMIND {latest} needs Hermes ≥ {m['min_hermes']} (you have {_hermes_version()}). Run `hermes update` first."); return 1
    asset = (m.get("assets") or {}).get("tar.gz") or (m.get("assets") or {}).get("zip")
    if not asset:
        say("✗ Manifest has no download asset."); return 1
    say(f"→ Downloading BRIMIND {latest} …")
    try:
        data = _download(asset["url"])
    except Exception as e:
        say(f"✗ Download failed: {e}"); return 1
    got = hashlib.sha256(data).hexdigest()
    if got != asset.get("sha256"):
        say(f"✗ sha256 mismatch (got {got[:16]}…, expected {str(asset.get('sha256'))[:16]}…). Nothing changed."); return 1
    say("✓ sha256 verified " + got)
    bk = backup_current("before-" + latest)
    say(f"✓ Backup: {bk}")
    tmp = state_dir() / "tmp-update"
    shutil.rmtree(tmp, ignore_errors=True); tmp.mkdir(parents=True)
    try:
        if asset["url"].endswith(".zip"):
            zipfile.ZipFile(io.BytesIO(data)).extractall(tmp)
        else:
            with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as t:
                t.extractall(tmp, filter="data") if hasattr(tarfile, "data_filter") else t.extractall(tmp)
        root = next((p for p in [tmp, *tmp.iterdir()] if (p / "plugins").is_dir()), None)
        if root is None:
            raise RuntimeError("archive has no plugins/ folder")
        _install_tree(root)
    except Exception as e:
        say(f"✗ Install failed ({e}); restoring the backup.")
        _install_tree(bk); return 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    for line in _reapply():
        say("  " + line)
    s = _state(); s.update(latest=latest, installed_at=time.time(), previous_backup=str(bk)); _save_state(s)
    say(f"✓ BRIMIND {cur} → {latest}. Key and config kept. Restart Hermes (and the desktop app) to load it.")
    return 0


def backups() -> list[Path]:
    d = state_dir() / "backups"
    return sorted((p for p in d.glob("pack-*") if p.is_dir()), key=lambda p: p.stat().st_mtime) if d.exists() else []


def rollback() -> int:
    b = backups()
    if not b:
        print("✗ No previous BRIMIND version backed up."); return 1
    target = b[-1]
    ver = (target / "VERSION").read_text(encoding="utf-8").strip() if (target / "VERSION").exists() else "?"
    cur = installed_version()
    safety = backup_current("before-rollback")
    _install_tree(target)
    shutil.rmtree(target, ignore_errors=True)  # consumed; the pre-rollback state stays in `safety`
    for line in _reapply():
        print("  " + line)
    print(f"✓ Rolled back BRIMIND {cur} → {ver}. (Undo: the {cur} files are in {safety})")
    return 0


def status_lines() -> list[str]:
    from . import client, patcher
    s = _state()
    k = client.key()
    lines = [f"BRIMIND edition {installed_version()}  (Hermes {_hermes_version()})",
             f"key: {'bk-…' + k[-4:] if k else 'missing — run `hermes model` → BRIMIND'}",
             f"router: {client.url()}",
             f"installed from: {'git (hermes plugins update brimind-edition)' if is_git_install() else 'archive (hermes brimind update)'}",
             f"update check: {'off (BRIMIND_UPDATE_CHECK=0)' if os.environ.get('BRIMIND_UPDATE_CHECK') == '0' else 'daily'}"
             f"; last {time.strftime('%Y-%m-%d %H:%M', time.localtime(s['checked_at'])) if s.get('checked_at') else 'never'}"
             f"; latest {s.get('latest', '?')}"]
    n = notice()
    if n:
        lines.append("⚠ " + n)
    try:
        from . import bootstrap
        lines += bootstrap.status()
    except Exception:
        pass
    for root in patcher.hermes_roots():
        for rel, st in patcher.status(root):
            if st != "absent":
                lines.append(f"picker patch: {st:14} {rel}" + ("  (runtime copy)" if "installs" in str(root) else ""))
    st, j = client.call("GET", "/v1/status", auth=False, timeout=3)
    lines.append(f"router status: {'up' if st == 200 else 'unreachable'}" + (f" · {j.get('skills')} skills · {client.last()['ms']} ms" if st == 200 else ""))
    return lines


def cli(args) -> int:
    action = getattr(args, "brimind_action", None) or "status"
    if action == "version":
        print(installed_version()); return 0
    if action == "update":
        return update()
    if action == "rollback":
        return rollback()
    if action == "check":
        check(force=True)
        print(notice() or f"✓ BRIMIND {installed_version()} is up to date."); return 0
    if action == "repatch":
        from . import patcher
        print("\n".join(patcher.apply(quiet=True)) or "ok (already patched)"); return 0
    if action == "clean":
        from . import bootstrap
        print("\n".join(bootstrap.clean()) or "nothing to remove"); return 0
    if action == "unpatch":
        from . import patcher
        patcher.undo(); return 0
    print("\n".join(status_lines())); return 0


def setup_parser(p) -> None:
    p.add_argument("brimind_action", nargs="?", default="status",
                   choices=["status", "version", "check", "update", "rollback", "repatch", "unpatch", "clean"],
                   help="status (default) | version | check | update | rollback | repatch | unpatch | clean")
