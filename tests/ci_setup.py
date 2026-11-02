"""Runs the setup wizard's question steps with sample answers (no typing) and personalizes the code.

Used by the automatic GitHub tests on fresh Mac and Windows machines. It checks the computer, answers every
question the way a new user pressing Enter would (plus a sample name), saves kit/settings.json and fills in the
name placeholders. It skips the steps that need real accounts or keys (installing the AI brain, Gmail sign-in).
"""
from __future__ import annotations

import builtins
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("kit_setup", ROOT / "kit" / "setup.py")
setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)

ANSWERS = {
    "Your first name": "Alex",
    "Your email address": "alex@example.com",
    "Your time zone": "America/New_York",
}


def fake_input(prompt: str = "") -> str:
    for start, answer in ANSWERS.items():
        if prompt.startswith(start):
            return answer
    return ""   # Enter: keep the default


builtins.input = fake_input

setup.check_computer()
s: dict = {}
cat = json.loads(setup.CATALOG.read_text(encoding="utf-8"))
setup.ask_about_you(s)
setup.ask_agents(s, cat)
setup.SETTINGS.write_text(json.dumps(s, indent=2), encoding="utf-8")
if not setup.ENV.exists():
    setup.write_env(setup.ENV, {}, setup.ENV_EXAMPLE)
setup.personalize(s)

problems = []
if s["owner"]["name"] != "Alex":
    problems.append("the owner's name wasn't saved")
on = [k for k, v in s["agents"].items() if v.get("enabled")]
if len(on) != len(cat["agents"]):
    problems.append(f"only {len(on)} of {len(cat['agents'])} agents turned on by default")
left = []
for p in setup.token_files():
    t = p.read_text(encoding="utf-8", errors="ignore")
    if any(("__" + w) in t for w in ("ASSISTANT", "OWNER__", "KIT_ROOT__")):   # spelled in parts so setup leaves this file alone
        left.append(p.relative_to(ROOT).as_posix())
if left:
    problems.append("placeholders not filled in: " + ", ".join(left[:10]))
if problems:
    print("FAILED: " + "; ".join(problems))
    sys.exit(1)
print(f"PASSED: setup answered all questions, turned on {len(on)} agents and personalized the code")
