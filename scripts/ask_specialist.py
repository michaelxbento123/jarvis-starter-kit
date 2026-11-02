#!/usr/bin/env python3
"""Talk to one of Jarvis's specialists straight from Terminal (handy for testing).

    .venv/bin/python scripts/ask_specialist.py market_analyst "How is NVDA doing this month?"
    .venv/bin/python scripts/ask_specialist.py real_estate_analyst "Fourplex, 1.2M, 150k rent, 55k expenses. Good buy?"

Specialists: ads_strategist, real_estate_analyst, executive_assistant,
research_analyst, market_analyst, social_media_manager
"""
import importlib.util, json, os, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dotenv import load_dotenv
load_dotenv(ROOT / ".env")
load_dotenv(__import__("shared.kit", fromlist=["x"]).hermes_home() / ".env")   # OPENAI_API_KEY lives here

spec = importlib.util.spec_from_file_location(
    "jarvis_plugin", ROOT / "hermes-plugins/jarvis/__init__.py",
    submodule_search_locations=[str(ROOT / "hermes-plugins/jarvis")])
mod = importlib.util.module_from_spec(spec); sys.modules["jarvis_plugin"] = mod
spec.loader.exec_module(mod)
S = sys.modules["jarvis_plugin.specialists"]

if len(sys.argv) < 3 or sys.argv[1] not in S.SPECIALISTS:
    sys.exit(__doc__)
print(f"Asking the {S.SPECIALISTS[sys.argv[1]].title}...\n")
r = S.run_specialist(sys.argv[1], " ".join(sys.argv[2:]))
print(r["answer"])
print(f"\n[{r['seconds']}s · tools: {', '.join(r['tools_used']) or 'none'}"
      + (f" · actions: {', '.join(r['actions_taken'])}" if r["actions_taken"] else "") + "]")
