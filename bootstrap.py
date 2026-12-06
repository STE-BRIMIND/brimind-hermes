"""Put the rest of the BRIMIND pack in place when this plugin is installed from Git.

`hermes plugins install <repo>` (or Desktop: Capabilities → Plugins → Install from Git) installs ONE plugin:
this folder → $HERMES_HOME/plugins/brimind-edition (+ desktop/plugin.js → desktop-plugins/brimind-edition).
The pack has two more pieces, shipped under bundled/ and copied here on every plugin load (cheap, idempotent):

  bundled/model-providers/brimind          → $HERMES_HOME/plugins/model-providers/brimind
  bundled/desktop-plugins/bot-context-lengths → <hermes root>/desktop-plugins/bot-context-lengths

A copy is only written when the target is missing or was written by us before (marker file), so a
provider/desktop plugin the user placed by hand is never overwritten. `hermes brimind clean` removes our copies.
"""
from __future__ import annotations

import filecmp
import os
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
MARKER = ".brimind-pack"


def _home() -> Path:
    return Path(os.environ.get("HERMES_HOME") or Path.home() / ".hermes")


def _root() -> Path:
    try:
        from hermes_constants import get_default_hermes_root
        return Path(get_default_hermes_root())
    except Exception:
        return _home()


def targets() -> list[tuple[Path, Path]]:
    b = HERE / "bundled"
    return [(b / "model-providers" / "brimind", _home() / "plugins" / "model-providers" / "brimind"),
            (b / "desktop-plugins" / "bot-context-lengths", _root() / "desktop-plugins" / "bot-context-lengths")]


def _same(a: Path, b: Path) -> bool:
    cmp = filecmp.dircmp(a, b, ignore=[MARKER, "__pycache__"])
    if cmp.left_only or cmp.right_only or cmp.diff_files or cmp.funny_files:
        return False
    return all(_same(a / d, b / d) for d in cmp.common_dirs)


def _clean_stale_staging(max_age: float = 600.0) -> list[str]:
    """The desktop app installs desktop/plugin.js itself via a `.brimind-edition.staging-*` dir.
    A crashed/killed install leaves that dir behind and the next start fails with ENOTEMPTY.
    We never write desktop-plugins/brimind-edition; we only remove OUR stale staging dirs (>10 min old)."""
    import time
    out = []
    d = _root() / "desktop-plugins"
    try:
        for p in d.glob(".brimind-edition.staging-*"):
            if p.is_dir() and not p.is_symlink() and time.time() - p.stat().st_mtime > max_age:
                shutil.rmtree(p, ignore_errors=True)
                out.append(f"removed stale staging {p.name}")
    except OSError:
        pass
    return out


def apply() -> list[str]:
    out = _clean_stale_staging()
    for src, dst in targets():
        if not src.is_dir():
            continue
        if dst.is_symlink() or (dst.exists() and not (dst / MARKER).exists()):
            out.append(f"kept (not ours): {dst}")
            continue
        if dst.exists() and _same(src, dst):
            continue
        tmp = dst.with_name("." + dst.name + ".brimind-tmp")
        shutil.rmtree(tmp, ignore_errors=True)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(src, tmp, ignore=shutil.ignore_patterns("__pycache__"))
        (tmp / MARKER).write_text("installed by the brimind-edition plugin; `hermes brimind clean` removes it\n")
        if dst.exists():
            shutil.rmtree(dst)
        tmp.rename(dst)
        out.append(f"installed {dst}")
    return out


def clean() -> list[str]:
    out = []
    for _src, dst in targets():
        if dst.is_dir() and not dst.is_symlink() and (dst / MARKER).exists():
            shutil.rmtree(dst)
            out.append(f"removed {dst}")
    return out


def status() -> list[str]:
    lines = []
    for _src, dst in targets():
        st = "missing" if not dst.exists() else ("pack" if (dst / MARKER).exists() else "user-managed")
        lines.append(f"component: {st:12} {dst.parent.name}/{dst.name}")
    return lines
