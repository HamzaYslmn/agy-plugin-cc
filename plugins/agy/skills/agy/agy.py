#!/usr/bin/env python3
"""Drive the agy (Antigravity / Gemini) CLI from Claude Code. Stdlib only: `uv run agy.py ...`.

One hidden `agy --print` per task, prompt over stdin as stream-json (no argv limit, no codepage
mangling). Model: the newest Gemini in `agy models` at --effort high, looked up, never written in
here; --model takes a short name. Args after `--` go to agy verbatim.
"""
import argparse
import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

AGY = shutil.which("agy") or "agy"
HOME = Path.home() / ".gemini" / "antigravity-cli"
SESSIONS = HOME / "claude-sessions"
MODEL_CACHE = HOME / "claude-models.txt"     # 1 h: `agy models` is a ~3 s fetch
UPDATE_STAMP = HOME / "claude-last-update.txt"
JOBS = HOME / "claude-jobs.jsonl"
EFFORTS = ("low", "medium", "high", "xhigh", "max")
AUTH_RE = re.compile(r"not logged in|sign in to|log in to|authenticat\w* fail|no token", re.I)
# Trusted workspaces let default mode edit, and user-level command allows can write too.
READONLY = ["write_file(*)", "command(*)"]
# The window flash: agy's background updater runs detached (no console) and its `agy --version`
# child gets a fresh visible one. Only this switch reaches it ("true" exactly); keep_updated()
# takes over the updating, in our hidden console.
os.environ["AGY_CLI_DISABLE_AUTO_UPDATE"] = "true"
HIDDEN = {"capture_output": True, "text": True, "encoding": "utf-8", "errors": "replace"}
if os.name == "nt":
    HIDDEN["creationflags"] = 0x08000000      # CREATE_NO_WINDOW
MAX_FILES = 1500                              # paths listed per workspace dir, ~20k tokens
PREAMBLE = ("Workspace: {root}\nYou have no tool that lists or searches files, so they are listed "
            "below. Research on your own: open whatever is relevant with read_file and absolute "
            "paths, and give subagents the exact paths. Do not use run_command to read, list, "
            "search or move files. Use search_web whenever current or outside facts help. "
            "Stay inside the workspace: a read outside it can end the run."
            "\n\n{files}\n\nTask:\n")


def fresh(path: Path, secs: int) -> bool:
    return path.exists() and time.time() - path.stat().st_mtime < secs


def keep_updated() -> None:
    """Daily `agy update`, stamped first so a hang isn't retried. Never blocks the task."""
    if not fresh(UPDATE_STAMP, 86400):
        with contextlib.suppress(Exception):
            UPDATE_STAMP.touch()
            subprocess.run([AGY, "update"], timeout=180, **HIDDEN)


def pick_model(name: str | None = None, effort: str = "high") -> str | None:
    """`agy models` id for --model/--effort. name: an exact id, or a short one ("carbon",
    "orchestrator", "opus") matched as a substring; none = any Gemini. Among the matches at
    `effort`, the newest version wins (gemini-4 < gemini-5 < gemini-6), a tie goes to the one
    agy lists first. A name with no tiers (an Orchestrator) is taken as it is. None = no list
    or no Gemini at that effort: agy_turn then passes --effort to agy's own model."""
    if not fresh(MODEL_CACHE, 3600):
        out = subprocess.run([AGY, "models"], timeout=60, **HIDDEN).stdout
        rows = [l.split("\t")[0] for l in out.splitlines() if "\t" in l]
        if not rows:
            return None
        MODEL_CACHE.write_text("\n".join(rows), encoding="utf-8")
    rows = MODEL_CACHE.read_text(encoding="utf-8").split()
    if name in rows:
        return name
    hits = [r for r in rows if name in r] if name else [r for r in rows if r.startswith("gemini-")]
    pool = [r for r in hits if r.endswith("-" + effort)]
    if name and not pool:
        pool = [r for r in hits if r.rsplit("-", 1)[1] not in EFFORTS]   # untiered: Orchestrator
    if name and not pool:
        raise RuntimeError(f"no model matches '{name}' at {effort}. Run `agy models` for the names.")
    ver = lambda r: tuple(map(int, re.findall(r"\d+", r.split("-")[1]))) or (0,)  # unversioned: 0
    return max(pool, key=ver, default=None)   # max keeps the first of equals: agy's order


def log_job(**rec) -> None:
    """Append-only job log for `status`. ponytail: never trimmed; lines are tiny."""
    with contextlib.suppress(OSError), JOBS.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def run(prompt: str, a, conv: str | None = None, label: str | None = None) -> dict:
    """agy_turn() plus a start and an end line in the job log."""
    job, t0 = uuid.uuid4().hex[:8], time.time()
    log_job(id=job, kind=a.cmd, start=t0, cwd=os.getcwd(), model=a.model,
            task=" ".join((label or prompt).split())[:90], timeout=a.timeout + 30)
    try:
        rec = agy_turn(prompt, a, conv)
        log_job(id=job, end=time.time(), status="done", conversation=rec["conversation_id"])
        return rec
    except Exception as e:
        log_job(id=job, end=time.time(), status="failed", error=str(e)[:120])
        raise


def list_files(root: str) -> str:
    """The files under root for the prompt: agy dropped its list and search tools, and read-only
    mode denies the shell. Git's view (tracked + untracked, minus ignored), else a plain walk."""
    files = None
    with contextlib.suppress(OSError):              # git not installed
        p = subprocess.run(["git", "-C", root, "ls-files", "-z", "-co", "--exclude-standard"], **HIDDEN)
        files = p.stdout.split("\0")[:-1] if p.returncode == 0 else None
    if files is None:
        files = []
        # ponytail: the walk stops at 20k files (cwd = home dir); point it at a subfolder instead
        for d, subs, names in os.walk(root):
            subs[:] = [s for s in subs if s[0] != "." and s not in ("node_modules", "__pycache__")]
            files += [Path(d, n).relative_to(root).as_posix() for n in names]
            if len(files) > 20000:
                break
    files.sort(key=lambda f: (f.count("/"), f))     # shallow first, so a cut keeps the overview
    cut = f" (first {MAX_FILES} shown, deeper ones left out)" if len(files) > MAX_FILES else ""
    return "\n".join([f"{len(files)} files in {root}{cut}:", *files[:MAX_FILES]])


def permissions(roots: list[str], write: bool) -> str:
    """--settings JSON. It replaces the user's saved rules, so start from those. The explicit read
    allow matters: agy asks before reading e.g. .git, and an ask ends a headless run with no
    answer. A deny is only an error the model sees and works around."""
    saved = HOME / "settings.json"
    rules = json.loads(saved.read_text(encoding="utf-8")).get("permissions", {}) if saved.exists() else {}
    rules["allow"] = rules.get("allow", []) + [f"read_file({r})" for r in roots] + ["read_url(*)"]
    if not write:
        rules["deny"] = rules.get("deny", []) + READONLY
    return json.dumps({"permissions": rules})


def agy_turn(prompt: str, a, conv: str | None = None) -> dict:
    """One agy turn -> result record, plus the model agy reports it ran."""
    roots = [os.path.abspath(d) for d in [".", *a.dir]]
    cmd = [AGY, "--print=", "--input-format", "stream-json", "--output-format", "stream-json",
           "--print-timeout", f"{a.timeout}s"]
    for d in roots:
        cmd += ["--add-dir", d]
    if a.model:
        cmd += ["--model", a.model]
    elif a.cmd != "setup":            # agy refuses --effort next to an id that carries a tier
        cmd += ["--effort", a.effort]
    if a.write:
        cmd += ["--mode", "accept-edits"]
    if a.cmd != "image":                      # image tool writes into agy's own folder
        cmd += ["--settings", permissions(roots, a.write)]
    if a.cmd == "ask" and not conv:           # a resumed session already has the list
        prompt = PREAMBLE.format(root=roots[0], files="\n\n".join(map(list_files, roots))) + prompt
    cmd += ["--conversation", conv] if conv else []
    cmd += a.extra
    msg = json.dumps({"event": "user", "message": {"role": "user", "content": prompt}}) + "\n"

    for attempt in (1, 2, 3):   # a cold start can answer with a sign-in message: retry that only
        try:
            p = subprocess.run(cmd, input=msg, timeout=a.timeout + 30, **HIDDEN)
        except subprocess.TimeoutExpired:
            raise RuntimeError(f"no answer within {a.timeout + 30}s")
        evs = [json.loads(l) for l in p.stdout.splitlines() if l.startswith("{")]
        rec = next((e["result"] for e in evs if e.get("event") == "result"), None)
        if rec:
            if rec.get("status") != "SUCCESS":
                raise RuntimeError(rec.get("error") or rec.get("response") or "agy failed")
            # A denied tool is SUCCESS + empty reply, reason on stderr only.
            if not rec.get("response", "").strip() and p.stderr.strip():
                raise RuntimeError(p.stderr.strip())
            rec["model"] = next((e["init"].get("model") for e in evs if e.get("event") == "init"),
                                None)
            return rec
        out = (p.stdout + p.stderr).strip()
        if not AUTH_RE.search(out):
            raise RuntimeError(out or f"agy exited {p.returncode} with no output")
        time.sleep(3 * attempt)
    raise RuntimeError(out)


def turn(prompt: str, a) -> dict:
    """One prompt, resuming and saving named session `a.session` if set."""
    f = a.session and SESSIONS / (re.sub(r"[^\w.-]", "_", a.session) + ".id")
    rec = run(prompt, a, f.read_text().strip() if f and f.exists() else None)
    if f:
        SESSIONS.mkdir(parents=True, exist_ok=True)
        f.write_text(rec["conversation_id"])
    return rec


def pmap(fn, items, jobs) -> list:
    """Parallel map; exceptions come back as values so one failure can't kill the batch."""
    def safe(x):
        try:
            return fn(x)
        except Exception as e:
            return e
    with ThreadPoolExecutor(max(1, jobs)) as ex:
        return list(ex.map(safe, items))


def report(labels, results) -> int:
    for label, r in zip(labels, results):
        if isinstance(r, Exception):
            print(f"FAILED {label}: {r}", file=sys.stderr)
        else:
            print(f"===== {label} =====\n{r}" if len(results) > 1 else r)
    return int(any(isinstance(r, Exception) for r in results))


def cmd_ask(a) -> int:
    recs = pmap(lambda p: turn(p, a), a.prompt, 1 if a.session else a.jobs)  # a session is serial
    print(f"[agy model: {a.model}]", file=sys.stderr)
    return report([f"[{i}]" for i in range(1, len(recs) + 1)],
                  [r if isinstance(r, Exception) else r["response"].rstrip() for r in recs])


def gen_image(prompt: str, out: str, a) -> Path:
    """The tool ignores the requested path and writes into agy's brain/ folder, so each request
    carries a unique image_name and is matched on it (also what makes parallel safe)."""
    token = "gi" + uuid.uuid4().hex[:10]
    aspect = f"Pass aspect_ratio exactly: {a.aspect}\n" if a.aspect else ""
    since, said = time.time() - 60, ""
    try:   # a refused generation (quota) is a SUCCESS whose reply says why
        said = run("Use ONLY the generate_image tool, exactly once, then stop. No shell, do not "
                   f"move the file.\nPass image_name exactly: {token}\n{aspect}\n"
                   f"Generate this image: {prompt}", a, label=prompt)["response"].strip()
    except RuntimeError as e:
        said = str(e)          # the image can exist even when the turn ended badly
    hits = [p for p in (HOME / "brain").rglob(token + "*") if p.stat().st_mtime > since]
    if not hits:
        raise RuntimeError(f"no image produced. agy said: {said or '(nothing)'}")
    src = max(hits, key=lambda p: p.stat().st_mtime)
    dst = Path(out).with_suffix(src.suffix.lower())   # real format wins (usually .jpg)
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)
    return dst.resolve()


def cmd_image(a) -> int:
    if len(a.prompt) != len(a.out):
        sys.exit(f"{len(a.prompt)} prompts but {len(a.out)} outputs")
    return report(a.out, pmap(lambda io: gen_image(*io, a), list(zip(a.prompt, a.out)), a.jobs))


def cmd_setup(a) -> int:
    """Readiness check. Always exits 0: it runs under a skill's `!` preprocessing, where a
    non-zero exit aborts the whole invocation."""
    if not shutil.which("agy"):
        print("agy: NOT FOUND on PATH. Install Google's Antigravity CLI (agy), then run `agy` "
              "once to sign in.")
        return 0
    try:
        print("agy:", subprocess.run([AGY, "--version"], timeout=30, **HIDDEN).stdout.strip())
        a.model, a.timeout = None, 60                     # agy's default: quick and cheap
        agy_turn("Reply with exactly: OK", a)                # not a job: kept out of status
        print("sign-in: OK")
        print(f"model: {pick_model() or 'agy default at high effort (lookup failed)'}")
    except Exception as e:
        print(f"FAILED: {str(e)[:300]}. Run `agy` once interactively to sign in.")
    return 0


def cmd_status(a) -> int:
    """Last 10 jobs as a table, newest first. A job with no end line is `running` until its
    timeout has passed, then `lost` (killed process, closed session). Always exits 0."""
    jobs: dict[str, dict] = {}
    with contextlib.suppress(OSError):
        for line in JOBS.read_text(encoding="utf-8").splitlines():
            with contextlib.suppress(ValueError):
                r = json.loads(line)
                jobs.setdefault(r["id"], {}).update(r)
    rows = sorted((j for j in jobs.values() if "start" in j), key=lambda j: -j["start"])[:10]
    if not rows:
        print("No agy jobs yet.")
        return 0
    now = time.time()
    print("id | kind | status | started | duration | model | task | detail")
    for j in rows:
        status = j.get("status") or ("running" if now - j["start"] < j["timeout"] else "lost")
        secs = int(j.get("end", now) - j["start"])
        print(" | ".join([j["id"], j["kind"], status, time.strftime("%m-%d %H:%M",
              time.localtime(j["start"])), f"{secs // 60}m {secs % 60:02d}s",
              j.get("model") or "-", j["task"], j.get("error") or j.get("conversation", "")]))
    return 0


def cmd_usage(a) -> int:
    """agy answers /usage and /credits itself: no model turn, no quota spent. agy exposes no
    image-generation limit at all. Always exits 0 (runs under `!` preprocessing)."""
    for c in ("/usage", "/credits"):
        try:
            out = subprocess.run([AGY, "--print", c, "--output-format", "json"], timeout=60,
                                 **HIDDEN).stdout
            print(json.loads(out)["response"].strip())
        except Exception as e:
            print(f"{c}: FAILED ({str(e)[:200]}). Run /agy:setup.")
    return 0


def main() -> int:
    argv = sys.argv[1:]
    i = argv.index("--") if "--" in argv else len(argv)
    c = argparse.ArgumentParser(add_help=False)
    c.add_argument("-m", "--model", help="id from `agy models` or a short name such as carbon, "
                   "orchestrator, opus (default: newest Gemini)")
    # xhigh and max empty the 5-hour quota fast, so they are opt-in.
    c.add_argument("-e", "--effort", choices=EFFORTS, default="high", help="default: high")
    c.add_argument("-j", "--jobs", type=int, default=4, help="parallel agy processes")
    # 480 + 30 s grace stays under the Bash tool's 600 s cap, so our error fires, not its kill.
    c.add_argument("-t", "--timeout", type=int, default=480, help="seconds per turn")
    c.add_argument("-d", "--dir", action="append", default=[], help="extra workspace dir")
    c.set_defaults(session=None, write=False, aspect=None)
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    k = sub.add_parser("ask", parents=[c], help="run prompts in parallel; none = stdin")
    k.add_argument("prompt", nargs="*")
    k.add_argument("-s", "--session", help="named session; resumes the same conversation")
    k.add_argument("-w", "--write", action="store_true", help="agent may edit workspace files")
    k.set_defaults(fn=cmd_ask)

    g = sub.add_parser("image", parents=[c], help="generate images, one -o per prompt")
    g.add_argument("prompt", nargs="+")
    g.add_argument("-o", "--out", nargs="+", required=True)
    g.add_argument("--aspect", help="e.g. 16:9")
    g.set_defaults(fn=cmd_image)

    sub.add_parser("setup", parents=[c], help="check agy is installed and signed in"
                   ).set_defaults(fn=cmd_setup)
    sub.add_parser("usage", parents=[c], help="remaining quota and credits"
                   ).set_defaults(fn=cmd_usage)
    sub.add_parser("status", parents=[c], help="recent and running agy jobs"
                   ).set_defaults(fn=cmd_status)

    a = ap.parse_args(argv[:i])
    a.extra = argv[i + 1:]
    if a.cmd == "ask" and not a.prompt:
        a.prompt = [sys.stdin.read()]
    if a.cmd in ("setup", "usage", "status"):
        return a.fn(a)
    keep_updated()
    try:
        a.model = pick_model(a.model, a.effort)
        return a.fn(a)
    except (RuntimeError, OSError) as e:
        sys.exit(str(e))


if __name__ == "__main__":
    for s in (sys.stdin, sys.stdout, sys.stderr):   # Windows pipes default to cp1252
        s.reconfigure(encoding="utf-8")
    sys.exit(main())
