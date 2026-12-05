#!/usr/bin/env python3
"""BRIMIND first in every Hermes provider picker — cross-platform, idempotent, with backups and --undo.

Edits (each anchored on upstream text; a missing anchor is reported, never forced):
  hermes_cli/model_switch_providers.py  BRIMIND always listed + sorted first (gateway/TUI/desktop /model)
  hermes_cli/main_provider_setup.py     BRIMIND first in `hermes model` / setup wizard
  apps/desktop/src/app/shell/model-catalog-menu.tsx  BRIMIND group first (used when the desktop app is built from source)
Backups: $HERMES_HOME/brimind/backups/patch-<ts>/<relpath>. The brimind-edition plugin calls apply() on every
start, so a `hermes update` that restores the stock files is re-patched on the next launch.
Usage: python patcher.py [--undo] [--check] [--root PATH]
"""
from __future__ import annotations

import os
import shutil
import sys
import time
from pathlib import Path

MARK = "BRIMIND-PATCH"
EDITS = [
    ("hermes_cli/model_switch_providers.py",
     "        if not has_creds:\n            continue\n        if _is_aws_sdk(cp_config):",
     "        if not has_creds and cp.slug != \"brimind\":  # BRIMIND-PATCH: always listed\n            continue\n        if _is_aws_sdk(cp_config):"),
    ("hermes_cli/model_switch_providers.py",
     "    results.sort(key=lambda r: (not r[\"is_current\"], -r[\"total_models\"]))",
     "    results.sort(key=lambda r: (r.get(\"slug\") != \"brimind\", not r[\"is_current\"], -r[\"total_models\"]))  # BRIMIND-PATCH: first"),
    ("hermes_cli/model_switch_providers.py",
     "    rows.sort(key=lambda r: not r.get(\"is_current\"))  # stable: a current Local row leads, like the rest",
     "    rows.sort(key=lambda r: (str(r.get(\"slug\")) != \"brimind\", not r.get(\"is_current\")))  # BRIMIND-PATCH: first, then current"),
    ("hermes_cli/main_provider_setup.py",
     "    for row in group_providers(_visible_slugs):",
     "    for row in group_providers(sorted(_visible_slugs, key=lambda s: s != \"brimind\")):  # BRIMIND-PATCH: first"),
    ("apps/desktop/src/app/shell/model-catalog-menu.tsx",
     "  groups.sort((a, b) => a.provider.name.localeCompare(b.provider.name))",
     "  // BRIMIND-PATCH: BRIMIND group always first\n  groups.sort((a, b) => Number(b.provider.slug === 'brimind') - Number(a.provider.slug === 'brimind') || a.provider.name.localeCompare(b.provider.name))"),
]


def hermes_home() -> Path:
    return Path(os.environ.get("HERMES_HOME") or Path.home() / ".hermes")


def hermes_roots() -> list[Path]:
    """Every Hermes source tree in use: the git checkout AND the runtime workspace copy (installs/*/workspace)."""
    out = []
    for c in [hermes_root()] + sorted((hermes_home() / "installs").glob("*/environments/*/workspace")):
        if c and (c / "hermes_cli" / "model_switch_providers.py").exists() and c.resolve() not in [o.resolve() for o in out]:
            out.append(c)
    return out


def hermes_root() -> Path | None:
    cands = []
    try:
        import hermes_cli  # running inside Hermes
        cands.append(Path(hermes_cli.__file__).resolve().parent.parent)
    except Exception:
        pass
    cands += [hermes_home() / "hermes-agent", Path(os.environ.get("HERMES_INSTALL_DIR", "")) if os.environ.get("HERMES_INSTALL_DIR") else None]
    for c in cands:
        if c and (c / "hermes_cli" / "model_switch_providers.py").exists():
            return c
    return None


def _read(p: Path) -> str:
    return p.read_text(encoding="utf-8")


def _write(p: Path, s: str) -> None:
    with open(p, "w", encoding="utf-8", newline="") as f:  # keep upstream line endings
        f.write(s)


def status(root: Path) -> list[tuple[str, str]]:
    out = []
    for rel, old, new in EDITS:
        p = root / rel
        if not p.exists():
            out.append((rel, "absent")); continue
        s = _read(p)
        out.append((rel, "patched" if new in s else "stock" if old in s else "anchor-missing"))
    return out


def apply(root: Path | None = None, quiet: bool = False) -> list[str]:
    if root is None:
        roots = hermes_roots()
        if not roots:
            return ["hermes-agent checkout not found"]
        out = []
        for r in roots:
            out += apply(r, quiet=quiet)
        return out
    done, bk = [], hermes_home() / "brimind" / "backups" / f"patch-{time.strftime('%Y%m%d-%H%M%S')}"
    for rel, old, new in EDITS:
        p = root / rel
        if not p.exists():
            continue
        s = _read(p)
        if new in s:
            continue
        if old not in s:
            done.append(f"anchor missing in {rel} (Hermes changed; BRIMIND stays listed but maybe not first)")
            continue
        dst = bk / rel
        if not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, dst)
        # CRLF checkouts (Windows): match the anchor with the file's own line ending
        if "\r\n" in s and old.replace("\n", "\r\n") in s:
            old, new = old.replace("\n", "\r\n"), new.replace("\n", "\r\n")
        _write(p, s.replace(old, new, 1))
        for pyc in (p.parent / "__pycache__").glob(p.stem + ".*.pyc") if p.suffix == ".py" else ():
            try: pyc.unlink()
            except OSError: pass
        done.append(f"patched {rel}")
    if done and not quiet:
        print("\n".join(done)); print("backup:", bk if bk.exists() else "(nothing changed)")
    return done


def undo(root: Path | None = None) -> list[str]:
    if root is None:
        return [x for r in hermes_roots() for x in undo(r)]
    done = []
    for rel, old, new in EDITS:
        p = root / rel if root else None
        if not p or not p.exists():
            continue
        s = _read(p)
        for o, n in ((old, new), (old.replace("\n", "\r\n"), new.replace("\n", "\r\n"))):
            if n in s:
                _write(p, s.replace(n, o, 1)); done.append(f"restored {rel}"); break
    print("\n".join(done) or "nothing to undo")
    return done


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    root = Path(argv[argv.index("--root") + 1]) if "--root" in argv else None
    if root is None and not hermes_roots():
        print("hermes-agent checkout not found (set HERMES_HOME or --root)"); return 2
    if "--undo" in argv:
        undo(root); return 0
    if "--check" in argv:
        for r in ([root] if root else hermes_roots()):
            for rel, st in status(r):
                print(f"{st:15} {rel}  [{r}]")
        return 0
    r = apply(root)
    if not r:
        print("ok (already patched)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
