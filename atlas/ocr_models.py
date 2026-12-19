"""Pinned local Tesseract language data (`eng.traineddata`, Apache-2.0) for LiteParse CPU OCR.

Downloaded once on demand into `paths.local_models_dir() / "tessdata"` outside the disposable
`file_parse` subprocess (which runs offline with no network access). Fails open to `None` when
offline so callers fall back cleanly to vision reading.
"""

import hashlib
import logging
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

import httpx

from atlas import file_locks, paths

logger = logging.getLogger(__name__)

_ENV_TESSDATA = "ATLAS_OCR_TESSDATA"
_CHUNK_BYTES = 256 * 1024
_DOWNLOAD_TIMEOUT_S = 120.0


@dataclass(frozen=True)
class PinnedTessdata:
    """One pinned Tesseract language model verified by exact size and SHA-256."""

    filename: str
    url: str
    size: int
    sha256: str


ENG_TRAINEDDATA = PinnedTessdata(
    filename="eng.traineddata",
    url="https://github.com/tesseract-ocr/tessdata_best/raw/main/eng.traineddata",
    size=15_400_601,
    sha256="8280aed0782fe27257a68ea10fe7ef324ca0f8d85bd2fd145d1c2b560bcb66ba",
)


def _network() -> httpx.Client:
    return httpx.Client(follow_redirects=True, timeout=_DOWNLOAD_TIMEOUT_S)


def tessdata_dir() -> Path:
    """Default cache folder for local Tesseract OCR models."""
    return paths.local_models_dir() / "tessdata"


def local_tessdata_dir() -> Path | None:
    """Return a ready local tessdata directory without touching the network, or None."""
    override = os.environ.get(_ENV_TESSDATA)
    if override is not None:
        cleaned = override.strip()
        if cleaned.lower() in {"", "0", "off", "false", "none"}:
            return None
        folder = Path(cleaned)
        return folder if (folder / ENG_TRAINEDDATA.filename).is_file() else None
    folder = tessdata_dir()
    if (folder / ENG_TRAINEDDATA.filename).is_file():
        return folder
    return None


def _verify_file(path: Path, pinned: PinnedTessdata) -> bool:
    if path.stat().st_size != pinned.size:
        return False
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK_BYTES):
            digest.update(chunk)
    return digest.hexdigest() == pinned.sha256


def ensure_tessdata(*, client: httpx.Client | None = None) -> Path | None:
    """Return a local tessdata folder, downloading pinned `eng.traineddata` once if absent.

    Returns `None` if disabled via `ATLAS_OCR_TESSDATA=off` or if downloading fails (offline),
    allowing callers to fall back to vision reading without raising.
    """
    override = os.environ.get(_ENV_TESSDATA)
    if override is not None:
        return local_tessdata_dir()
    ready = local_tessdata_dir()
    if ready is not None:
        return ready

    folder = tessdata_dir()
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError:
        return None
    target = folder / ENG_TRAINEDDATA.filename
    with file_locks.held(folder / "install.lock"):
        if target.is_file():
            return folder
        return _download_pinned(folder, target, client=client)


def _download_pinned(folder: Path, target: Path, *, client: httpx.Client | None) -> Path | None:
    http = client or _network()
    owns_client = client is None
    try:
        with tempfile.NamedTemporaryFile(dir=folder, prefix=".eng-", delete=False) as tmp:
            tmp_path = Path(tmp.name)
            try:
                with http.stream("GET", ENG_TRAINEDDATA.url) as response:
                    response.raise_for_status()
                    for chunk in response.iter_bytes(_CHUNK_BYTES):
                        tmp.write(chunk)
                tmp.flush()
                if not _verify_file(tmp_path, ENG_TRAINEDDATA):
                    logger.warning(
                        "Downloaded %s failed size/SHA-256 check", ENG_TRAINEDDATA.filename
                    )
                    tmp_path.unlink(missing_ok=True)
                    return None
                os.replace(tmp_path, target)
            except (httpx.HTTPError, OSError) as exc:
                logger.info("Local OCR model unavailable (falling back to vision): %s", exc)
                tmp_path.unlink(missing_ok=True)
                return None
    finally:
        if owns_client:
            http.close()
    return folder
