"""Take the presentation's screenshots from a running backend that holds only the synthetic samples.

    python scripts/screenshots.py [--url http://127.0.0.1:8010] [--out submission/source/img]
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import itertools
import json
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import httpx
import websockets

ROOT = Path(__file__).resolve().parents[1]
EDGE = Path(os.environ.get("PROGRAMFILES(X86)", "C:/Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe"
PORT = 9333


async def run(url: str, out: Path) -> None:
    jobs = httpx.get(f"{url}/api/v1/jobs", params={"limit": 100}).json()["items"]
    if any(j["data_origin"] != "SYNTHETIC_DEMO" for j in jobs):
        raise SystemExit("This backend holds recordings that are not synthetic. No screenshots were taken.")
    pick = {j["filename"]: j["job_id"] for j in jobs}
    shots = [  # name, recording, page
        ("overview", None, "Overview"), ("transcript", "S4101-00016-c0.wav", "Transcript"), ("structured", "S4101-00016-c0.wav", "Extracted Info"),
        ("rules", "S4101-00016-c0.wav", "Compliance Rules"), ("review", "D5001-00016-c1.wav", "Human Review"), ("timeline", "S4101-00016-c0.wav", "Evidence Timeline"),
        ("report", "S4101-00016-c0.wav", "Report Export"), ("status", None, "System Status"), ("audio", "S4101-00016-c0.wav", "Audio Analysis"),
    ]  # fmt: skip
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
        edge = subprocess.Popen([str(EDGE), "--headless=new", f"--remote-debugging-port={PORT}", f"--user-data-dir={profile}", "--no-first-run", "--disable-extensions", "--hide-scrollbars", "about:blank"])
        try:
            page = None
            for _ in range(40):
                try:
                    page = next(t for t in httpx.get(f"http://127.0.0.1:{PORT}/json").json() if t["type"] == "page")
                    break
                except (httpx.HTTPError, StopIteration):
                    await asyncio.sleep(0.25)
            assert page, "Edge did not start"
            async with websockets.connect(page["webSocketDebuggerUrl"], max_size=None) as ws:
                ids = itertools.count(1)

                async def call(method: str, **params: Any) -> Any:
                    n = next(ids)
                    await ws.send(json.dumps({"id": n, "method": method, "params": params}))
                    while (m := json.loads(await ws.recv())).get("id") != n:
                        pass
                    return m.get("result", m)

                async def js(code: str) -> Any:
                    return (await call("Runtime.evaluate", expression=code, awaitPromise=True, returnByValue=True)).get("result", {}).get("value")

                await call("Emulation.setDeviceMetricsOverride", width=1360, height=860, deviceScaleFactor=2, mobile=False)
                await call("Page.navigate", url=url)
                await asyncio.sleep(2.5)
                for name, recording, label in shots:
                    ok = await js(f"(() => {{ const b = [...document.querySelectorAll('nav button, nav a')].find(x => x.textContent.trim().startsWith('{label}')); b?.click(); return !!b }})()")
                    await asyncio.sleep(0.6)
                    if recording:
                        ok = ok and await js(f"""(() => {{ const s = [...document.querySelectorAll('select')].find(x => [...x.options].some(o => o.value === '{pick[recording]}'));
                            if (s) {{ Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set.call(s, '{pick[recording]}'); s.dispatchEvent(new Event('change', {{bubbles: true}})); }} return !!s }})()""")
                    await asyncio.sleep(2)
                    data = (await call("Page.captureScreenshot", format="png"))["data"]
                    (out / f"{name}.png").write_bytes(base64.b64decode(data))
                    print(name, "saved" if ok else "PAGE NOT FOUND")
                await call("Browser.close")
        finally:
            edge.terminate()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--url", default="http://127.0.0.1:8010")
    ap.add_argument("--out", type=Path, default=ROOT / "submission" / "source" / "img")
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    asyncio.run(run(a.url, a.out))
