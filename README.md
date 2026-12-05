# BRIMIND edition for Hermes

Turns a stock Hermes Agent into the BRIMIND setup: BRIMIND model provider (all plan models), BRIMIND first in the
model pickers, public skills router + per-subscriber memory router (https://router.brimind.pro), token/router footer,
desktop status / busy card / agent badge, daily update check.

## Install from Hermes (one URL)

Desktop: **Capabilities → Plugins → Install from Git** → paste

    https://github.com/STE-BRIMIND/brimind-hermes

→ **Review repository** → **Install** (it is turned on) → restart Hermes.

CLI: `hermes plugins install STE-BRIMIND/brimind-hermes --enable` then restart.

On its first load the plugin also installs the BRIMIND model provider (`plugins/model-providers/brimind`) and the
`bot-context-lengths` desktop plugin. Last step: `hermes model` → **BRIMIND** → paste your `bk-` key
(https://ai.brimind.pro/developers).

## Manage

| | |
|---|---|
| status | `hermes brimind status` |
| stop / start | `hermes plugins disable brimind-edition` / `hermes plugins enable brimind-edition` (restart after) |
| update | `hermes plugins update brimind-edition` (or `hermes brimind update`) |
| remove | `hermes brimind unpatch && hermes brimind clean && hermes plugins remove brimind-edition` |

Env switches: `BRIMIND_ROUTER=off`, `BRIMIND_MEMORY=off`, `BRIMIND_FOOTER=off`, `BRIMIND_UPDATE_CHECK=0`, `BRIMIND_PATCH=off`.

## Layout

- repo root = the `brimind-edition` agent plugin (`plugin.yaml`, `__init__.py`, `dashboard/`)
- `desktop/plugin.js` = its desktop half (installed by Hermes into `desktop-plugins/brimind-edition`)
- `bundled/` = the model provider and the second desktop plugin, copied in place by `bootstrap.py`
- `scripts/` = the standalone installers also served at https://router.brimind.pro/install.sh
