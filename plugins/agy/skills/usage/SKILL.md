---
name: usage
description: Show how much agy (Gemini) quota is left - weekly and 5-hour limits per model group - and AI credits.
disable-model-invocation: true
---

!`uv run "${CLAUDE_PLUGIN_ROOT}/skills/agy/agy.py" usage`

Show the output above as a short table: group, limit, remaining %, and when it resets in local time.
agy does not report image-generation limits.
