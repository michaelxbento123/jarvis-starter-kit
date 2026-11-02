#!/usr/bin/env python3
"""Jarvis Starter Kit - setup wizard (Mac and Windows).

Run it by double-clicking "Setup (Mac).command" or "Setup (Windows).bat" in the kit folder. Safe to run again any time
to change your choices: it remembers your answers and shows them as the default (just press Enter to keep one).

What it does, in order:
  1. Checks this computer has what the assistant needs (Python 3.11-3.13 and Node.js).
  2. Asks your name, what to call the assistant, and your time zone and quiet hours.
  3. Goes through every agent: turn it on or off, then yes/no for each of its features, then (optional) your
     personal details for it. Saved in kit/settings.json - you can also edit that file by hand.
  4. Asks for your API keys (saved only on this computer, in .env - never shared).
  5. Personalizes the code with your names, installs everything, and sets up the assistant's brain (Hermes),
     its personality, and the scheduled jobs.
Uses only Python's standard library, so it runs before anything else is installed.
"""
from __future__ import annotations

import json
import os
import platform
import re
import secrets
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

KIT_ROOT = Path(__file__).resolve().parents[1]
KIT = KIT_ROOT / "kit"
CATALOG = KIT / "catalog.json"
SETTINGS = KIT / "settings.json"
PRISTINE = KIT / ".pristine.zip"
ENV = KIT_ROOT / ".env"
ENV_EXAMPLE = KIT_ROOT / ".env.example"
IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"
HERMES_VERSION = "hermes-agent==0.18.2"
TOKEN_FILE_TYPES = {".py", ".ts", ".tsx", ".md", ".yaml", ".cjs", ".html", ".sh", ".command", ".json"}
SKIP_DIRS = {".venv", "node_modules", "dist", "__pycache__", ".git", "data", "logs", "documents"}

# Which Hermes tool groups belong to which agent/feature (groups for agents that are off are not given to the assistant).
TOOLSET_OWNER = {
    "calendar": ("executive_assistant", "calendar"), "gmail": ("executive_assistant", None),
    "mailbox": ("executive_assistant", None), "google_ads": ("ads_strategist", None),
    "website": ("ads_strategist", None), "social": ("social_media_manager", None),
    "social_review": ("social_media_manager", None), "real_estate": ("real_estate_analyst", None),
}
# Scheduled jobs Hermes runs (each script also checks settings itself and does nothing when its feature is off).
CRON_JOBS = [
    ("Jarvis morning briefing", "0 8 * * *", "morning_briefing.py"),
    ("Jarvis video drafts", "0 6 * * *", "daily_video.py"),
    ("Jarvis weekly summary", "0 18 * * 0", "weekly_summary.py"),
    ("Jarvis monthly owner reports", "0 10 1 * *", "monthly_owner_reports.py"),
    ("Jarvis weekly ads deep dive", "0 10 * * 5", "weekly_ads_deep_dive.py"),
    ("Jarvis market study", "30 16 * * 1-5", "market_study.py"),
    ("Jarvis property hunt", "30 6 * * *", "property_scan.py"),
]
# API keys: (env name, what it is, where to get it, needed by agent or None for everyone, secret?)
KEYS = [
    ("OPENAI_API_KEY", "OpenAI API key (the assistant's brain - required)", "platform.openai.com -> API keys", None, True),
    ("GMAIL_CREDENTIALS_PATH", "Full path of your Google OAuth 'Desktop app' JSON file (for Gmail)", "see the guide, step 'Connect Gmail'", "executive_assistant", False),
    ("SEATGEEK_CLIENT_ID", "SeatGeek client ID (cheap game tickets)", "seatgeek.com/account/develop (free)", "executive_assistant", True),
    ("TICKETMASTER_API_KEY", "Ticketmaster consumer key (ticket prices)", "developer.ticketmaster.com (free)", "executive_assistant", True),
    ("GOOGLE_ADS_DEVELOPER_TOKEN", "Google Ads developer token", "Google Ads -> Tools -> API Center", "ads_strategist", True),
    ("GOOGLE_ADS_CLIENT_ID", "Google Ads OAuth client ID", "Google Cloud Console -> Credentials", "ads_strategist", True),
    ("GOOGLE_ADS_CLIENT_SECRET", "Google Ads OAuth client secret", "Google Cloud Console -> Credentials", "ads_strategist", True),
    ("GOOGLE_ADS_REFRESH_TOKEN", "Google Ads refresh token", "see the guide (scripts/get_google_ads_refresh_token.py)", "ads_strategist", True),
    ("GOOGLE_ADS_LOGIN_CUSTOMER_ID", "Google Ads manager (MCC) account ID, digits only (optional)", "top of your Google Ads screen", "ads_strategist", False),
    ("GOOGLE_ADS_CUSTOMER_ID_MAIN", "Google Ads ID of your main account (digits only)", "top of your Google Ads screen", "ads_strategist", False),
    ("GOOGLE_ADS_CUSTOMER_ID_BRAND", "Google Ads ID of your second account (optional)", "top of your Google Ads screen", "ads_strategist", False),
    ("ZERNIO_API_KEY", "Zernio API key (posts videos to TikTok and YouTube)", "zernio.com -> API", "social_media_manager", True),
    ("YOUTUBE_API_KEY", "YouTube Data API key (free)", "console.cloud.google.com -> YouTube Data API v3", "social_media_manager", True),
    ("PEXELS_API_KEY", "Pexels API key (free stock footage)", "pexels.com/api", "social_media_manager", True),
    ("SKIP_TRACE_API_KEY", "Skip-tracing API key (owner lookups, paid)", "batchskiptracing.com", "real_estate_analyst", True),
]


# ---------------------------------------------------------------------------------------------------------------
def say(text: str = "") -> None:
    print(text, flush=True)


def heading(text: str) -> None:
    say()
    say("=" * 70)
    say(text.upper())
    say("=" * 70)


def ask(question: str, default: str = "", example: str = "", secret: bool = False) -> str:
    hint = f" (example: {example})" if example and not default else ""
    shown = ("[already saved - press Enter to keep]" if secret else f"[{default}]") if default else ""
    while True:
        try:
            ans = input(f"{question}{hint} {shown}\n> ").strip()
        except EOFError:
            ans = ""
        if ans:
            return ans
        return default


def yes(question: str, default: bool = True) -> bool:
    d = "Y/n" if default else "y/N"
    while True:
        try:
            ans = input(f"{question} ({d})\n> ").strip().lower()
        except EOFError:
            ans = ""
        if not ans:
            return default
        if ans in ("y", "yes"):
            return True
        if ans in ("n", "no"):
            return False
        say("Please type y for yes or n for no.")


def run(cmd: list, cwd: Path | None = None, env: dict | None = None, check: bool = True) -> int:
    say(f"  running: {' '.join(str(c) for c in cmd)}")
    r = subprocess.run([str(c) for c in cmd], cwd=str(cwd) if cwd else None, env=env)
    if check and r.returncode != 0:
        raise SystemExit(f"\nThat step failed (code {r.returncode}). Fix the message above, then run setup again - "
                         f"your answers are saved.")
    return r.returncode


def load_json(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return default


def hermes_home() -> Path:
    if os.environ.get("HERMES_HOME"):
        return Path(os.environ["HERMES_HOME"]).expanduser()
    if IS_WIN and os.environ.get("LOCALAPPDATA"):
        return Path(os.environ["LOCALAPPDATA"]) / "hermes"
    return Path.home() / ".hermes"


def venv_bin(name: str) -> Path:
    base = KIT_ROOT / ".venv" / ("Scripts" if IS_WIN else "bin")
    exe = base / (name + (".exe" if IS_WIN else ""))
    return exe


def guess_timezone() -> str:
    try:
        link = os.path.realpath("/etc/localtime")
        if "zoneinfo/" in link:
            return link.split("zoneinfo/", 1)[1]
    except Exception:
        pass
    return "America/New_York"


# ---------------------------------------------------------------------------------------------------------------
def check_computer() -> None:
    heading("Step 1 of 6 - checking this computer")
    v = sys.version_info
    if not ((3, 11) <= (v.major, v.minor) < (3, 14)):
        raise SystemExit(f"This needs Python 3.11, 3.12 or 3.13 (you have {v.major}.{v.minor}). Install it from "
                         f"python.org (the guide shows how), then run setup again.")
    say(f"  Python {v.major}.{v.minor}: OK")
    if not shutil.which("npm"):
        raise SystemExit("Node.js isn't installed (it runs the assistant's screens). Install the LTS version from "
                         "nodejs.org, then run setup again.")
    say("  Node.js: OK")
    office = any(Path(p).exists() for p in ("/Applications/LibreOffice.app", r"C:\Program Files\LibreOffice")) or shutil.which("soffice")
    say("  LibreOffice: " + ("OK" if office else "not found (optional - needed to turn Word files into PDFs; libreoffice.org)"))
    ts = shutil.which("tailscale") or Path("/Applications/Tailscale.app").exists()
    say("  Tailscale: " + ("OK" if ts else "not found (optional - only for using the assistant on your phone; tailscale.com)"))


def ask_about_you(s: dict) -> None:
    heading("Step 2 of 6 - about you")
    o = s.setdefault("owner", {})
    o["name"] = ask("Your first name (what the assistant calls you in writing)", o.get("name", ""), "Alex")
    o["full_name"] = ask("Your full name (used on cover letters and email replies)", o.get("full_name", "") or o["name"], "Alex Morgan")
    o["email"] = ask("Your email address (only used to label things for you)", o.get("email", ""), "alex@example.com")
    o["address_as"] = ask("How should the assistant address you out loud? (sir, ma'am, or your name)",
                          o.get("address_as", "sir"))
    a = s.setdefault("assistant", {})
    a["name"] = ask("What should the assistant be called?", a.get("name", "Jarvis"))
    say("  (Note: the wake word you say out loud stays \"Hey Jarvis\" - that's the built-in wake-word model.)")
    o["timezone"] = ask("Your time zone", o.get("timezone", "") or guess_timezone(), "America/Chicago")
    q = o.setdefault("quiet_hours", {"start": 22, "end": 9})
    try:
        q["start"] = int(ask("Quiet hours start (24-hour clock - no spoken alerts after this hour)", str(q.get("start", 22))))
        q["end"] = int(ask("Quiet hours end (no spoken alerts before this hour)", str(q.get("end", 9))))
    except ValueError:
        say("  Kept the quiet hours as 10pm to 9am.")
        o["quiet_hours"] = {"start": 22, "end": 9}


def ask_agents(s: dict, cat: dict) -> None:
    heading("Step 3 of 6 - choose your agents and features")
    say("For each agent: turn it on or off, then pick its features (yes/no), then add your details (optional -")
    say("press Enter to skip any question; you can come back any time by running setup again).")
    agents = s.setdefault("agents", {})
    for key, info in cat["agents"].items():
        cur = agents.get(key, {})
        say()
        say("-" * 70)
        say(f"{info['label']}")
        say(f"  {info['what']}")
        if info.get("needs"):
            say(f"  Needs: {', '.join(info['needs'])}")
        if info.get("always_on"):
            on = True
            say("  (always on)")
        else:
            on = yes(f"Turn on {info['label']}?", cur.get("enabled", True))
        entry = {"enabled": on, "features": dict(cur.get("features", {})), "personal": dict(cur.get("personal", {}))}
        if on:
            for fk, f in info.get("features", {}).items():
                entry["features"][fk] = yes(f"   - {f['label']}: {f['what']}", entry["features"].get(fk, f.get("default", True)))
            if info.get("personal"):
                say(f"  Your details for {info['label']} (Enter to skip):")
                for pk, p in info["personal"].items():
                    old = entry["personal"].get(pk, "")
                    if isinstance(old, list):
                        old = ", ".join(old)
                    ans = ask(f"   {p['label']}" + (f" - {p['help']}" if p.get("help") else ""), str(old or ""), p.get("example", ""))
                    if p.get("type") == "list":
                        entry["personal"][pk] = [x.strip() for x in ans.split(",") if x.strip()]
                    elif p.get("type") == "number":
                        try:
                            entry["personal"][pk] = float(ans) if "." in ans else int(ans)
                        except ValueError:
                            entry["personal"][pk] = ""
                    else:
                        entry["personal"][pk] = ans
        agents[key] = entry


def read_env(p: Path) -> dict:
    out = {}
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            m = re.match(r"\s*([A-Z0-9_]+)\s*=\s*(.*)$", line)
            if m:
                out[m.group(1)] = m.group(2).strip().strip('"').strip("'")
    return out


def write_env(p: Path, values: dict, template: Path | None = None) -> None:
    """Updates KEY=value lines in place (keeps comments and other lines); adds missing keys at the end."""
    lines = p.read_text(encoding="utf-8").splitlines() if p.exists() else (
        template.read_text(encoding="utf-8").splitlines() if template and template.exists() else [])
    done = set()
    for i, line in enumerate(lines):
        m = re.match(r"\s*([A-Z0-9_]+)\s*=", line)
        if m and m.group(1) in values:
            lines[i] = f"{m.group(1)}={values[m.group(1)]}"
            done.add(m.group(1))
    extra = [f"{k}={v}" for k, v in values.items() if k not in done]
    if extra:
        lines += ["", "# --- added by setup ---"] + extra
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    if not IS_WIN:
        os.chmod(p, 0o600)


def ask_keys(s: dict) -> dict:
    heading("Step 4 of 6 - your API keys")
    say("Keys are saved only on this computer (in the .env file inside the kit folder) and are never shared.")
    say("Press Enter to skip any you don't have yet - you can run setup again later to add them.")
    have = read_env(ENV) if ENV.exists() else {}
    new = {}
    for name, what, where, agent, secret in KEYS:
        if agent and not (s["agents"].get(agent, {}).get("enabled")):
            continue
        cur = have.get(name, "")
        say()
        val = ask(f"{what}\n  (get it at: {where})", cur, secret=secret)
        if val != cur:
            new[name] = val
    return new


# ---------------------------------------------------------------------------------------------------------------
def token_files() -> list[Path]:
    out = []
    for root, dirs, files in os.walk(KIT_ROOT):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
        for f in files:
            p = Path(root) / f
            if p.suffix in TOKEN_FILE_TYPES and p.parent != KIT and p.name not in ("package-lock.json",):
                out.append(p)
    return out


def personalize(s: dict) -> None:
    """Fills in the placeholders (__OWNER__, __ASSISTANT__ ...) in the code. The original placeholder versions are
    kept in kit/.pristine.zip, so running setup again with new names works."""
    files = token_files()
    if not PRISTINE.exists():
        with zipfile.ZipFile(PRISTINE, "w", zipfile.ZIP_DEFLATED) as z:
            for p in files:
                t = p.read_text(encoding="utf-8", errors="ignore")
                if "__OWNER__" in t or "__ASSISTANT" in t or "__KIT_ROOT__" in t or "__ADS_" in t or "__ADDRESS__" in t:
                    z.write(p, p.relative_to(KIT_ROOT).as_posix())
    with zipfile.ZipFile(PRISTINE) as z:
        names = z.namelist()
        for n in names:
            (KIT_ROOT / n).write_bytes(z.read(n))
    biz = {}
    for key, field in (("MAIN", "main_business"), ("BRAND", "brand_business")):
        raw = str(s["agents"].get("ads_strategist", {}).get("personal", {}).get(field, "") or "")
        biz[key] = (raw.replace(" — ", " - ").split(" - ")[0].strip() or ("MAIN ADS ACCOUNT" if key == "MAIN" else "SECOND ADS ACCOUNT")).upper()
    assistant = s["assistant"]["name"]
    values = {
        "__OWNER__": s["owner"]["name"] or "the owner",
        "__ASSISTANT_UPPER__": assistant.upper(),
        "__ASSISTANT__": assistant,
        "__ADDRESS__": s["owner"].get("address_as") or "sir",
        "__ADS_MAIN_UPPER__": biz["MAIN"],
        "__ADS_BRAND_UPPER__": biz["BRAND"],
        "__KIT_ROOT__": str(KIT_ROOT),
    }
    for n in names:
        p = KIT_ROOT / n
        t = p.read_text(encoding="utf-8")
        for k, v in values.items():
            t = t.replace(k, v)
        p.write_text(t, encoding="utf-8")
    say(f"  Personalized {len(names)} files.")


def install(s: dict) -> None:
    heading("Step 5 of 6 - installing (10-20 minutes the first time; needs internet)")
    if not venv_bin("python").exists():
        run([sys.executable, "-m", "venv", KIT_ROOT / ".venv"])
    py = venv_bin("python")
    run([py, "-m", "pip", "install", "-q", "--upgrade", "pip"])
    run([py, "-m", "pip", "install", "-q", "-e", f"{KIT_ROOT}[all]", HERMES_VERSION,
         "pymupdf", "pdf2docx", "pillow-heif", "playwright", "python-docx"], cwd=KIT_ROOT)
    # the "Hey Jarvis" wake word is optional - some computers/Python versions have no download for it
    if s["agents"].get("jarvis", {}).get("features", {}).get("voice", True):
        if run([py, "-m", "pip", "install", "-q", "openwakeword>=0.6"], check=False) != 0:
            say("  NOTE: the \"Hey Jarvis\" wake word couldn't be installed on this computer (often fixed by using "
                "Python 3.12). Everything else works - type to the assistant, or click the mic on the dashboard.")
    run([py, "-m", "playwright", "install", "chromium"], check=False)
    # the free Kokoro voice (about 330 MB); if it can't download, the assistant uses the Edge voice instead
    if s["agents"].get("jarvis", {}).get("features", {}).get("voice", True):
        kdir = KIT_ROOT / "models" / "kokoro"
        kdir.mkdir(parents=True, exist_ok=True)
        base = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
        for f in ("kokoro-v1.0.onnx", "voices-v1.0.bin"):
            if not (kdir / f).exists():
                say(f"  downloading the voice file {f} ...")
                try:
                    import urllib.request
                    urllib.request.urlretrieve(base + f, kdir / f)
                except Exception as e:
                    say(f"  couldn't download it ({e}) - the assistant will use the Edge voice instead.")
    npm = shutil.which("npm")
    run([npm, "install", "--no-fund", "--no-audit"], cwd=KIT_ROOT / "ui")


def setup_hermes(s: dict, cat: dict) -> None:
    heading("Step 6 of 6 - setting up the assistant's brain (Hermes) and its schedule")
    H = hermes_home()
    for d in ("scripts", "plugins", "logs"):
        (H / d).mkdir(parents=True, exist_ok=True)
    # personality
    off = [cat["agents"][k]["label"] for k, a in s["agents"].items() if k in cat["agents"] and not a.get("enabled")]
    soul = (KIT / "hermes" / "SOUL.template.md").read_text(encoding="utf-8")
    note = ("AGENTS TURNED OFF IN THIS COPY (setup): " + ", ".join(off) + ". They don't exist here: never hand work to "
            "them; answer yourself, or say plainly that this agent isn't set up and can be turned on by running setup again."
            ) if off else ""
    soul = soul.replace("__AGENTS_OFF__", note).replace("__OWNER__", s["owner"]["name"]).replace(
        "__ASSISTANT__", s["assistant"]["name"]).replace("__ADDRESS__", s["owner"].get("address_as") or "sir")
    if (H / "SOUL.md").exists() and not (H / "SOUL.md.before-setup").exists():
        shutil.copy2(H / "SOUL.md", H / "SOUL.md.before-setup")
    (H / "SOUL.md").write_text(soul, encoding="utf-8")
    # config: only the tool groups for agents that are on
    cfg = (KIT / "hermes" / "config.template.yaml").read_text(encoding="utf-8").splitlines()
    out, in_pt = [], False
    for line in cfg:
        if re.match(r"^platform_toolsets:", line):
            in_pt = True
        elif re.match(r"^\S", line):
            in_pt = False
        m = re.match(r"^\s+-\s+(\S+)\s*$", line)
        if in_pt and m and m.group(1) in TOOLSET_OWNER:
            ag, ft = TOOLSET_OWNER[m.group(1)]
            a = s["agents"].get(ag, {})
            if not a.get("enabled", True) or (ft and not a.get("features", {}).get(ft, True)):
                continue
        out.append(line)
    if (H / "config.yaml").exists() and not (H / "config.yaml.before-setup").exists():
        shutil.copy2(H / "config.yaml", H / "config.yaml.before-setup")
    (H / "config.yaml").write_text("\n".join(out) + "\n", encoding="utf-8")
    # keys Hermes needs + the shared server key the bridge uses to talk to it
    env = read_env(ENV)
    server_key = env.get("HERMES_API_SERVER_KEY") or secrets.token_urlsafe(24)
    write_env(ENV, {"HERMES_API_SERVER_KEY": server_key, "JARVIS_TIMEZONE": s["owner"].get("timezone", "America/New_York")},
              ENV_EXAMPLE)
    env = read_env(ENV)
    hv = {"API_SERVER_ENABLED": "true", "API_SERVER_KEY": server_key, "API_SERVER_HOST": "127.0.0.1",
          "API_SERVER_PORT": "8642", "JARVIS_HOME": str(KIT_ROOT)}
    for k in ("OPENAI_API_KEY", "GMAIL_CREDENTIALS_PATH", "GOOGLE_ADS_DEVELOPER_TOKEN", "GOOGLE_ADS_CLIENT_ID",
              "GOOGLE_ADS_CLIENT_SECRET", "GOOGLE_ADS_REFRESH_TOKEN", "GOOGLE_ADS_LOGIN_CUSTOMER_ID",
              "GOOGLE_ADS_CUSTOMER_ID_MAIN", "GOOGLE_ADS_CUSTOMER_ID_BRAND"):
        if env.get(k):
            hv[k] = env[k]
    write_env(H / ".env", hv)
    # the assistant's tools (a link back to this kit, so updates here are used right away)
    link = H / "plugins" / "jarvis"
    target = KIT_ROOT / "hermes-plugins" / "jarvis"
    if link.is_symlink() or link.exists():
        if link.is_symlink() or (IS_WIN and link.is_dir() and os.path.realpath(link) != str(link)):
            try:
                link.unlink()
            except OSError:
                os.rmdir(link)
        else:
            shutil.move(str(link), str(link) + ".before-setup")
    if IS_WIN:
        run(["cmd", "/c", "mklink", "/J", str(link), str(target)])
    else:
        link.symlink_to(target, target_is_directory=True)
    # scheduled-job scripts + the schedule itself
    for f in (KIT_ROOT / "scripts" / "hermes").glob("*.py"):
        shutil.copy2(f, H / "scripts" / f.name)
    hermes = venv_bin("hermes")
    if not hermes.exists():
        say("  Hermes isn't installed yet (choose Yes to 'Install everything' next time) - schedule not set up.")
        return
    henv = dict(os.environ, HERMES_HOME=str(H))
    existing = subprocess.run([str(hermes), "cron", "list"], capture_output=True, text=True, env=henv).stdout
    for name, when, script in CRON_JOBS:
        if name in existing:
            say(f"  already scheduled: {name}")
            continue
        run([hermes, "cron", "create", when, "--name", name, "--script", script, "--no-agent", "--deliver", "local"],
            env=henv, check=False)


def connect_gmail(s: dict) -> None:
    a = s["agents"].get("executive_assistant", {})
    if not a.get("enabled"):
        return
    if not read_env(ENV).get("GMAIL_CREDENTIALS_PATH"):
        say("\nGmail: skipped for now (no Google OAuth file yet). The guide's 'Connect Gmail' step shows how.")
        return
    if yes("\nConnect a Gmail account now? (a browser window opens; you sign in yourself)", True):
        name = ask("A short name for this inbox", "personal")
        run([venv_bin("python"), KIT_ROOT / "scripts" / "connect_gmail_account.py", name], cwd=KIT_ROOT, check=False)


def main() -> None:
    os.chdir(KIT_ROOT)
    say("JARVIS STARTER KIT - SETUP")
    say("Answer each question and press Enter. Press Enter on its own to keep the value shown in [brackets].")
    cat = load_json(CATALOG, None)
    if not cat:
        raise SystemExit("kit/catalog.json is missing - re-download the kit.")
    s = load_json(SETTINGS, {})
    if s:
        say("\nYou've run setup before - your earlier answers are shown as the defaults.")
    check_computer()
    ask_about_you(s)
    ask_agents(s, cat)
    SETTINGS.write_text(json.dumps(s, indent=2), encoding="utf-8")
    say(f"\nSaved your choices to {SETTINGS}")
    keys = ask_keys(s)
    write_env(ENV, keys, ENV_EXAMPLE) if keys or not ENV.exists() else None
    heading("Personalizing")
    personalize(s)
    if yes("\nInstall everything now? (choose No if you only changed agents, features or details and setup "
           "has installed before)", not venv_bin("hermes").exists()):
        install(s)
    setup_hermes(s, cat)
    connect_gmail(s)
    heading("All set")
    start = "Start (Windows).bat" if IS_WIN else "Start (Mac).command"
    say(f"Double-click \"{start}\" in the kit folder to start {s['assistant']['name']}.")
    say("Change anything later by running setup again. Your choices are in kit/settings.json.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        say("\nSetup stopped. Run it again any time - your saved answers are kept.")
