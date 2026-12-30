"""Send the synthetic sample calls to a running backend and wait for the results.

    python scripts/seed_demo.py [--url http://127.0.0.1:8010]
"""

import argparse
import json
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import httpx

SAMPLES = Path(__file__).resolve().parents[1] / "samples"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--url", default="http://127.0.0.1:8010")
    api = httpx.Client(base_url=ap.parse_args().url + "/api/v1", timeout=60)
    try:
        api.get("/health").raise_for_status()
    except httpx.HTTPError:
        print("The backend is not running. Start it with: python -m backend", file=sys.stderr)
        return 1
    jobs: list[tuple[dict, list[str]]] = []
    for s in json.loads((SAMPLES / "samples.json").read_text("utf-8"))["scenarios"]:
        ids = []
        for call in s["calls"]:
            at = datetime.fromisoformat(s["starts_at"]) + timedelta(seconds=call["offset_s"])
            form = {"station_code": "DEMO", "recorded_at": at.isoformat(), "language_hint": "auto" if s["language"] == "te" else s["language"], "data_origin": "SYNTHETIC_DEMO"}
            with (SAMPLES / call["file"]).open("rb") as f:
                r = api.post("/recordings", files={"file": (call["file"], f)}, data=form)
            if r.status_code == 409:
                rec = r.json()["error"]["details"]["duplicate_of"]
            else:
                rec = r.raise_for_status().json()["recording_id"]
            ids.append(api.post("/jobs", json={"recording_id": rec}).raise_for_status().json()["job_id"])
        jobs.append((s, ids))
    print(f"{sum(len(i) for _, i in jobs)} recordings sent. Waiting for the analysis.")
    for _, ids in jobs:
        for j in ids:
            while api.get(f"/jobs/{j}").json()["status"] in ("queued", "processing"):
                time.sleep(0.5)
    for s, ids in jobs:
        found = [r.json() if (r := api.get(f"/jobs/{j}/analysis")).status_code == 200 else {"overall_verdict": "FAILED", "rule_evaluations": []} for j in ids]
        got = [a["overall_verdict"] for a in found]
        say = {"COMPLIANT": "compliant", "POTENTIAL_DEVIATION": "potential deviation", "REVIEW_REQUIRED": "review", "PROCESSING_FAILED": "failed", "FAILED": "failed"}
        print(f"{s['about']:<72} {', '.join(say[g] for g in dict.fromkeys(got))}")
        asked = next((r["question"]["prompt"] for a in found for r in a["rule_evaluations"] if r["requires_human_review"] and r.get("question")), None)
        if s["designed_outcome"] not in got:
            print(f"    The call was made as a {say[s['designed_outcome']]}. The machine is not sure enough and asks a person" + (f": {asked}" if asked else "."))
        if s.get("needs_coverage"):
            print("    A missing message counts only after somebody confirms that every call was supplied: Audio Analysis, 'Have all calls of a station been supplied?'")
    return 0


if __name__ == "__main__":
    sys.exit(main())
