import copy

from agent.pipeline_offline import build_row
from agent.validator import check_header, validate_file, validate_row
from agent.writer import HEADER, read_output, row_to_csv, write_output


def _row(store, case="case_01"):
    return build_row(store, store.request(case))[0]


def test_valid_rows(store):
    for case in ("case_01", "case_02", "case_12"):
        assert validate_row(store, store.request(case), _row(store, case)) == []


def test_budget_mismatch_detected(store):
    row = _row(store)
    row["unallocated"] += 5
    assert any("!= budget" in i for i in validate_row(store, store.request("case_01"), row))


def test_ineligible_scope_and_cap_detected(store):
    req = store.request("case_01")
    row = _row(store)
    bad = copy.deepcopy(row)
    bad["allocations"][0]["scope"]["scope_id"] = "scope_01"  # belongs to another case
    assert any("not an eligible scope" in i for i in validate_row(store, req, bad))
    bad = copy.deepcopy(row)
    bad["allocations"][1]["allocation_usd"] = 100  # Boston ad cap is 55, scope cap 70
    bad["unallocated"] = 180 - 110 - 100
    issues = validate_row(store, req, bad)
    assert any("exceeds" in i for i in issues)


def test_secondary_limit_violation_detected(store):
    req = store.request("case_01")
    row = _row(store)
    row["allocations"] = [
        {"ad_variant_id": "ad_13", "scope": {"scope_id": "scope_110"}, "allocation_usd": 50}
    ]
    row["unallocated"] = 130
    assert any("meets_limit=False" in i for i in validate_row(store, req, row))


def test_source_ids_checked(store):
    req = store.request("case_01")
    row = _row(store)
    row["evidence_refs"].append({"source_id": "outcome-report_99999", "detail": "x"})
    row["evidence_refs"].append({"source_id": "secondary-report_01", "detail": "ok"})
    assert any("unknown source_id" in i for i in validate_row(store, req, row))
    # a report that only exists after the cutoff
    early = store.request("case_01")
    future = [r for r in store.outcome_reports.values() if r["reported_on"] > early.as_of][0]["report_id"]
    row = _row(store)
    row["evidence_refs"].append({"source_id": future, "detail": "late"})
    assert any("after the cutoff" in i for i in validate_row(store, req, row))


def test_non_array_detected(store):
    row = _row(store)
    row["comparisons"] = {}
    assert any("not an array" in i for i in validate_row(store, store.request("case_01"), row))


def test_writer_roundtrip_and_format(store, tmp_path):
    rows = [_row(store, c) for c in ("case_01", "case_02")]
    path = write_output(tmp_path / "out.csv", rows)
    raw = path.read_bytes()
    assert b"\r" not in raw and raw.endswith(b"\n")
    assert check_header(path) == []
    assert raw.decode("utf-8").splitlines()[0] == ",".join(HEADER)
    back = read_output(path)
    assert [r["case_id"] for r in back] == ["case_01", "case_02"]
    for orig, got in zip(rows, back, strict=True):
        assert got["allocations"] == orig["allocations"]
        assert got["decision_metrics"] == orig["decision_metrics"]
        assert got["evidence_refs"] == orig["evidence_refs"]
        assert got["rationale"] == orig["rationale"]
    assert validate_file(store, path, [store.request("case_01"), store.request("case_02")]) == []


def test_number_formatting(store):
    cells = row_to_csv(
        {
            "case_id": "x",
            "allocations": [{"ad_variant_id": "ad_1", "scope": {"scope_id": "s"}, "allocation_usd": 55.0}],
            "unallocated": 15.0,
            "decision_metrics": [],
            "creative_recommendations": [],
            "comparisons": [],
            "evidence_refs": [],
            "rationale": "é",
        }
    )
    assert (
        cells["allocations_json"] == '[{"ad_variant_id":"ad_1","scope":{"scope_id":"s"},"allocation_usd":55}]'
    )
    assert cells["unallocated_budget_usd"] == "15"
    assert cells["rationale"] == "é"
    assert (
        row_to_csv(
            {
                **{
                    k: []
                    for k in (
                        "allocations",
                        "decision_metrics",
                        "creative_recommendations",
                        "comparisons",
                        "evidence_refs",
                    )
                },
                "case_id": "x",
                "unallocated": 12.5,
                "rationale": "r",
            }
        )["unallocated_budget_usd"]
        == "12.5"
    )
