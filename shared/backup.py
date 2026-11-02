"""Save points for the Jarvis code (__OWNER__ asked for 'git save points, undo, GitHub backup').

Every night at 3:15am the scheduler makes a save point: a git commit of the code (never secrets or personal
data — .gitignore keeps .env, data/, documents/, social/, logs/ etc. out, and a scan below refuses to save
anything that looks like a password or key). If GitHub is connected (Connect GitHub Backup.command), the save
point is also copied to __OWNER__'s PRIVATE GitHub repo. Any save point can be restored on request.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "data" / "backup_status.json"
SECRET_NAMES = re.compile(r"(^|/)(\.env[^/]*|.*client_secret.*|.*credentials?\.json|.*token.*\.json|.*\.pem|.*\.p12|.*\.key)$", re.I)
SECRET_TEXT = re.compile(rb"sk-[A-Za-z0-9_\-]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY|ya29\.[A-Za-z0-9_\-]{20,}|1//0[A-Za-z0-9_\-]{30,}"
                         rb"|AKIA[0-9A-Z]{16}|xox[bp]-[A-Za-z0-9\-]{20,}|ghp_[A-Za-z0-9]{30,}"
                         rb"|GOCSPX-[A-Za-z0-9_\-]{20,}|AIza[0-9A-Za-z_\-]{35}|github_pat_[A-Za-z0-9_]{30,}")   # + Google client secrets / API keys, GitHub tokens (Oct 24)


def _git() -> str:
    return shutil.which("git") or "/usr/bin/git"


def _run(*args: str, timeout: int = 120) -> subprocess.CompletedProcess:
    return subprocess.run([_git(), *args], cwd=ROOT, capture_output=True, text=True, timeout=timeout)


def _save_state(d: dict) -> dict:
    try:
        STATE.parent.mkdir(exist_ok=True)
        STATE.write_text(json.dumps(d, indent=1))
    except Exception:
        pass
    return d


def status() -> dict:
    try:
        d = json.loads(STATE.read_text())
    except Exception:
        d = {}
    remote = _run("remote", "get-url", "origin")
    d["github"] = remote.stdout.strip() if remote.returncode == 0 else None
    log = _run("log", "-8", "--pretty=%h|%ad|%s", "--date=format:%Y-%m-%d %H:%M")
    d["recent_save_points"] = [dict(zip(("id", "when", "note"), l.split("|", 2))) for l in log.stdout.splitlines() if l]
    return d


def save_point(note: str = "", push: bool = True) -> dict:
    """Commit the code if anything changed (secrets refused), then push to GitHub if it's connected."""
    when = time.strftime("%Y-%m-%d %H:%M")
    add = _run("add", "-A")
    if add.returncode != 0:
        return _save_state({"last_try": when, "ok": False, "error": add.stderr.strip()[:300]})
    staged = [f for f in _run("diff", "--cached", "--name-only").stdout.splitlines() if f]
    if not staged:
        res = {"last_try": when, "ok": True, "saved": False, "note": "nothing changed since the last save point"}
    else:
        bad = [f for f in staged if SECRET_NAMES.search(f) and not f.endswith(".env.example")]
        for f in staged:
            p = ROOT / f
            try:
                if p.is_file() and p.stat().st_size < 5_000_000 and SECRET_TEXT.search(p.read_bytes()):
                    bad.append(f)
            except Exception:
                pass
        if bad:
            _run("reset", "-q")
            return _save_state({"last_try": when, "ok": False, "saved": False,
                                "error": "Refused: these files look like they contain passwords/keys: " + ", ".join(sorted(set(bad)))[:400]})
        msg = f"Save point {when}" + (f" — {note}" if note else "") + f" ({len(staged)} files)"
        c = _run("commit", "-q", "-m", msg)
        if c.returncode != 0:
            return _save_state({"last_try": when, "ok": False, "error": (c.stderr or c.stdout).strip()[:300]})
        res = {"last_try": when, "ok": True, "saved": True, "files": len(staged), "message": msg, "last_saved": when}
    if push and _run("remote", "get-url", "origin").returncode == 0:
        p = _run("push", "-q", "origin", "HEAD", timeout=300)
        res["github"] = "copied to GitHub" if p.returncode == 0 else f"GitHub copy failed: {p.stderr.strip()[:200]}"
        if p.returncode == 0:
            res["last_github"] = when
    try:
        prev = json.loads(STATE.read_text())
    except Exception:
        prev = {}
    return _save_state({**prev, **res})
