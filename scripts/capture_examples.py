"""Save real answers of a running backend as contract examples. Load the synthetic samples first.

    python scripts/capture_examples.py [--url http://127.0.0.1:8010]
"""

import argparse
import json
import sys
from pathlib import Path

import httpx

OUT = Path(__file__).resolve().parents[1] / "contracts" / "example_responses"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--url", default="http://127.0.0.1:8010")
    api = httpx.Client(base_url=ap.parse_args().url + "/api/v1", timeout=60)
    jobs = api.get("/jobs", params={"limit": 100}).raise_for_status().json()["items"]
    if any(j["data_origin"] != "SYNTHETIC_DEMO" for j in jobs):
        print("This backend holds recordings that are not synthetic. Nothing was saved.", file=sys.stderr)
        return 1

    def first(verdict: str) -> str:
        return next(j["job_id"] for j in jobs if j["overall_verdict"] == verdict and j["status"] == "completed")

    wanted = {
        "dashboard_summary": "/dashboard/summary",
        "system_status": "/system/status",
        "rule_packs": "/rule-packs",
        "job_status": f"/jobs/{jobs[0]['job_id']}",
        "analysis_normal": f"/jobs/{first('COMPLIANT')}/analysis",
        "analysis_potential_deviation": f"/jobs/{first('POTENTIAL_DEVIATION')}/analysis",
        "analysis_review_required": f"/jobs/{first('REVIEW_REQUIRED')}/analysis",
        "error_not_found": "/jobs/JOB-unknown",
    }
    for name, path in wanted.items():
        (OUT / f"{name}.json").write_text(json.dumps(api.get(path).json(), ensure_ascii=False, indent=2) + "\n", "utf-8")
    print(f"{len(wanted)} examples saved in {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
