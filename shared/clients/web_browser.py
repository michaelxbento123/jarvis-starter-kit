"""Full browser automation via the agent-browser CLI — distinct from
local_browser.py's fixed-URL "open a known dashboard" helper. This module
gives Jarvis real click/type/navigate control over a visible browser
window, for "look this up" / "go check X online" requests.

Deliberately NOT Hermes's own built-in "browser" toolset: that toolset
always launches Chromium headless — AGENT_BROWSER_HEADED isn't in its
subprocess env-passthrough allowlist (verified against the installed
hermes-agent 0.18.2 package: tools/browser_tool.py's
_BROWSER_PASSTHROUGH_KEYS only forwards cloud-provider API keys, so setting
the env var on the Hermes process never reaches the child). Since the user
wants to actually see the window, this wrapper shells out to agent-browser
directly and sets AGENT_BROWSER_HEADED itself.

Uses a single named isolated session ("jarvis") so the same visible window
persists across multiple tool calls within one conversation instead of a
fresh browser spawning per call. This is agent-browser's own isolated
profile, never the user's real Chrome (no --profile, no --auto-connect) —
Jarvis never touches the user's real cookies/logins.

Google blocks this even in headed mode — verified live, a direct
google.com/search request came back as Google's /sorry bot-check page
instead of results — so DuckDuckGo is the default search engine here.
"""
from __future__ import annotations

import os
import re
import subprocess
import time
import urllib.parse

SESSION_NAME = "jarvis"
_DEFAULT_TIMEOUT = 30
_OPEN_TIMEOUT = 45
# Jarvis's own Electron window process name, for refocus_jarvis() below —
# "Electron" in dev (npm run electron:dev); a packaged build would need
# this updated to its real app name.
JARVIS_APP_NAME = os.environ.get("JARVIS_APP_NAME", "Electron")
# Feeding a whole page's text to the local model is what actually made
# voice replies slow — verified live, a 9600-char read added a ~60-70s
# LLM call on top of an otherwise-fast turn, since unlike the repeated
# system prompt this content is new every time and can't hit the KV-cache.
# The answer to a quick spoken question is almost always in the first
# screenful of a search results/weather page, so a hard cap trades away
# thoroughness on deep/detailed pages for the snappy back-and-forth this
# is actually for. Raise via env if a specific query needs more.
MAX_READ_CHARS = int(os.environ.get("JARVIS_WEB_READ_MAX_CHARS", 1500))


class BrowserError(RuntimeError):
    pass


def _env() -> dict:
    env = os.environ.copy()
    env["AGENT_BROWSER_HEADED"] = "true"
    # Deliberately NOT passing --window-position/--window-size through
    # AGENT_BROWSER_ARGS: agent-browser splits that whole string on every
    # comma it finds (see its --help — "comma or newline separated"), and
    # a Chromium position/size value is itself comma-separated
    # ("1100,440"), so there's no way to join it in that survives the
    # split intact. It always shattered into bare positional tokens
    # (e.g. "440", "600") that got passed to Chrome as extra command-line
    # arguments — and a bare non-flag argument on Chrome's command line is
    # itself a URL to open, so Chrome dutifully opened a new tab for each
    # one. Chrome's URL parser accepts a lone decimal number as an
    # old-style 32-bit IP address, so "440" was silently opened as
    # "0.0.1.184" — a permanently broken, ERR_ADDRESS_UNREACHABLE tab that
    # then took over as the active tab, reported live as "whenever
    # opening a tab this always opens as well instead of what I want to
    # see". No corner-tucking for now; better a full/default-size window
    # than a bogus tab stealing focus every single time.
    return env


def refocus_jarvis() -> None:
    """Hands focus back to Jarvis's own window. Only called from close() —
    see its docstring. Best-effort: if osascript/System Events isn't
    available or the app isn't running under this exact name, just leave
    focus wherever it is rather than failing the turn."""
    try:
        subprocess.run(
            ["osascript", "-e", f'tell application "{JARVIS_APP_NAME}" to activate'],
            capture_output=True, timeout=5, check=False,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass


def _browser_pid() -> str | None:
    """PID of the actual agent-browser-launched Chrome window (not its
    renderer/gpu/utility helper subprocesses, and not the user's own,
    separate, regular Chrome — both are the same app bundle, so activating
    by app name is ambiguous and was verified live to risk raising the
    user's personal Chrome instead of Jarvis's automation instance).
    Identified by its own isolated --user-data-dir, which only the main
    browser process (not helpers) carries as a bare, non---type= arg set."""
    try:
        result = subprocess.run(
            ["pgrep", "-f", "-o", r"Google Chrome --remote-debugging-port.*agent-browser-chrome"],
            capture_output=True, text=True, timeout=5, check=False,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None
    pid = result.stdout.strip()
    return pid or None


def bring_browser_front() -> None:
    """Raises Jarvis's automation browser window over Jarvis itself. Called
    once, right after open_url/search — from then on nothing steals focus
    back (see refocus_jarvis) until the user closes the tab themselves or
    asks Jarvis to, so the browser stays in front while Jarvis speaks and
    for as long after as the user wants to keep looking at it. Targets the
    window by PID via System Events rather than `tell application "Google
    Chrome" to activate`, since the latter is ambiguous whenever the
    user's own separate Chrome is also open — verified live that PID
    targeting raises the correct window while app-name targeting would not
    reliably do so.

    Retries briefly: on the very first open of a session, this fires right
    after Chrome's process spawns, and "set frontmost" is a silent no-op
    if the window hasn't finished registering with the WindowServer yet —
    verified live (isolated before/after screenshot) that the identical
    osascript call succeeds instantly once the window already exists, so
    the failure mode is specifically a cold-start race, not a broken
    approach."""
    pid = _browser_pid()
    if not pid:
        return
    script = (
        f'tell application "System Events" to tell (first process whose unix id is {pid}) '
        f'to set frontmost to true'
    )
    for _ in range(5):
        try:
            subprocess.run(
                ["osascript", "-e", script],
                capture_output=True, timeout=5, check=False,
            )
        except (FileNotFoundError, subprocess.TimeoutExpired):
            return
        if _is_frontmost(pid):
            return
        time.sleep(0.3)


def _is_frontmost(pid: str) -> bool:
    try:
        result = subprocess.run(
            ["osascript", "-e",
             f'tell application "System Events" to get frontmost of (first process whose unix id is {pid})'],
            capture_output=True, text=True, timeout=5, check=False,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False
    return result.stdout.strip() == "true"


def _run(args: list[str], timeout: int = _DEFAULT_TIMEOUT) -> str:
    cmd = ["agent-browser", "--session", SESSION_NAME, *args]
    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout, env=_env(), check=False,
        )
    except FileNotFoundError as e:
        raise BrowserError("agent-browser CLI not found on PATH") from e
    except subprocess.TimeoutExpired as e:
        raise BrowserError(f"browser command timed out after {timeout}s") from e
    if result.returncode != 0:
        raise BrowserError((result.stderr or result.stdout or "unknown browser error").strip())
    return result.stdout.strip()


def open_url(url: str) -> str:
    global _click_failures
    result = _run(["open", url], timeout=_OPEN_TIMEOUT)
    _click_failures = 0
    bring_browser_front()
    return result


_MAX_SEARCHES = 3
# Only meant to bound one runaway turn's own site-hopping — but with no
# reset besides close(), and Jarvis routinely leaving the browser open
# across many separate, unrelated user requests (by design, so it stays
# visible rather than flashing open/closed constantly), the count was
# actually accumulating across an entire multi-hour session. Reported
# live: after a handful of unrelated searches earlier in the session, a
# genuinely new, unrelated request ("weather in Portugal") got an
# immediate, permanent "Too many searches this session" with zero
# searches of its own — even ~12 minutes after the last one. A short
# idle-based reset distinguishes "still retrying within one turn"
# (searches land seconds apart, confirmed live in every observed retry
# burst) from "a new request" (inherently longer — at least a full
# turn's worth of processing plus new voice capture) without needing any
# actual turn-boundary plumbing into this stateless module.
_SEARCH_COOLDOWN_RESET = 20.0
_search_count = 0
_last_search_at = 0.0


def search(query: str) -> str:
    """Search DuckDuckGo. Capped at _MAX_SEARCHES within one burst of
    activity (see _SEARCH_COOLDOWN_RESET above) — the click-failure
    breaker alone wasn't enough: verified live that once clicks got
    blocked, the model would just search again with reworded phrasing,
    quietly resetting the click breaker and starting a fresh round of
    site-hopping (reported live as "went through 5 separate tabs" —
    actually 5 different sites loaded one after another in the same
    reused tab/window, not literal tabs; several major news sites serve
    an ad/consent interstitial instead of the article on first load,
    verified live with a direct CNN fetch, so the model kept moving to
    the next source). This bounds the total number of sites visited in
    one burst, not just consecutive failures on one page."""
    global _click_failures, _search_count, _last_search_at
    now = time.monotonic()
    if now - _last_search_at > _SEARCH_COOLDOWN_RESET:
        _search_count = 0
    if _search_count >= _MAX_SEARCHES:
        raise BrowserError(
            "Too many searches this session. Stop searching — answer using "
            "whatever you already found, or tell the user you couldn't find it."
        )
    _search_count += 1
    _last_search_at = now
    url = f"https://duckduckgo.com/?q={urllib.parse.quote(query)}"
    result = _run(["open", url], timeout=_OPEN_TIMEOUT)
    _click_failures = 0
    bring_browser_front()
    return result


# DuckDuckGo's region-filter dropdown enumerates every country it
# supports (~70 of them) directly in the DOM even while visually
# collapsed, and agent-browser's plain-text "read" pulls that in
# regardless — verified live that on a real search this ate ~900 of the
# 1500-char MAX_READ_CHARS budget on country names alone ("Argentina
# Australia Austria Belgium ... Vietnam"), truncating before any actual
# result reached the model. Reported live as Jarvis flatly saying it
# couldn't retrieve headlines despite the page (screenshotted by the
# user) clearly showing real results. Stripped before truncating rather
# than just raising the cap, since raising the cap enough to reliably
# survive ~900 chars of unrelated noise would cost real latency on every
# read for content nobody ever wants.
_DDG_REGION_NOISE = re.compile(r"All regions\n\nAll regions\n\n.*?(?=Safe search:)", re.DOTALL)


# Bot-check interstitials (Reuters's own, Cloudflare's, etc.) — verified
# live that a Reuters "Verification Required" page reads back as an
# empty string, not the visible challenge text, since that content lives
# outside whatever agent-browser's plain-text read actually traverses
# (likely a cross-origin/shadow-DOM widget). An empty or near-empty read
# is ambiguous to the model — indistinguishable from "the tool glitched,
# maybe retry" — so it wastes a jarvis_web_links call figuring that out
# (observed live). Naming it explicitly turns a dead end into an
# immediate, unambiguous "stop, try a different source."
_BOT_CHECK_MARKERS = ("verification required", "checking your browser", "captcha", "are you a human", "access denied", "just a moment")
_BLOCKED_MSG = (
    "(This page has no readable content — it's likely blocking automated "
    "access. Don't retry it; use a different source or what you already have.)"
)


def read_page() -> str:
    text = _run(["read"], timeout=_DEFAULT_TIMEOUT)
    text = _DDG_REGION_NOISE.sub("", text)
    stripped = text.strip()
    if len(stripped) < 30 or any(m in stripped.lower() for m in _BOT_CHECK_MARKERS):
        return _BLOCKED_MSG
    if len(text) > MAX_READ_CHARS:
        text = text[:MAX_READ_CHARS] + " …(truncated)"
    return text


_LINK_LINE = re.compile(r'link "([^"]+)" \[ref=(e\d+)\]')
# Cheap fix for a real, observed failure mode: without this, the model's
# only way to click something is to guess visible text or a CSS selector
# against a page it's only ever seen as plain text (read_page) — verified
# live that this reliably fails ("Element not found") and burns a wasted
# API round-trip each time, which is exactly the kind of retry loop this
# tool exists to short-circuit. agent-browser's own accessibility
# snapshot already assigns every element a stable ref (e.g. [ref=e79])
# that click can target exactly, so surfacing those refs alongside their
# link text turns "guess and fail" into "read and click correctly".
# High enough that real results aren't crowded out by a search engine's
# own nav chrome (DuckDuckGo alone puts ~9 nav links — "Images", "News",
# "Maps", etc — ahead of the first actual result, confirmed live) without
# a site-specific stoplist that would just break on the next site.
MAX_LINKS = 25


def list_links() -> str:
    raw = _run(["snapshot", "-i"], timeout=_DEFAULT_TIMEOUT)
    seen: set[str] = set()
    lines: list[str] = []
    for text, ref in _LINK_LINE.findall(raw):
        text = text.strip()
        if len(text) < 3 or ref in seen:
            continue
        seen.add(ref)
        if len(text) > 80:
            text = text[:80] + "…"
        lines.append(f'@{ref}: {text}')
        if len(lines) >= MAX_LINKS:
            break
    return "\n".join(lines) if lines else "(no links found on this page)"


_CLICK_TIMEOUT = 8
_MAX_CLICK_FAILURES = 2
_click_failures = 0


def click(selector: str) -> str:
    """Click an element. Capped at _MAX_CLICK_FAILURES consecutive failures
    per page (reset by open_url/search, i.e. per navigation) — verified
    live that a stuck click can silently eat the full default 30s timeout
    waiting for an obscured/covered element to become clickable, and that
    the model will keep trying different refs on the same broken page
    rather than stopping on its own even when told to in the system
    prompt (18 API calls, 76s real time, on one query). This is a hard
    backstop, not a suggestion: once tripped, click() refuses to even
    attempt agent-browser and returns immediately, forcing the turn to
    either answer with what it already has or give up cleanly instead of
    grinding through more multi-second failures."""
    global _click_failures
    if _click_failures >= _MAX_CLICK_FAILURES:
        raise BrowserError(
            "Too many failed clicks on this page. Stop trying to click — "
            "answer using whatever jarvis_web_read already showed, or tell "
            "the user you couldn't find it. Do not search again for this."
        )
    try:
        result = _run(["click", selector], timeout=_CLICK_TIMEOUT)
    except BrowserError:
        _click_failures += 1
        raise
    _click_failures = 0
    return result


def type_text(selector: str, text: str) -> str:
    return _run(["fill", selector, text])


def press_key(key: str) -> str:
    return _run(["press", key])


def close() -> str:
    global _click_failures, _search_count
    result = _run(["close"], timeout=15)
    _click_failures = 0
    _search_count = 0
    # Nothing left on screen worth looking at once it's closed — bring
    # Jarvis back to front rather than leaving focus wherever the now-gone
    # browser window was.
    refocus_jarvis()
    return result
