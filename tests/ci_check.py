"""Starts the assistant's background service (the bridge) and checks it answers, then (optionally) runs the
phone check against the dashboard it serves. Works the same on Mac and Windows.

    python tests/ci_check.py            # service checks only
    python tests/ci_check.py --phone    # also open the dashboard as an iPhone would (needs Playwright)
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PORT = 8765
BASE = f"http://127.0.0.1:{PORT}"


def get(path: str) -> tuple[int, bytes]:
    try:
        with urllib.request.urlopen(BASE + path, timeout=20) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, b""


def main() -> int:
    (ROOT / "logs").mkdir(exist_ok=True)
    log = open(ROOT / "logs" / "ci_bridge.log", "w")
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "bridge.jarvis_bridge.app:app",
                             "--host", "127.0.0.1", "--port", str(PORT)], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
    problems: list[str] = []
    try:
        up = False
        for _ in range(90):
            if proc.poll() is not None:
                break
            try:
                if get("/health")[0] == 200:
                    up = True
                    break
            except Exception:
                pass
            time.sleep(1)
        if not up:
            problems.append("the service didn't start")
        else:
            print("OK  service is running (/health)")
            code, body = get("/api/agents")
            try:
                data = json.loads(body or b"null")
            except ValueError:
                data = None
            agents = data.get("agents") if isinstance(data, dict) else data
            if code != 200 or not isinstance(agents, list) or not agents:
                problems.append(f"/api/agents answered {code} without a list of agents")
            else:
                print(f"OK  {len(agents)} agents reported (/api/agents)")
            code, _ = get("/app/")
            if code != 200:
                problems.append(f"the phone dashboard (/app/) answered {code}")
            else:
                print("OK  phone dashboard is served (/app/)")
            if "--phone" in sys.argv and not problems:
                env = dict(os.environ, JARVIS_URL=BASE + "/app/", SHOT=str(ROOT / "logs" / "phone.png"))
                r = subprocess.run(["node", "phone_check.mjs"], cwd=ROOT / "tests", env=env)
                if r.returncode != 0:
                    problems.append("the phone check failed")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
        log.close()
    if problems:
        print("FAILED: " + "; ".join(problems))
        print("---- last lines of the service log ----")
        print("\n".join((ROOT / "logs" / "ci_bridge.log").read_text(errors="ignore").splitlines()[-40:]))
        return 1
    print("PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
