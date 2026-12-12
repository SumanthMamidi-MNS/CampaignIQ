"""Package the submission: code.zip, output.csv, agent-trace.zip and chat_transcript.zip.

Usage (from the repo root):
    python code/scripts/package_submission.py [--skip-traces] [--check-only]

Everything is written to <repo>/submission/ (git-ignored). The root output.csv is only
copied, never modified. --check-only re-runs the verifications on existing files.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CODE_DIR = REPO / "code"
SUB = REPO / "submission"
EXPECTED_HEADER = (
    "case_id,allocations_json,unallocated_budget_usd,decision_metrics_json,"
    "creative_recommendations_json,comparisons_json,evidence_refs_json,rationale"
)
JSON_COLUMNS = (
    "allocations_json",
    "decision_metrics_json",
    "creative_recommendations_json",
    "comparisons_json",
    "evidence_refs_json",
)
SECRET_PATTERNS = [
    re.compile(r"AIza[0-9A-Za-z_\-]{20,}"),
    re.compile(r"gsk_[0-9A-Za-z]{16,}"),
    re.compile(r"xai-[0-9A-Za-z]{16,}"),
    re.compile(r"AQ\.[A-Za-z0-9_-]{20,}"),
    re.compile(
        r"GEMINI_API_KEY[ \t]*=[ \t]*[\"']?(?!\[REDACTED\]|your[-_ ]|xxx|changeme|placeholder|\.\.\.|<)([^\s\"'<>]{8,})",
        re.IGNORECASE,
    ),
]
REDACTED = "[REDACTED]"
EXCLUDED_DIRS = {".cache", "__pycache__", ".pytest_cache", ".ruff_cache", ".venv", "venv", "node_modules"}
EXCLUDED_REL_FILES = {"artifacts/sample_run.csv"}
TEXT_SUFFIX_SKIP = {".png", ".jpg", ".jpeg", ".gif", ".mp4", ".mov", ".webp", ".db", ".sqlite", ".zip"}


# ---------------------------------------------------------------- code staging
def is_excluded(rel: Path) -> bool:
    """True if a path relative to code/ must not be packaged."""
    parts = rel.parts
    if any(p in EXCLUDED_DIRS for p in parts[:-1]) or (rel.name in EXCLUDED_DIRS):
        return True
    name = rel.name
    if name.endswith(".env") or name == ".env":
        return name != ".env.example"
    if name.endswith((".pyc", ".tmp", ".zip")):
        return True
    return rel.as_posix() in EXCLUDED_REL_FILES


def stage_code(src: Path, dest: Path) -> list[Path]:
    """Copy the contents of src into dest (fresh), applying exclusions. Returns staged rel paths."""
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    staged = []
    for path in sorted(src.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(src)
        if is_excluded(rel):
            continue
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
        staged.append(rel)
    return staged


def zip_dir(src: Path, zip_path: Path) -> None:
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(src.rglob("*")):
            if path.is_file():
                zf.write(path, path.relative_to(src).as_posix())


# ---------------------------------------------------------------- secrets
def find_secrets(text: str, literals: list[str] | None = None) -> int:
    n = sum(len(p.findall(text)) for p in SECRET_PATTERNS)
    for lit in literals or []:
        n += text.count(lit)
    return n


def redact_text(text: str, literals: list[str] | None = None) -> tuple[str, int]:
    count = 0
    for lit in sorted(literals or [], key=len, reverse=True):
        count += text.count(lit)
        text = text.replace(lit, REDACTED)
    for pat in SECRET_PATTERNS:
        if pat.groups:
            # keep the "KEY=" prefix, redact only the captured value
            def _sub(m: re.Match) -> str:
                return m.group(0)[: m.start(1) - m.start(0)] + REDACTED

            text, k = pat.subn(_sub, text)
        else:
            text, k = pat.subn(REDACTED, text)
        count += k
    return text, count


def load_env_literals(env_path: Path) -> list[str]:
    vals: list[str] = []
    if not env_path.exists():
        return vals
    for line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if "=" not in line or line.startswith("#"):
            continue
        key, _, val = line.partition("=")
        if key.strip() in {"GEMINI_API_KEY", "GROQ_API_KEY"}:
            val = val.strip().strip("'\"")
            if len(val) >= 8:
                vals.append(val)
    return vals


def scan_tree(root: Path, literals: list[str] | None = None) -> list[str]:
    """Return relative paths of files under root containing secret-like strings."""
    bad = []
    for p in sorted(root.rglob("*")):
        if p.is_file() and p.suffix.lower() not in TEXT_SUFFIX_SKIP:
            if find_secrets(p.read_text(encoding="utf-8", errors="ignore"), literals):
                bad.append(p.relative_to(root).as_posix())
    return bad


def redact_tree(root: Path, literals: list[str] | None = None) -> tuple[int, int]:
    """Redact in place. Returns (files_changed, total_matches)."""
    files = total = 0
    for p in sorted(root.rglob("*")):
        if p.is_file() and p.suffix.lower() not in TEXT_SUFFIX_SKIP:
            text = p.read_text(encoding="utf-8", errors="ignore")
            new, k = redact_text(text, literals)
            if k:
                with open(p, "w", encoding="utf-8", newline="") as fh:
                    fh.write(new)
                files += 1
                total += k
    return files, total


# ---------------------------------------------------------------- CSV verification
def dataset_case_ids(repo: Path = REPO) -> set[str]:
    with open(repo / "dataset" / "marketing_requests.csv", encoding="utf-8", newline="") as fh:
        return {row["case_id"] for row in csv.DictReader(fh)}


def verify_csv(path: Path, expected_ids: set[str]) -> list[str]:
    """Return a list of problems (empty means OK)."""
    problems: list[str] = []
    if not path.exists():
        return [f"{path} does not exist"]
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        return [f"not valid UTF-8: {exc}"]
    if "\r" in text:
        problems.append("contains CR characters (CRLF or bare CR); LF only is required")
    first = text.split("\n", 1)[0].rstrip("\r")
    if first.lstrip("﻿") != EXPECTED_HEADER or first.startswith("﻿"):
        problems.append("header does not match the output contract exactly")
        return problems
    rows = list(csv.DictReader(io.StringIO(text, newline="")))
    ids = [r["case_id"] for r in rows]
    if len(rows) != len(expected_ids):
        problems.append(f"{len(rows)} records, expected {len(expected_ids)}")
    if len(set(ids)) != len(ids):
        problems.append("duplicate case_ids")
    missing = expected_ids - set(ids)
    extra = set(ids) - expected_ids
    if missing:
        problems.append(f"{len(missing)} case_ids missing (e.g. {sorted(missing)[:3]})")
    if extra:
        problems.append(f"{len(extra)} unexpected case_ids (e.g. {sorted(extra)[:3]})")
    bad_cells = 0
    multiline = 0
    for r in rows:
        for col in JSON_COLUMNS:
            cell = r.get(col)
            if cell is None or cell == "":
                bad_cells += 1
                continue
            if "\n" in cell:
                multiline += 1
            try:
                val = json.loads(cell)
            except json.JSONDecodeError:
                bad_cells += 1
                continue
            if not isinstance(val, list) or not all(isinstance(i, dict) for i in val):
                bad_cells += 1
    if bad_cells:
        problems.append(f"{bad_cells} _json cells are empty, unparseable or not arrays of objects")
    if multiline:
        problems.append(f"{multiline} _json cells span multiple lines")
    return problems


# ---------------------------------------------------------------- code.zip verification
def verify_code_zip(zip_path: Path, case_ids: set[str], literals: list[str] | None = None) -> list[tuple[str, bool, str]]:
    checks: list[tuple[str, bool, str]] = []
    if not zip_path.exists():
        return [("code.zip exists", False, str(zip_path))]
    with zipfile.ZipFile(zip_path) as zf:
        bad = zf.testzip()
        names = zf.namelist()
        checks.append(("code.zip integrity", bad is None, bad or f"{len(names)} entries"))
        nset = set(names)
        for req in ("evaluation/evaluation.md", "evaluation/usage_report.md", "README.md", "main.py", "requirements.txt"):
            checks.append((f"code.zip has {req}", req in nset, ""))
        bad_names = [n for n in names if "\\" in n or n.endswith(".zip") or ".cache/" in n or "__pycache__" in n
                     or n == ".env" or (n.endswith(".env") and n != ".env.example") or n == "artifacts/sample_run.csv"]
        checks.append(("code.zip has no excluded files", not bad_names, ", ".join(bad_names[:3])))
        traced = {Path(n).stem for n in names if n.startswith("traces/scored/") and not n.endswith("/")}
        miss = case_ids - traced
        checks.append(("traces/scored covers every case_id", not miss, f"{len(miss)} missing" if miss else f"{len(case_ids)} traces"))
        with tempfile.TemporaryDirectory() as tmp:
            zf.extractall(tmp)
            leaks = scan_tree(Path(tmp), literals)
            checks.append(("code.zip free of API-key-like strings", not leaks, ", ".join(leaks[:3])))
            r = subprocess.run([sys.executable, "main.py", "--help"], cwd=tmp, capture_output=True, text=True, timeout=120)
            checks.append(("extracted `main.py --help` runs", r.returncode == 0, (r.stderr or "").strip()[-200:]))
    return checks


# ---------------------------------------------------------------- traces
def claude_project_dir() -> Path:
    home = Path(os.environ.get("USERPROFILE", str(Path.home())))
    return home / ".claude" / "projects" / "C--Users-mamid-OneDrive-Documents-Claude-HackerRank"


def stage_traces(src: Path, dest: Path) -> int:
    """Copy top-level *.jsonl plus <session>/subagents/** into dest, keeping structure."""
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    n = 0
    for jl in sorted(src.glob("*.jsonl")):
        shutil.copy2(jl, dest / jl.name)
        n += 1
    for sess in sorted(p for p in src.iterdir() if p.is_dir()):
        sub = sess / "subagents"
        if sub.is_dir():
            for f in sorted(sub.rglob("*")):
                if f.is_file():
                    t = dest / sess.name / "subagents" / f.relative_to(sub)
                    t.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(f, t)
                    n += 1
    return n


def verify_transcript_zips(sub: Path) -> list[tuple[str, bool, str]]:
    checks: list[tuple[str, bool, str]] = []
    at, ct = sub / "agent-trace.zip", sub / "chat_transcript.zip"
    for z in (at, ct):
        if not z.exists():
            checks.append((f"{z.name} exists", False, "missing"))
            continue
        with zipfile.ZipFile(z) as zf:
            bad = zf.testzip()
            checks.append((f"{z.name} integrity", bad is None, bad or f"{len(zf.namelist())} entries"))
            names = zf.namelist()
            if z is at:
                ok = bool(names) and all(n.startswith("agent-trace/claude-code/") for n in names)
                checks.append(("agent-trace.zip rooted at agent-trace/claude-code/", ok, ""))
            else:
                checks.append(("chat_transcript.zip root is exactly log.txt + agent-trace.zip",
                               sorted(names) == ["agent-trace.zip", "log.txt"], ", ".join(names)))
    return checks


# ---------------------------------------------------------------- build steps
Check = tuple[str, bool, str]


def build_code(case_ids: set[str], literals: list[str]) -> list[Check]:
    stage = SUB / "stage" / "code"
    staged = stage_code(CODE_DIR, stage)
    zip_dir(stage, SUB / "code.zip")
    return [("code staged", bool(staged), f"{len(staged)} files")]


def build_output() -> list[Check]:
    src = REPO / "output.csv"
    if not src.exists():
        return [("output.csv copied", False, "repo-root output.csv missing")]
    shutil.copy2(src, SUB / "output.csv")
    return [("output.csv copied", True, "")]


def build_traces(literals: list[str]) -> list[Check]:
    src = claude_project_dir()
    if not src.is_dir():
        return [("Claude session dir found", False, str(src))]
    root = SUB / "agent-trace"
    n = stage_traces(src, root / "claude-code")
    leaks_before = len(scan_tree(root, literals))
    files, matches = redact_tree(root, literals)
    leaks_after = len(scan_tree(root, literals))
    out = [("trace files staged", n > 0, f"{n} files"),
           ("trace redaction", leaks_after == 0,
            f"{matches} matches redacted in {files} files (pre-scan {leaks_before} files); {leaks_after} remain")]
    at = SUB / "agent-trace.zip"
    if at.exists():
        at.unlink()
    with zipfile.ZipFile(at, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(root.rglob("*")):
            if p.is_file():
                zf.write(p, ("agent-trace/" + p.relative_to(root).as_posix()))
    log = REPO / "log.txt"
    if not log.exists():
        return out + [("log.txt present", False, "missing")]
    ct = SUB / "chat_transcript.zip"
    if ct.exists():
        ct.unlink()
    with zipfile.ZipFile(ct, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.write(log, "log.txt")
        zf.write(at, "agent-trace.zip")
    return out


def run_verifications(case_ids: set[str], literals: list[str], skip_traces: bool) -> list[Check]:
    checks = verify_code_zip(SUB / "code.zip", case_ids, literals)
    problems = verify_csv(SUB / "output.csv", case_ids)
    checks.append(("output.csv contract", not problems, "; ".join(problems)))
    if not skip_traces:
        checks += verify_transcript_zips(SUB)
    return checks


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--skip-traces", action="store_true", help="do not build agent-trace.zip / chat_transcript.zip")
    ap.add_argument("--check-only", action="store_true", help="verify existing files without rebuilding")
    args = ap.parse_args(argv)

    case_ids = dataset_case_ids()
    literals = load_env_literals(CODE_DIR / ".env")
    checks: list[Check] = []
    if not args.check_only:
        SUB.mkdir(exist_ok=True)
        checks += build_code(case_ids, literals)
        checks += build_output()
        if not args.skip_traces:
            checks += build_traces(literals)
    checks += run_verifications(case_ids, literals, args.skip_traces)

    print("Submission packaging checklist")
    failed = 0
    for name, ok, detail in checks:
        failed += not ok
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" - {detail}" if detail else ""))
    print(f"{len(checks) - failed}/{len(checks)} checks passed; output in {SUB}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
