"""Download the models listed in models.json (resumable-by-file, hash-pinned, parallel).

    python scripts/fetch_models.py --role product            # what the pipeline needs
    python scripts/fetch_models.py --role product datagen     # plus synthetic-audio voices
    python scripts/fetch_models.py --write-lock               # (maintainer) record hashes

Hashes are checked against models.lock.json when an entry exists; a mismatch deletes the
file and fails loudly instead of running an unverified model.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import tarfile
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOCK = HERE / "models.lock.json"


def models_dir() -> Path:
    default = Path.home() / ".railsakshya" / "models"
    return Path(os.environ.get("RAILSAKSHYA_MODELS_DIR", default))


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def unpack(archive: Path, dest: Path) -> None:
    """Extract, refusing members that would escape dest, and flatten a single top folder."""
    tmp = dest / "_x"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir()
    root = tmp.resolve()
    if archive.suffix == ".zip":
        with zipfile.ZipFile(archive) as z:
            for n in z.namelist():
                if not (tmp / n).resolve().is_relative_to(root):
                    raise ValueError(f"unsafe path in archive: {n}")
            z.extractall(tmp)
    else:
        with tarfile.open(archive) as t:
            t.extractall(tmp, filter="data")
    top = list(tmp.iterdir())
    src = top[0] if len(top) == 1 and top[0].is_dir() else tmp
    for item in src.iterdir():
        shutil.move(str(item), dest / item.name)
    shutil.rmtree(tmp)


def fetch(model: dict, lock: dict[str, str]) -> tuple[str, dict[str, str]]:
    d = models_dir() / model["id"]
    d.mkdir(parents=True, exist_ok=True)
    done = d / ".complete"
    hashes: dict[str, str] = json.loads(done.read_text()) if done.exists() else {}
    if hashes:
        return f"{model['id']}: present", hashes
    for f in model["files"]:
        key, out = f"{model['id']}/{f['as']}", d / f["as"]
        part = out.with_suffix(out.suffix + ".part")
        with urllib.request.urlopen(f["url"], timeout=60) as r, part.open("wb") as w:
            shutil.copyfileobj(r, w, 1 << 20)
        hashes[key] = sha256(part)
        if key in lock and lock[key] != hashes[key]:
            part.unlink()
            raise RuntimeError(f"hash mismatch for {key}: refusing to use it")
        part.replace(out)
        if f.get("unpack"):
            unpack(out, d)
            out.unlink()
    done.write_text(json.dumps(hashes))
    size = sum(p.stat().st_size for p in d.rglob("*") if p.is_file()) / 1e6
    return f"{model['id']}: downloaded ({size:.0f} MB, {model['licence']})", hashes


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--role", nargs="+", default=["product"], choices=["product", "baseline", "datagen"])
    ap.add_argument("--write-lock", action="store_true")
    a = ap.parse_args()
    wanted = [m for m in json.loads((HERE / "models.json").read_text("utf-8"))["models"] if m["role"] in a.role]
    lock = json.loads(LOCK.read_text()) if LOCK.exists() else {}
    failed = False
    with ThreadPoolExecutor(4) as ex:
        futures = {m["id"]: ex.submit(fetch, m, lock) for m in wanted}
        for mid, fut in futures.items():
            try:
                msg, hashes = fut.result()
                lock.update(hashes)
                print(msg, flush=True)
            except Exception as e:  # report every model, then exit non-zero
                failed = True
                print(f"{mid}: FAILED {type(e).__name__}: {e}", flush=True)
    if a.write_lock and not failed:
        LOCK.write_text(json.dumps(dict(sorted(lock.items())), indent=1) + "\n")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
