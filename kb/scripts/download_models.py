"""Download the pinned models into kb/models/ (run once per machine, from kb/):

    uv run python scripts/download_models.py

Each file is streamed to a .part file (resumed if a connection drops), checked against its
pinned SHA-256 and size, and only then renamed into place. A file already there with the right
hash is skipped. HTTPS only.
"""

from __future__ import annotations

import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.adapters.onnx.manifest import MODELS, ModelFile  # noqa: E402
from app.adapters.onnx.verify import sha256_of  # noqa: E402

MODELS_DIR = Path(__file__).resolve().parents[1] / "models"
CHUNK = 1 << 20
RETRIES = 5


def download(url: str, file: ModelFile, target: Path) -> None:
    if target.exists() and sha256_of(target) == file.sha256:
        print(f"ok (already there): {target.name}")
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_suffix(target.suffix + ".part")
    for attempt in range(1, RETRIES + 1):
        try:
            _fetch(url, part)
            break
        except httpx.TransportError as exc:
            print(f"connection dropped ({exc.__class__.__name__}), attempt {attempt}/{RETRIES}")
    else:
        raise SystemExit(f"gave up on {target.name}; run the script again to resume")
    if part.stat().st_size != file.size or sha256_of(part) != file.sha256:
        part.unlink()
        raise SystemExit(f"refused: {target.name} does not match its pinned hash")
    part.replace(target)
    print(f"ok: {target.name} ({file.size / 1e6:.0f} MB)")


def _fetch(url: str, part: Path) -> None:
    """Continue a .part file from where it stopped (HTTP Range), or start it again if the
    server sends the whole file. The finished file is hash-checked by the caller."""
    have = part.stat().st_size if part.exists() else 0
    headers = {"Range": f"bytes={have}-"} if have else {}
    timeout = httpx.Timeout(30.0, read=120.0)
    with httpx.stream("GET", url, headers=headers, follow_redirects=True,
                      timeout=timeout) as response:
        if response.status_code == 416:  # already complete
            return
        response.raise_for_status()
        if response.url.scheme != "https":
            raise SystemExit(f"refused: {url} redirected to a non-HTTPS address")
        mode = "ab" if response.status_code == 206 else "wb"
        with part.open(mode) as out:
            for block in response.iter_bytes(CHUNK):
                out.write(block)


def main() -> None:
    for model in MODELS:
        for file in (model.tokenizer, model.weights):
            download(model.url(file), file, model.local(MODELS_DIR, file))


if __name__ == "__main__":
    main()
