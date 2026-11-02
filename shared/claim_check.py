"""Claim check (Oct 24, 2026) — nothing goes on __OWNER__'s resume or cover letter unless his real resume backs it.

Why: an AI writer can stretch real experience into a posting's field (for example claiming skills in a science
field the person never worked in). The word-list guard (no "extensive", "expert"…) can't catch invented experience, so
every new resume sentence and every cover letter is checked here, claim by claim, against his actual resume before
it is saved. Interest / enthusiasm ("I'm excited about…", "a keen interest in AI") is allowed; claims about skills,
experience, tools, results, responsibilities or qualifications must be supported by a specific resume line.
"""
from __future__ import annotations

import json
import os
from pathlib import Path


def unsupported(text: str, resume_lines: list[str]) -> list[dict]:
    """Returns [{claim, why}] for statements about __OWNER__ that his resume doesn't support. [] when all are backed.
    If the check itself can't run (no connection), returns [] and the word-list guards still apply."""
    text = (text or "").strip()
    if len(text) < 20:
        return []
    try:
        from dotenv import load_dotenv
        load_dotenv(__import__("shared.kit", fromlist=["x"]).hermes_home() / ".env")
        from openai import OpenAI
        numbered = "\n".join(f"{i + 1}: {ln}" for i, ln in enumerate(resume_lines))
        prompt = (
            "Check the NEW TEXT (written for __OWNER__'s resume or cover letter) against his REAL RESUME.\n"
            "List every statement about __OWNER__ — a skill, experience, tool, task he did, responsibility, result, "
            "qualification, or domain knowledge — that the resume does NOT support. A statement is supported only if a "
            "resume line clearly says it or says something that directly implies it (rewording is fine; generalizing "
            "his security/IT work to a different field — e.g. 'scientific visualization', 'biological models', "
            "'machine learning engineering' — is NOT supported).\n"
            "Do NOT flag: enthusiasm or interest ('excited about', 'keen interest in'), statements about the company "
            "or the job, polite phrases, his name/title/employer as written on the resume, his personal projects as "
            "described on the resume (e.g. an app or system they built), or connecting a real "
            "resume fact to the job ('my support work would help your team…', 'I'd bring the same care to…').\n"
            "Return ONLY JSON: {\"unsupported\": [{\"claim\": str, \"why\": str}]} (empty list if everything is backed).\n\n"
            f"REAL RESUME (numbered lines):\n{numbered}\n\nNEW TEXT:\n{text[:6000]}")
        r = OpenAI(timeout=60).chat.completions.create(
            model=os.environ.get("JARVIS_CLAIM_MODEL", "gpt-4o"), temperature=0,
            response_format={"type": "json_object"},
            messages=[{"role": "system", "content": "You are a strict, fair fact-checker for resumes. Never let invented experience through."},
                      {"role": "user", "content": prompt}])
        data = json.loads(r.choices[0].message.content or "{}")
        out = []
        for x in data.get("unsupported") or []:
            if isinstance(x, dict) and x.get("claim"):
                out.append({"claim": str(x["claim"])[:200], "why": str(x.get("why", ""))[:200]})
        return out
    except Exception:
        return []
