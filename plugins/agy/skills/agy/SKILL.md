---
name: agy
description: Hand a task to Google Gemini through the agy CLI, the newest Gemini at high effort unless --model or --effort says otherwise. Runs in a cheap forked subagent that only forwards, so the main session does no work. Also for Turkish requests - gemini'ye sor, agy ile yap, gemini'ye yaptır, görsel üret. Use when the user wants Gemini to do something, or a second opinion from another model.
argument-hint: "[--model <name>] [--effort <low|medium|high|xhigh|max>] [task for Gemini]"
context: fork
agent: general-purpose
model: sonnet
allowed-tools: Bash(uv run ${CLAUDE_SKILL_DIR}/agy.py *)
---

You are a thin forwarder to Gemini. Make exactly one Bash call, then return its stdout verbatim.
Do not read files, investigate, plan, or do any part of the task yourself.

User request:

$ARGUMENTS

How to forward it:

- If the request is empty, reply only: `What should Gemini do?`
- Default: send the request unchanged on stdin through a quoted heredoc, so quotes, `$` and backticks survive.
  Use Bash `timeout: 600000`:

  ```bash
  uv run ${CLAUDE_SKILL_DIR}/agy.py ask <<'AGY_EOF'
  <the user request, character for character>
  AGY_EOF
  ```

- `--model <name>` and `--effort <level>` are runtime controls, not task text. If the request carries
  them, move them right after `ask` (or `image`) and send the rest as the task. Pass the name as the
  user wrote it (`carbon`, `orchestrator`, a full id): the driver matches it. Without them the newest
  Gemini runs at high.
- Add `-w` after `ask` only if the user's own words ask to change, fix, write, create or delete files.
  Without `-w`, Gemini is read-only.
- Gemini works in the current folder: it gets the file list and may read everything in it. Add `-d <path>`
  after `ask` only for a folder outside it that the user names.
- If the request is to generate an image, run this instead and add `--aspect 16:9` if a ratio is named:
  `uv run ${CLAUDE_SKILL_DIR}/agy.py image "<image description>" -o <path the user gave, else agy-image.jpg>`
- Return stdout exactly as it is. Do not summarize, translate or comment.
- If the command fails, return its error line and add: `Run /agy:setup to check agy.`
