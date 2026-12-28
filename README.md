# agy-plugin-cc

![Claude Code and Gemini working together](docs/banner.webp)

Let Claude Code hand work to Google Gemini.

Type `/agy:agy` and a task. A small Sonnet helper passes it unchanged to Gemini and sends the answer
back. Your main Claude session stays free and doesn't spend effort on it.

By default it uses the newest Gemini in `agy models` (highest version: 4, 5, 6...) at high effort,
looked up each hour, so no model name goes stale. `--effort` and `--model` change that, as in the
Codex plugin. `xhigh` and `max` empty the 5-hour quota fast. `--model` takes a short name
(`carbon`, `orchestrator`, `opus`) and picks the newest match.

Gemini starts in the folder you are working in, sees its file list and picks what to read by itself.
It only reads your files unless you ask it to change something. It can also search the web and make images.

## What you need

- The agy (Antigravity) CLI, signed in. Run `agy` once to log in.
- [uv](https://docs.astral.sh/uv/)

## Install

```
/plugin marketplace add HamzaYslmn/agy-plugin-cc
/plugin install agy@agy-plugin-cc
/agy:setup
```

- `/agy:setup` tells you whether everything is ready and which models will be used.
- `/agy:usage` shows how much of your weekly and 5-hour Gemini quota is left.
- `/agy:status` lists running and recent Gemini jobs.

## Examples

```
/agy:agy look through my files and tell me what to improve next
/agy:agy review src/worker.py for race conditions
/agy:agy fix the failing test in tests/test_api.py
/agy:agy --effort xhigh find the deadlock in src/queue.py
/agy:agy --model orchestrator plan the migration to the new API
/agy:agy draw a forest road at dusk, 16:9
```

To update: `/plugin marketplace update agy-plugin-cc`
