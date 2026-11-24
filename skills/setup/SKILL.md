---
name: setup
description: Install the lean-session status line on this machine (gauge + cache-expiry data the cold-cache guard relies on). Run once per machine after installing the plugin.
disable-model-invocation: true
---

1. Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/setup.py" --check`. If `${CLAUDE_PLUGIN_ROOT}` is not expanded, take `installPath` of `lean-session@lean-session` from `~/.claude/plugins/installed_plugins.json`.
2. Show the user the current and proposed `statusLine`. If a different one is installed, say it will be backed up and ask before continuing.
3. Run the same command without `--check`. Report the result in one line; the gauge appears after the next response.
