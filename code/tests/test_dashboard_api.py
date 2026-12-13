import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from dashboard.data import DashboardData
from dashboard.server import STATIC_DIR, make_server, resolve_static

ROOT = Path(__file__).resolve().parents[2]


def _serve(data, static_dir=STATIC_DIR):
    srv = make_server(data, "127.0.0.1", 0, static_dir)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def _get(base, path):
    try:
        with urllib.request.urlopen(base + path) as r:
            return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()


@pytest.fixture(scope="module")
def server():
    srv, base = _serve(DashboardData())
    yield base
    srv.shutdown()
    srv.server_close()


def _json(base, path):
    status, headers, body = _get(base, path)
    return status, headers, json.loads(body)


def test_summary_matches_evaluation_json(server):
    ev = json.loads((ROOT / "code" / "evaluation" / "evaluation.json").read_text(encoding="utf-8"))
    status, headers, s = _json(server, "/api/summary")
    assert status == 200
    assert headers["Cache-Control"] == "no-store"
    assert headers["Content-Type"] == "application/json; charset=utf-8"
    assert s["counts"] == ev["counts"] == {"cases": 500, "PASS": 499, "WARN": 1, "FAIL": 0}
    assert sum(c["cases"] for c in s["campaigns"]) == 500
    assert s["check_rates"] == ev["check_rates"] and s["usage"] == ev["usage"]
    assert set(s["traps"]) == {
        "played_window", "refill_excluded", "conditional_met", "conditional_not_met", "record_pricing", "future_limits_skipped",
    }
    assert 12 <= s["traps"]["played_window"] <= 40
    b = s["budget"]
    assert round(b["allocated_usd"] + b["unallocated_usd"], 2) == b["total_usd"]


def test_cases_in_request_order(server):
    _, _, body = _json(server, "/api/cases")
    ids = [c["case_id"] for c in body["cases"]]
    import csv

    with open(ROOT / "dataset" / "marketing_requests.csv", encoding="utf-8", newline="") as fh:
        assert ids == [r["case_id"] for r in csv.DictReader(fh)]
    assert len(ids) == 500
    assert all(len(c["question_short"]) <= 160 for c in body["cases"])


def test_case_detail(server):
    status, _, c = _json(server, "/api/cases/case_50")
    assert status == 200
    proposed = [x for x in c["plan"]["comparisons"] if x["status"] == "proposed"]
    assert proposed and proposed[0]["result_date"] == "2026-01-31"
    assert c["evaluation"]["verdict"] == "PASS" and c["trace"]["steps"] and c["scopes"]
    assert c["brief"]["brand"] and c["request"]["case_id"] == "case_50"


def test_unknown_case_404(server):
    status, _, body = _json(server, "/api/cases/nope")
    assert status == 404 and "error" in body


def test_health_and_samples(server):
    _, _, h = _json(server, "/api/health")
    assert h["ok"] is True and h["sources"]["output"] == "ok"
    _, _, s = _json(server, "/api/samples")
    assert len(s["rows"]) == 37 and all(r["allocation_match"] for r in s["rows"])


def test_path_traversal_blocked(server):
    for path in ("/static/../../output.csv", "/static/..%2F..%2Foutput.csv", "/static/%2e%2e/%2e%2e/output.csv", "/static//etc/passwd"):
        status, _, body = _get(server, path)
        assert status == 404 and b"case_id" not in body
    assert resolve_static(STATIC_DIR, "../../output.csv") is None
    assert resolve_static(STATIC_DIR, "..\\..\\output.csv") is None


def test_static_served_and_read_only(tmp_path):
    (tmp_path / "index.html").write_text("<h1>hi</h1>", encoding="utf-8")
    (tmp_path / "app.js").write_text("1", encoding="utf-8")
    srv, base = _serve(DashboardData(), tmp_path)
    try:
        status, h, body = _get(base, "/")
        assert status == 200 and h["Content-Type"] == "text/html; charset=utf-8" and body == b"<h1>hi</h1>"
        assert _get(base, "/static/app.js")[1]["Content-Type"].startswith("text/javascript")
        req = urllib.request.Request(base + "/api/cases", method="POST", data=b"{}")
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req)
        assert e.value.code == 405
    finally:
        srv.shutdown()
        srv.server_close()


def test_missing_sources_degrade(tmp_path):
    data = DashboardData(
        output_path=tmp_path / "no_output.csv",
        traces_dir=tmp_path / "no_traces",
        evaluation_path=tmp_path / "no_eval.json",
        sample_run_path=tmp_path / "no_sample.csv",
    )
    srv, base = _serve(data)
    try:
        _, _, s = _json(base, "/api/summary")
        assert s["check_rates"] is None and s["usage"] is None and s["run"] is None and s["budget"] is None
        assert s["counts"]["cases"] == 500 and s["counts"]["PASS"] is None
        assert {"evaluation", "output", "traces"} <= set(s["missing"])
        _, _, cases = _json(base, "/api/cases")
        assert len(cases["cases"]) == 500 and cases["cases"][0]["verdict"] is None
        status, _, c = _json(base, "/api/cases/case_50")
        assert status == 200 and c["plan"] is None and c["evaluation"] is None and c["trace"] is None
        assert _json(base, "/api/samples")[2]["rows"] is None
        assert _json(base, "/api/health")[2]["sources"]["evaluation"] == "missing"
    finally:
        srv.shutdown()
        srv.server_close()
