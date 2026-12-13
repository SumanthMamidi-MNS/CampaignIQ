"""Which portion of a video actually played, and what the catalog says was on screen in that portion.

Segment timestamps are measured from the start of the linked ORIGINAL video, but a delivery may have
shown only a cut of it (for example 00:31-00:35). Everything here is deterministic: the played window is
min(segment_start_ms)..max(segment_end_ms) over the segments visible at the cutoff, and the shots and
on-screen text come from the creative catalog entries that overlap that window.
"""

from __future__ import annotations

import math
import re
from pathlib import Path

from .creative import get_creative, split_media_paths
from .data import DataStore, Request

_TS_RE = re.compile(r"(?<![\d:.])(\d{1,2}):([0-5]\d)(?:\.(\d+))?(?![\d:])")
_AD_RE = re.compile(r"\bad_\d+\b")
MAX_SHOTS = 6
MAX_TEXTS = 6


def fmt_ms(ms: int) -> str:
    """Milliseconds from the video start as mm:ss (with one decimal when not a whole second)."""
    sec = ms / 1000
    m, s = int(sec // 60), sec - 60 * int(sec // 60)
    return f"{m:02d}:{int(s):02d}" if ms % 1000 == 0 else f"{m:02d}:{s:04.1f}"


def fmt_s(seconds: float) -> str:
    return fmt_ms(int(round(seconds * 1000)))


def parse_ts(text) -> float | None:
    """'mm:ss', 'm:ss' or 'mm:ss.f' to seconds; None when it is not a timestamp."""
    m = _TS_RE.fullmatch(str(text).strip()) if text is not None else None
    if not m:
        return None
    return int(m.group(1)) * 60 + int(m.group(2)) + (float(f"0.{m.group(3)}") if m.group(3) else 0.0)


def timestamps(text: str) -> list[tuple[str, float]]:
    """(token, seconds) for every mm:ss-style timestamp in free text."""
    out = []
    for m in _TS_RE.finditer(text or ""):
        sec = int(m.group(1)) * 60 + int(m.group(2)) + (float(f"0.{m.group(3)}") if m.group(3) else 0.0)
        out.append((m.group(0), sec))
    return out


def window_dict(start_ms: int, end_ms: int) -> dict:
    return {"start": fmt_ms(start_ms), "end": fmt_ms(end_ms), "start_s": round(start_ms / 1000, 2), "end_s": round(end_ms / 1000, 2)}


def played_window(segments: list[dict]) -> dict | None:
    """min(segment_start_ms)..max(segment_end_ms) over the given (visible) segment rows."""
    segs = [s for s in segments if s.get("segment_start_ms") is not None and s.get("segment_end_ms") is not None]
    if not segs:
        return None
    return window_dict(min(s["segment_start_ms"] for s in segs), max(s["segment_end_ms"] for s in segs))


def catalog_video(ad: dict | None, catalog_path: Path | str | None = None) -> dict | None:
    """{"file", "duration_s", "item"} for the ad's catalogued video, or None (image ad / not inspected)."""
    if not ad:
        return None
    for path in split_media_paths(ad.get("media_path")) or [ad.get("media_path")]:
        entry = get_creative(path, catalog_path)
        for it in (entry or {}).get("items", []):
            if it.get("kind") == "video":
                d = it.get("description") or {}
                dur = it.get("duration_s") or d.get("duration_s")
                return {"file": it.get("file") or path, "duration_s": float(dur) if dur else None, "item": it}
    return None


def window_content(item: dict | None, start_s: float, end_s: float) -> tuple[list[dict], list[dict]]:
    """(shots, on-screen text) of the catalogued video that overlap the played window."""
    d = (item or {}).get("description") or {}
    shots = []
    for sh in d.get("shots") or []:
        a, b = parse_ts(sh.get("start")), parse_ts(sh.get("end"))
        if a is None or b is None:
            continue
        if a < end_s and b > start_s:
            shots.append({"start": sh.get("start"), "end": sh.get("end"), "description": (sh.get("description") or "")[:140]})
    texts = []
    for t in d.get("on_screen_text") or []:
        at = parse_ts(t.get("time"))
        if at is not None and math.floor(start_s) <= at <= end_s:
            texts.append({"time": t.get("time"), "text": t.get("text")})
    return shots[:MAX_SHOTS], texts[:MAX_TEXTS]


def playback_info(ad: dict | None, segments: list[dict], catalog_path: Path | str | None = None) -> dict:
    """played_window + catalog facts for one ad (or one delivery) given its visible segment rows."""
    video = catalog_video(ad, catalog_path)
    win = played_window(segments)
    out: dict = {"played_window": win}
    if video:
        out["video_file"] = video["file"]
        if video["duration_s"]:
            out["video_duration"] = {"seconds": round(video["duration_s"], 2), "mmss": fmt_s(video["duration_s"])}
        if win:
            shots, texts = window_content(video["item"], win["start_s"], win["end_s"])
            out["shots_in_window"] = shots
            out["on_screen_text_in_window"] = texts
    return out


def ad_playback(store: DataStore, req: Request, catalog_path: Path | str | None = None) -> dict[str, dict]:
    """Per ad of the campaign: played window across its visible deliveries in this case, plus catalog facts."""
    segs_by_ad: dict[str, list[dict]] = {}
    for sc in store.scopes_for_case(req.case_id):
        for d in store.deliveries_for_scope(sc["scope_id"], req.as_of):
            segs = store.video_segments(d["delivery_id"], req.as_of)
            if segs:
                segs_by_ad.setdefault(d["ad_id"], []).extend(segs)
    out: dict[str, dict] = {}
    for ad in store.ads_for_campaign(req.campaign_id):
        info = playback_info(ad, segs_by_ad.get(ad["ad_id"], []), catalog_path)
        if info.get("played_window") or info.get("video_duration"):
            out[ad["ad_id"]] = info
    return out


def pack_playback(info: dict | None) -> dict | None:
    """The part of a playback info dict worth showing to a model."""
    if not info:
        return None
    return {k: v for k, v in info.items() if v not in (None, [], {})}


def arm_viewed(store: DataStore, req: Request, ad_id: str, delivery_ids: list[str], catalog_path: Path | str | None = None) -> dict | None:
    """Code-built `what_viewers_saw` for one A/B arm: ad, media file, played window, shots and text in it."""
    segs = [s for d in delivery_ids for s in store.video_segments(d, req.as_of)]
    info = playback_info(store.ad(ad_id), segs, catalog_path)
    if not info.get("video_file"):
        return None
    return {"ad_id": ad_id, "media_file": info["video_file"], **{k: v for k, v in info.items() if k != "video_file" and v not in (None, [], {})}}


def viewers_saw_note(arms: list[dict]) -> str | None:
    """When arms played different windows, say the effect belongs to the full cuts, not one element."""
    seen = [a for a in arms if a and a.get("played_window")]
    if len(seen) < 2:
        return None
    wins = {(a["played_window"]["start"], a["played_window"]["end"]) for a in seen}
    if len(wins) < 2:
        return None
    parts = "; ".join(f"{a['ad_id']} played {a['played_window']['start']}-{a['played_window']['end']}" for a in seen)
    same = len({a["media_file"] for a in seen}) == 1
    return (
        f"The arms showed different portions of the original video ({parts}). "
        + ("Both arms use the same media file, so the " if same else "The ")
        + "effect belongs to the full cut each arm showed, not to one isolated element."
    )


# ---- validation of timestamps cited in text ------------------------------------------------
def ads_in(text: str) -> list[str]:
    return list(dict.fromkeys(_AD_RE.findall(text or "")))


def timestamp_problems(text: str, infos: list[tuple[str, dict]]) -> list[str]:
    """Timestamps in ``text`` outside every given ad's played window, or beyond its video duration.

    ``infos`` is a list of (ad_id, playback info); a timestamp is fine when it fits at least one of them.
    Whole-second citations of fractional window bounds are allowed (floor of the start, ceil of the end).
    """
    infos = [(a, i) for a, i in infos if i and (i.get("played_window") or i.get("video_duration"))]
    if not infos:
        return []
    bad = []
    for tok, sec in timestamps(text):
        ok = False
        for _, i in infos:
            dur = (i.get("video_duration") or {}).get("seconds")
            if dur is not None and sec > dur + 1:
                continue
            w = i.get("played_window")
            if w and not (math.floor(w["start_s"]) <= sec <= math.ceil(w["end_s"])):
                continue
            ok = True
            break
        if not ok:
            bad.append(tok)
    if not bad:
        return []
    ad, i = infos[0]
    w = i.get("played_window")
    where = f"{ad} played {w['start']}-{w['end']}" if w else f"{ad} runs {i['video_duration']['mmss']}"
    dur = (i.get("video_duration") or {}).get("mmss")
    return [f"timestamp {', '.join(dict.fromkeys(bad))} is outside what viewers saw ({where}" + (f" of a {dur} video" if dur and w else "") + ")"]
