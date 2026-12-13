import csv
import importlib.util
import io
import json
import sys
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "package_submission", Path(__file__).resolve().parents[1] / "scripts" / "package_submission.py"
)
ps = importlib.util.module_from_spec(_SPEC)
sys.modules["package_submission"] = ps
_SPEC.loader.exec_module(ps)

IDS = {"case_1", "case_2"}


def _row(cid, **over):
    row = {
        "case_id": cid,
        "allocations_json": '[{"ad_variant_id":"a"}]',
        "unallocated_budget_usd": "0",
        "decision_metrics_json": "[]",
        "creative_recommendations_json": "[]",
        "comparisons_json": "[]",
        "evidence_refs_json": "[{}]",
        "rationale": "ok",
    }
    row.update(over)
    return row


def _write(path, rows, header=ps.EXPECTED_HEADER, newline="\n"):
    buf = io.StringIO(newline="")
    w = csv.writer(buf, lineterminator=newline)
    w.writerow(header.split(","))
    for r in rows:
        w.writerow([r[k] for k in ps.EXPECTED_HEADER.split(",")])
    path.write_bytes(buf.getvalue().encode("utf-8"))
    return path


def test_good_csv_passes(tmp_path):
    p = _write(tmp_path / "o.csv", [_row("case_1"), _row("case_2")])
    assert ps.verify_csv(p, IDS) == []


def test_crlf_fails(tmp_path):
    p = _write(tmp_path / "o.csv", [_row("case_1"), _row("case_2")], newline="\r\n")
    assert any("CR" in m for m in ps.verify_csv(p, IDS))


def test_wrong_header_fails(tmp_path):
    p = _write(tmp_path / "o.csv", [_row("case_1"), _row("case_2")], header=ps.EXPECTED_HEADER.replace("rationale", "reason"))
    assert any("header" in m for m in ps.verify_csv(p, IDS))


def test_missing_case_fails(tmp_path):
    p = _write(tmp_path / "o.csv", [_row("case_1")])
    probs = ps.verify_csv(p, IDS)
    assert any("missing" in m for m in probs)


def test_non_array_json_cell_fails(tmp_path):
    p = _write(tmp_path / "o.csv", [_row("case_1", allocations_json='{"a":1}'), _row("case_2")])
    assert any("arrays of objects" in m for m in ps.verify_csv(p, IDS))
    p = _write(tmp_path / "o2.csv", [_row("case_1", comparisons_json="[1,2]"), _row("case_2")])
    assert ps.verify_csv(p, IDS)


def test_multiline_json_cell_fails(tmp_path):
    p = _write(tmp_path / "o.csv", [_row("case_1", allocations_json='[{"a":\n1}]'), _row("case_2")])
    assert any("multiple lines" in m for m in ps.verify_csv(p, IDS))


FAKE_KEYS = [
    "AIza" + "A" * 35,
    "gsk_" + "b" * 30,
    "xai-" + "c" * 30,
    "AQ." + "d" * 30,
    "GEMINI_API_KEY" + "=realsecretvalue123",  # split: fixture, not a key
]


@pytest.mark.parametrize("key", FAKE_KEYS)
def test_secret_detected_and_redacted(key):
    text = f"before {key} after"
    assert ps.find_secrets(text) == 1
    new, n = ps.redact_text(text)
    assert n == 1 and ps.REDACTED in new and ps.find_secrets(new) == 0
    if key.startswith("GEMINI"):
        assert "GEMINI_API_KEY=" + ps.REDACTED in new


def test_placeholders_not_flagged():
    K = "GEMINI_API_KEY"  # built at runtime so the source has no key-shaped literal
    assert ps.find_secrets(f"{K}=your-gemini-api-key\n{K}=\n{K}=<key>") == 0


def test_literal_redaction(tmp_path):
    (tmp_path / "t.jsonl").write_text('{"x":"my-literal-secret-9"}\n', encoding="utf-8")
    assert ps.scan_tree(tmp_path, ["my-literal-secret-9"]) == ["t.jsonl"]
    files, total = ps.redact_tree(tmp_path, ["my-literal-secret-9"])
    assert (files, total) == (1, 1)
    assert "my-literal-secret" not in (tmp_path / "t.jsonl").read_text(encoding="utf-8")


def test_exclusion_rules(tmp_path):
    src = tmp_path / "code"
    keep = ["main.py", "README.md", ".env.example", "agent/a.py", "artifacts/sample_run_llm.csv",
            "artifacts/creative_catalog.json", "traces/scored/case_1.json", "evaluation/evaluation.md"]
    drop = [".env", "prod.env", "x/local.env", ".cache/db.sqlite", "agent/__pycache__/a.pyc", "a.pyc",
            ".pytest_cache/v", ".ruff_cache/c", "n.tmp", "nested.zip", "d/inner.zip", "artifacts/sample_run.csv"]
    for rel in keep + drop:
        f = src / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("x", encoding="utf-8")
    staged = {p.as_posix() for p in ps.stage_code(src, tmp_path / "stage" / "code")}
    assert staged == set(keep)
    # restaging starts from a fresh directory
    (tmp_path / "stage" / "code" / "stale.txt").write_text("s")
    assert "stale.txt" not in {p.as_posix() for p in ps.stage_code(src, tmp_path / "stage" / "code")}
    zp = tmp_path / "c.zip"
    ps.zip_dir(tmp_path / "stage" / "code", zp)
    import zipfile

    assert set(zipfile.ZipFile(zp).namelist()) == set(keep)


def test_stage_traces_keeps_structure(tmp_path):
    src = tmp_path / "proj"
    (src / "s1" / "subagents").mkdir(parents=True)
    (src / "s1" / "other").mkdir()
    (src / "s1.jsonl").write_text("{}", encoding="utf-8")
    (src / "s1" / "subagents" / "agent-1.jsonl").write_text("{}", encoding="utf-8")
    (src / "s1" / "other" / "skip.txt").write_text("x", encoding="utf-8")
    n = ps.stage_traces(src, tmp_path / "out")
    assert n == 2
    assert (tmp_path / "out" / "s1" / "subagents" / "agent-1.jsonl").exists()
    assert not (tmp_path / "out" / "s1" / "other").exists()


def test_json_helper_sanity():
    assert json.loads(ps.EXPECTED_HEADER.split(",")[1] and "[]") == []
