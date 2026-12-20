# agy-plugin-cc

![Claude Code and Gemini working together](docs/banner.webp)

Let Claude Code hand work to Google Gemini.

Type `/agy:agy` and a task. A small Sonnet helper passes it unchanged to Gemini and sends the answer
back. Your main Claude session stays free and doesn't spend effort on it.

By default it uses the newest Gemini in `agy models` (highest version: 4, 5, 6...) at high effort,
looked up each hour, so no model name goes stale. Higher tiers (xhigh, max) empty the 5-hour quota fast; pick one, or any other
model, by name: `/agy:agy use gemini-...-xhigh to ...`.

Gemini only reads your files unless you ask it to change something. It can also make images.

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
/agy:agy review src/worker.py for race conditions
/agy:agy fix the failing test in tests/test_api.py
/agy:agy draw a forest road at dusk, 16:9
```

To update: `/plugin marketplace update agy-plugin-cc`
