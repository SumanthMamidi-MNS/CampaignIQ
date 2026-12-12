import json
import shutil
import sqlite3
import sys
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agent import creative  # noqa: E402
from agent.config import Settings  # noqa: E402
from agent.llm import LLMClient, LLMError  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
REAL_MP4 = REPO / "dataset" / "media" / "cadbury" / "secret-santa-jeff-6s-1654608049659933.mp4"


class _Stop(BaseException):
    pass


def fake_responder(calls):
    def respond(req):
        calls.append(req["task"])
        if req["task"] == "creative_image":
            return {k: "x" for k in creative.IMAGE_SCHEMA_KEYS}
        if req["task"] == "creative_video_frames":
            return {k: "f" for k in creative.VIDEO_KEYS}
        if req["task"] == "creative_video":
            raise LLMError("simulated video failure")
        raise AssertionError(req["task"])

    return respond


@pytest.fixture
def world(tmp_path):
    ds = tmp_path / "dataset"
    (ds / "media" / "b").mkdir(parents=True)
    Image.new("RGB", (64, 64), "red").save(ds / "media/b/a.jpg")
    Image.new("RGB", (64, 64), "blue").save(ds / "media/b/c.jpg")
    shutil.copy(REAL_MP4, ds / "media/b/v.mp4")
    db = ds / "ads.sqlite"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE ads (ad_id TEXT, campaign_id TEXT, ad_copy TEXT, cta TEXT, media_path TEXT, "
                "ad_source TEXT, brand TEXT)")
    rows = [("1", "c", "copy", "Shop", "media/b/a.jpg", "campaign", "B"),
            ("2", "c", "copy", "Shop", "media/b/v.mp4", "campaign", "B"),
            ("3", "c", "copy", "Shop", "media/b/a.jpg\nmedia/b/c.jpg", "peer", "B"),
            ("4", "c", "copy", "Shop", "", "peer", "B")]
    con.executemany("INSERT INTO ads VALUES (?,?,?,?,?,?,?)", rows)
    con.commit()
    con.close()
    settings = Settings(llm_cache_path=tmp_path / "c.sqlite", usage_ledger_path=tmp_path / "l.jsonl",
                        llm_max_retries=0)
    return ds, db, settings, tmp_path / "catalog.json"


def test_probe_and_frame_extraction_real_video():
    assert REAL_MP4.is_file()
    dur = creative.probe_duration(REAL_MP4)
    assert 3 < dur < 12
    frames, step = creative.extract_frames(REAL_MP4)
    assert step == 1.0
    assert abs(len(frames) - dur) <= 1.5
    assert frames[0][0] == 0.0 and frames[1][0] == 1.0
    assert frames[0][1][:2] == b"\xff\xd8"  # JPEG


def test_fmt_ts_and_split():
    assert creative.fmt_ts(75) == "01:15"
    assert creative.split_media_paths("a.jpg\nb.jpg\r\n") == ["a.jpg", "b.jpg"]
    assert creative.split_media_paths("") == []


def test_build_resume_and_hash_change(world):
    ds, db, settings, cat_path = world
    calls: list[str] = []
    client = LLMClient(settings, mode="mock", responder=fake_responder(calls), use_cache=False)
    stats = creative.build_catalog(client, db, ds, cat_path, progress=lambda m: None)
    # a.jpg (shared by two ads, inspected once per media_path key), c.jpg, v.mp4 via frames fallback
    assert stats["failed"] == 0 and stats["inspected"] == 4
    cat = json.loads(cat_path.read_text(encoding="utf-8"))
    assert set(cat["entries"]) == {"media/b/a.jpg", "media/b/v.mp4", "media/b/a.jpg\nmedia/b/c.jpg"}
    vid = cat["entries"]["media/b/v.mp4"]["items"][0]
    assert vid["source"] == "frames_fallback" and vid["sha256"] and vid["duration_s"] > 0
    assert "creative_video_frames" in calls

    # rerun: nothing re-inspected
    n = len(calls)
    stats2 = creative.build_catalog(client, db, ds, cat_path, progress=lambda m: None)
    assert stats2["inspected"] == 0 and stats2["skipped"] == 4 and len(calls) == n

    # change one file: only that one is re-inspected
    Image.new("RGB", (64, 64), "green").save(ds / "media/b/c.jpg")
    stats3 = creative.build_catalog(client, db, ds, cat_path, progress=lambda m: None)
    assert stats3["inspected"] == 1 and stats3["skipped"] == 3


def test_resume_after_interruption(world):
    ds, db, settings, cat_path = world
    seen = []
    state = {"done": False}

    def responder(req):
        seen.append(req["task"])
        if len(seen) == 2 and not state["done"]:
            state["done"] = True
            raise _Stop
        return {k: "x" for k in creative.IMAGE_SCHEMA_KEYS} if req["task"] == "creative_image" else {
            k: "f" for k in creative.VIDEO_KEYS}

    client = LLMClient(settings, mode="mock", responder=responder, use_cache=False)
    with pytest.raises(_Stop):
        creative.build_catalog(client, db, ds, cat_path, progress=lambda m: None)
    saved = json.loads(cat_path.read_text(encoding="utf-8"))
    assert saved["entries"]  # first file persisted before the interruption
    seen.clear()
    stats = creative.build_catalog(client, db, ds, cat_path, progress=lambda m: None)
    assert stats["skipped"] >= 1


def test_getters_without_llm(world):
    ds, db, settings, cat_path = world
    client = LLMClient(settings, mode="mock", responder=fake_responder([]), use_cache=False)
    creative.build_catalog(client, db, ds, cat_path, progress=lambda m: None)
    entry = creative.get_creative("media/b/a.jpg", cat_path)
    assert entry["items"][0]["description"]["scene"] == "x"
    assert creative.get_creative("nope.jpg", cat_path) is None
    d = creative.describe_ad({"ad_id": "1", "brand": "B", "ad_copy": "copy", "cta": "Shop",
                              "media_path": "media/b/a.jpg"}, cat_path)
    assert d["creative"] is entry and d["ad_id"] == "1"
