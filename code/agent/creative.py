"""VLM creative inspection and the cached creative catalog.

The catalog (code/artifacts/creative_catalog.json) is keyed by the ``ads.media_path`` string.
A media_path may list several files separated by newlines (carousels); each file gets its own
record under ``items``. ``get_creative`` / ``describe_ad`` read the catalog without any LLM call.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sqlite3
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .config import CODE_DIR, REPO_ROOT
from .llm import LLMClient, LLMConfigError, LLMError

CATALOG_PATH = CODE_DIR / "artifacts" / "creative_catalog.json"
DATASET_DIR = REPO_ROOT / "dataset"
CATALOG_VERSION = 1
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
VIDEO_EXT = {".mp4", ".mov", ".webm", ".m4v"}
MAX_FRAMES = 60
MAX_IMAGE_SIDE = 2000

IMAGE_SYSTEM = (
    "You are a meticulous ad-creative analyst. Describe only what is visible. Transcribe all on-image "
    "text verbatim, preserving spelling, casing and punctuation. Never guess a price or offer that is not shown."
)
IMAGE_USER = (
    "Inspect this ad image. Return JSON with keys: scene (string), people (list of strings: who, number, "
    "what they do), objects (list of strings), background (string), on_image_text (list of verbatim "
    "strings), product (string: what product/service is shown), offer_price (string or null: any "
    "offer/discount/price shown), cta_text (string or null: button/CTA text shown), brand_marks (list of "
    "strings: logos/brand names), item_count (object mapping each key product item to the exact count "
    "visible, e.g. {\"cups\": 2}), notes (string)."
)
IMAGE_SCHEMA_KEYS = [
    "scene", "people", "objects", "background", "on_image_text", "product", "offer_price", "cta_text",
    "brand_marks", "item_count",
]

VIDEO_SYSTEM = (
    "You are a meticulous ad-video analyst. Use timestamps in mm:ss measured from the START of the original "
    "video (0:00 = first frame). Transcribe on-screen text verbatim. Never invent content."
)
VIDEO_USER = (
    "Inspect this ad video (duration about {duration:.1f} seconds). Return JSON with keys: duration_s "
    "(number), shots (list of {{start: 'mm:ss', end: 'mm:ss', description}} covering the whole video), "
    "on_screen_text (list of {{time: 'mm:ss', text}} verbatim), product_first_appears (mm:ss or null), "
    "demo_first_appears (mm:ss or null: first time the product is shown in use/demonstrated), "
    "app_first_appears (mm:ss or null: first time an app/UI screen is shown), audio_gist (string: "
    "voiceover/music/sound summary), opening_scene (string: what happens in the first 3 seconds), "
    "cta_moment ({{time: 'mm:ss', text}} or null), brands (list of strings)."
)
VIDEO_KEYS = [
    "duration_s", "shots", "on_screen_text", "product_first_appears", "demo_first_appears",
    "app_first_appears", "audio_gist", "opening_scene", "cta_moment",
]
FRAMES_NOTE = (
    "\n\nYou are given {n} still frames sampled from the video, one every {step:g} s. Frame timestamps: {ts}. "
    "Audio is not available, so set audio_gist to 'unavailable (frames only)'. Infer shot boundaries from the frames."
)


def _schema(keys: list[str]) -> dict:
    return {"type": "object", "required": keys}


# --------------------------------------------------------------------------- media helpers


def split_media_paths(media_path: str | None) -> list[str]:
    return [p.strip() for p in re.split(r"[\r\n]+", media_path or "") if p.strip()]


def media_kind(path: str) -> str:
    ext = Path(path).suffix.lower()
    return "video" if ext in VIDEO_EXT else "image" if ext in IMAGE_EXT else "unknown"


def fmt_ts(seconds: float) -> str:
    s = int(round(seconds))
    return f"{s // 60:02d}:{s % 60:02d}"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _ffmpeg() -> str:
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def probe_duration(path: Path) -> float:
    """Duration in seconds via the bundled ffmpeg (ffprobe-like; parses `ffmpeg -i`)."""
    proc = subprocess.run([_ffmpeg(), "-hide_banner", "-i", str(path)], capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", proc.stderr)
    if not m:
        raise LLMError(f"could not read duration of {path.name}")
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


def extract_frames(path: Path, max_frames: int = MAX_FRAMES, width: int = 640) -> tuple[list[tuple[float, bytes]], float]:
    """One JPEG frame per second (adaptive step for long videos). Returns ([(t_seconds, jpeg)], step)."""
    duration = probe_duration(path)
    step = max(1.0, math.ceil(duration / max_frames)) if duration > max_frames else 1.0
    with tempfile.TemporaryDirectory() as tmp:
        pattern = os.path.join(tmp, "f_%04d.jpg")
        cmd = [_ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-i", str(path),
               "-vf", f"fps=1/{step:g},scale={width}:-2", "-q:v", "4", pattern]
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        files = sorted(Path(tmp).glob("f_*.jpg"))
        if not files:
            raise LLMError(f"frame extraction failed for {path.name}: {proc.stderr[-300:]}")
        frames = [(i * step, f.read_bytes()) for i, f in enumerate(files)]
    return frames, step


def _image_bytes(path: Path) -> tuple[bytes, str]:
    from PIL import Image

    raw = path.read_bytes()
    mime = {".png": "image/png", ".webp": "image/webp", ".gif": "image/gif"}.get(path.suffix.lower(), "image/jpeg")
    try:
        with Image.open(path) as im:
            if max(im.size) > MAX_IMAGE_SIDE:
                import io

                im = im.convert("RGB")
                im.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE))
                buf = io.BytesIO()
                im.save(buf, "JPEG", quality=90)
                return buf.getvalue(), "image/jpeg"
    except OSError:
        pass
    return raw, mime


# --------------------------------------------------------------------------- inspection


def inspect_image(client: LLMClient, path: Path, brand: str = "") -> dict:
    data, mime = _image_bytes(path)
    user = IMAGE_USER + (f"\nAdvertiser: {brand}." if brand else "")
    result, meta = client.complete_json("creative_image", IMAGE_SYSTEM, user, schema=_schema(IMAGE_SCHEMA_KEYS),
                                        images=[(data, mime)], max_output_tokens=3000)
    return {"description": result, "source": "gemini_image", "model": meta["model"]}


def inspect_video(client: LLMClient, path: Path, brand: str = "") -> dict:
    duration = probe_duration(path)
    user = VIDEO_USER.format(duration=duration) + (f"\nAdvertiser: {brand}." if brand else "")
    try:
        result, meta = client.complete_json("creative_video", VIDEO_SYSTEM, user, schema=_schema(VIDEO_KEYS),
                                            video_path=path, max_output_tokens=6000)
        source = "gemini_video"
    except LLMConfigError:
        raise
    except LLMError:
        frames, step = extract_frames(path)
        ts = ", ".join(f"#{i + 1}={fmt_ts(t)}" for i, (t, _) in enumerate(frames))
        user_f = user + FRAMES_NOTE.format(n=len(frames), step=step, ts=ts)
        result, meta = client.complete_json("creative_video_frames", VIDEO_SYSTEM, user_f,
                                            schema=_schema(VIDEO_KEYS),
                                            images=[(b, "image/jpeg") for _, b in frames], max_output_tokens=6000)
        source = "frames_fallback"
    if isinstance(result, dict):
        result["duration_s"] = round(duration, 2)  # trust the container duration over the model's guess
    return {"description": result, "source": source, "model": meta["model"], "duration_s": round(duration, 2)}


# --------------------------------------------------------------------------- catalog I/O

_LOAD_CACHE: dict[str, tuple[float, dict]] = {}


def load_catalog(path: Path | str | None = None) -> dict:
    p = Path(path) if path else CATALOG_PATH
    if not p.is_file():
        return {"version": CATALOG_VERSION, "entries": {}}
    key = str(p)
    mtime = p.stat().st_mtime
    if key in _LOAD_CACHE and _LOAD_CACHE[key][0] == mtime:
        return _LOAD_CACHE[key][1]
    cat = json.loads(p.read_text(encoding="utf-8"))
    _LOAD_CACHE[key] = (mtime, cat)
    return cat


def save_catalog(catalog: dict, path: Path | str | None = None) -> None:
    p = Path(path) if path else CATALOG_PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(catalog, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8",
                   newline="\n")
    # Cloud-sync clients (e.g. OneDrive) can briefly lock the target on Windows; retry the rename.
    for attempt in range(10):
        try:
            os.replace(tmp, p)
            break
        except PermissionError:
            if attempt == 9:
                raise
            time.sleep(0.5 * (attempt + 1))
    _LOAD_CACHE.pop(str(p), None)


def get_creative(media_path: str | None, catalog_path: Path | str | None = None) -> dict | None:
    """Catalog entry for an ads.media_path value (no LLM call), or None if not inspected."""
    if not media_path:
        return None
    return load_catalog(catalog_path).get("entries", {}).get(media_path)


def describe_ad(ad_row: Mapping[str, Any] | sqlite3.Row, catalog_path: Path | str | None = None) -> dict:
    """Ad copy/CTA plus its catalogued creative description, with no LLM call."""
    row = dict(ad_row)
    entry = get_creative(row.get("media_path"), catalog_path)
    return {
        "ad_id": row.get("ad_id"),
        "brand": row.get("brand"),
        "ad_copy": row.get("ad_copy"),
        "cta": row.get("cta"),
        "media_path": row.get("media_path"),
        "creative": entry,
    }


# --------------------------------------------------------------------------- catalog build


def list_media_paths(db_path: Path) -> list[tuple[str, str]]:
    """Distinct (media_path, brand) pairs from ads.sqlite, skipping empty paths."""
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        rows = con.execute("SELECT DISTINCT media_path, brand FROM ads WHERE media_path <> '' ORDER BY media_path").fetchall()
    finally:
        con.close()
    seen: dict[str, str] = {}
    for mp, brand in rows:
        seen.setdefault(mp, brand)
    return list(seen.items())


def build_catalog(
    client: LLMClient,
    db_path: Path | None = None,
    dataset_dir: Path | None = None,
    catalog_path: Path | None = None,
    force: bool = False,
    limit: int | None = None,
    progress: Callable[[str], None] = print,
    workers: int = 1,
) -> dict:
    """Inspect every media file; resumable and hash-aware. Saves after each file.

    ``workers`` > 1 inspects several media paths concurrently (the LLM client's RPM limiter
    still bounds the request rate); catalog mutation and saving are serialized by a lock.
    """
    dataset_dir = dataset_dir or DATASET_DIR
    db_path = db_path or dataset_dir / "ads.sqlite"
    catalog = load_catalog(catalog_path)
    catalog = json.loads(json.dumps(catalog))  # private copy, safe to mutate
    catalog.setdefault("entries", {})
    catalog["version"] = CATALOG_VERSION
    stats = {"inspected": 0, "skipped": 0, "failed": 0, "missing": 0}
    errors: list[str] = []
    targets = list_media_paths(db_path)
    if limit:
        targets = targets[:limit]
    lock = threading.Lock()

    def process(n: int, media_path: str, brand: str) -> None:
        with lock:
            entry = catalog["entries"].setdefault(media_path, {"media_path": media_path, "items": []})
            old = {it["file"]: it for it in entry.get("items", [])}
        new_items: list[dict] = []
        dirty = False
        for rel in split_media_paths(media_path):
            f = dataset_dir / rel
            if not f.is_file():
                with lock:
                    stats["missing"] += 1
                    errors.append(f"missing file: {rel}")
                continue
            digest = sha256_file(f)
            prev = old.get(rel)
            if prev and prev.get("sha256") == digest and not force:
                new_items.append(prev)
                with lock:
                    stats["skipped"] += 1
                continue
            kind = media_kind(rel)
            progress(f"[{n}/{len(targets)}] inspecting {rel}")
            try:
                if kind == "video":
                    res = inspect_video(client, f, brand)
                elif kind == "image":
                    res = inspect_image(client, f, brand)
                else:
                    raise LLMError(f"unsupported media type: {rel}")
            except LLMConfigError:
                raise
            except Exception as exc:  # noqa: BLE001
                with lock:
                    stats["failed"] += 1
                    errors.append(f"{rel}: {type(exc).__name__}: {exc}")
                progress(f"  failed: {rel}: {exc}")
                if prev:
                    new_items.append(prev)
                continue
            new_items.append({"file": rel, "kind": kind, "sha256": digest,
                              "inspected_at": datetime.now(UTC).isoformat(timespec="seconds"), **res})
            dirty = True
            with lock:
                stats["inspected"] += 1
                entry["items"] = new_items + [it for it in old.values() if it["file"] not in {x["file"] for x in new_items}]
                save_catalog(catalog, catalog_path)  # resumable: persist after each file
        with lock:
            entry["items"] = new_items
            if not new_items:
                catalog["entries"].pop(media_path, None)
            elif dirty:
                save_catalog(catalog, catalog_path)

    if workers <= 1:
        for n, (media_path, brand) in enumerate(targets, 1):
            process(n, media_path, brand)
    else:
        from concurrent.futures import ThreadPoolExecutor

        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(process, n, mp, b) for n, (mp, b) in enumerate(targets, 1)]
            for fut in futures:
                fut.result()
    save_catalog(catalog, catalog_path)
    stats["errors"] = errors
    return stats
