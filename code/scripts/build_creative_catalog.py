"""Build/refresh code/artifacts/creative_catalog.json by inspecting dataset media with Gemini.

Usage: python code/scripts/build_creative_catalog.py [--force] [--limit N]
Resumable: unchanged files (by sha256) are skipped; progress is saved after every file.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agent.config import load_settings  # noqa: E402
from agent.creative import CATALOG_PATH, build_catalog  # noqa: E402
from agent.llm import LLMClient, LLMConfigError  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--force", action="store_true", help="re-inspect all files")
    ap.add_argument("--limit", type=int, default=None, help="only the first N media paths (testing)")
    ap.add_argument("--workers", type=int, default=4, help="media paths inspected concurrently")
    args = ap.parse_args(argv)

    settings = load_settings()
    if not settings.has_gemini:
        print("GEMINI_API_KEY is not set. Creative inspection needs Gemini (vision/video).")
        print("Copy code/.env.example to .env, add your key (free: https://aistudio.google.com/apikey), then rerun.")
        return 2
    client = LLMClient(settings)
    try:
        stats = build_catalog(client, catalog_path=CATALOG_PATH, force=args.force, limit=args.limit,
                              workers=args.workers)
    except LLMConfigError as exc:
        print(f"Configuration error: {exc}")
        return 2
    except KeyboardInterrupt:
        print("Interrupted; progress was saved. Rerun to resume.")
        return 130
    errs = stats.pop("errors")
    print(f"Done: {stats}. Catalog: {CATALOG_PATH}")
    for e in errs:
        print(f"  ! {e}")
    return 1 if stats["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
