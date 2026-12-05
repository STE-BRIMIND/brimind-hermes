# BRIMIND edition installed

Enable it, then restart Hermes (and the desktop app):

    hermes plugins enable brimind-edition

On the first load it also puts in place the **BRIMIND model provider** and the
**bot-context-lengths** desktop plugin. Then add your key once:

    hermes model   →  BRIMIND  →  paste your bk- key   (https://ai.brimind.pro/developers)

Check: `hermes brimind status` · Update: `hermes plugins update brimind-edition` · Stop: `hermes plugins disable brimind-edition`
