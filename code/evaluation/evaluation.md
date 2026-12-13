# Evaluation report

## Summary

Scored requests: 500. Traces found: 500.

| Verdict | Cases | Share |
| --- | ---: | ---: |
| PASS | 499 | 99.8% |
| WARN | 1 | 0.2% |
| FAIL | 0 | 0.0% |

PASS means every check passed. WARN means no check failed but at least one raised a warning. FAIL means at least one check failed.

## Check pass rates

| Group | Check | Pass | Warn | Fail | Skipped | Pass rate (of applicable) |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| evidence | funded_pairs_cite_reports | 500 | 0 | 0 | 0 | 100.0% |
| evidence | records_in_case | 500 | 0 | 0 | 0 | 100.0% |
| evidence | retrieval_traced | 500 | 0 | 0 | 0 | 100.0% |
| evidence | sources_exist | 500 | 0 | 0 | 0 | 100.0% |
| evidence | visible_by_as_of | 500 | 0 | 0 | 0 | 100.0% |
| reasoning | comparisons_valid | 500 | 0 | 0 | 0 | 100.0% |
| reasoning | metrics_recomputed | 500 | 0 | 0 | 0 | 100.0% |
| reasoning | proposed_tests_complete | 128 | 1 | 0 | 371 | 99.2% |
| reasoning | single_element_credit | 500 | 0 | 0 | 0 | 100.0% |
| reasoning | statuses_correct | 500 | 0 | 0 | 0 | 100.0% |
| reasoning | timestamps_exist | 25 | 0 | 0 | 475 | 100.0% |
| decision | budget_reconciles | 500 | 0 | 0 | 0 | 100.0% |
| decision | caps_respected | 500 | 0 | 0 | 0 | 100.0% |
| decision | eligible_scopes | 500 | 0 | 0 | 0 | 100.0% |
| decision | funded_pass_limit | 500 | 0 | 0 | 0 | 100.0% |
| decision | output_contract | 500 | 0 | 0 | 0 | 100.0% |
| decision | plan_consistent_with_metrics | 500 | 0 | 0 | 0 | 100.0% |
| decision | ranking_sane | 500 | 0 | 0 | 0 | 100.0% |

## Sample scoring against dataset/sample_output.csv

Scored file: `code/artifacts/sample_run_llm.csv`.

| Measure | Value | Detail |
| --- | ---: | --- |
| Sample cases scored | 37/37 | rows present in the run |
| Allocation exact match (ad, scope, amount) | 100.0% | 37/37 |
| Unallocated budget match | 100.0% | 37/37 |
| Allocation and unallocated both match | 100.0% | 37/37 |
| Expected metric entries found (ad+scope) | 100.0% | 270/270 |
| Primary value within 0.01 | 100.0% | 270/270 |
| Primary status agrees | 100.0% | 270/270 |
| Secondary value within 0.01 | 100.0% | 270/270 |
| Secondary status agrees | 100.0% | 270/270 |
| meets_limit agrees | 100.0% | 270/270 |
| Cases with every expected metric matching | 100.0% | 37/37 |
| Analyzed comparison recall | 100.0% | 2/2 |
| Analyzed comparison precision | 100.0% | 2/2 |
| Proposed test present when expected | 100.0% | 7/7 |
| Creative recommendation present when expected | 100.0% | 7/7 |
| Creative recommendation given when not expected | 0.0% | 0/30 |
| Evidence source_id recall (micro) | 94.8% | 713/752 |
| Evidence source_id precision (micro) | 99.3% | 713/718 |
| Evidence source_id recall (mean per case) | 92.9% | 37 cases |

## Top failure and warning reasons

| Level | Check | Reason pattern | Cases |
| --- | --- | --- | ---: |
| WARN | reasoning/proposed_tests_complete | the request asks about a test but none is proposed | 1 |

## Methodology

Every check recomputes from the dataset through the agent's own `DataStore`, `metrics` and `optimizer` modules and compares the result with what `output.csv` claims. A record is visible only when `reported_on <= as_of`. The verdict is FAIL if any check fails, WARN if any warns, else PASS.

**Evidence**

- `retrieval_traced`: the case trace shows tool calls that retrieved the campaign brief and the case scopes. Skipped when no traces exist (offline run); a warning when other cases have traces but this one does not.
- `sources_exist`: every cited `source_id` (evidence refs, creative `source_id`, comparison IDs) resolves to a real record.
- `visible_by_as_of`: each cited record was reported on or before the request's `as_of`.
- `records_in_case`: cited reports, deliveries, limits, segments and comparisons belong to this case's scopes or campaign (peer benchmark records of the same campaign are allowed).
- `funded_pairs_cite_reports`: for each funded (ad, scope) the plan cites the outcome reports behind it (fail if none; warn if some are missing) and its secondary reports (warn if none).

**Reasoning**

- `metrics_recomputed`: each `decision_metrics` entry is recomputed from the pooled deliveries. Primary and secondary values must agree within 0.01, and the stated operator and limit must equal the request's. A net-value objective whose unit value appears only in the question text is not recomputed. A funded pair with no metrics entry fails.
- `statuses_correct`: pending or unavailable results are not reported as confirmed, and `meets_limit` agrees with the recomputed result.
- `comparisons_valid`: analyzed comparisons use a real, visible comparison ID whose deliveries belong to the case, with at least two recorded arms. A warning lists visible case comparisons the plan did not analyze.
- `single_element_credit` (warning only): the finding credits one cause ("because", "due to", ...) while the design varies several elements or the dataset notes an extra difference.
- `proposed_tests_complete`: a proposed test has two arms, `varied`, `held_fixed`, `decision_rule` and a null comparison ID. When the request gives prices it must carry `estimated_cost_usd`, `available_for_test_usd` (equal to the unallocated budget) and a consistent `fits_budget`; a stated deadline expects `fits_deadline`.
- `timestamps_exist`: creative references like `00:03-00:04` fall inside the recorded video segment range of that ad, and a cited segment belongs to the same ad.

**Decision**

- `eligible_scopes`, `caps_respected`, `budget_reconciles`, `funded_pass_limit`, `output_contract`: the deterministic validator rules (eligible scopes of this case only, scope and ad caps in force at `as_of`, allocations plus unallocated equal the budget, every funded pair is confirmed and meets the secondary limit, well-formed row).
- `plan_consistent_with_metrics`: the plan's own metrics show a confirmed pass for each funded pair.
- `ranking_sane` (warning only): no funded pair scores below an unfunded eligible, limit-passing pair that still has ad-cap and scope room, unless the trace shows applied overrides.

## Per-case verdicts

| case_id | Verdict | Reason | Steps (tools, LLM calls, overrides, fallbacks) |
| --- | --- | --- | --- |
| case_36 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_37 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_38 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_41 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex6, get_request, get_scope_performance, get_video_segmentsx4, list_case_scopes; llm call... |
| case_43 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_44 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_46 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_47 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_48 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_49 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_50 | PASS | all checks passed | tools: estimate_test_cost, get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_c... |
| case_52 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_54 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_55 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_57 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_58 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_59 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_60 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_61 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex6, get_request, get_scope_performance, get_video_segmentsx4, list_case_scopes; llm call... |
| case_62 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_63 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_64 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_65 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_67 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_68 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_peer_benchmarks, get_request, get_scope_performance, get_video_segmentsx3, list_... |
| case_70 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_71 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_72 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex6, get_peer_benchmarksx2, get_request, get_scope_performance, get_video_segmentsx3, lis... |
| case_73 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_74 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_75 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_76 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_77 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_78 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_80 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex6, get_request, get_scope_performance, get_video_segmentsx4, list_case_scopes; llm call... |
| case_81 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_82 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_83 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_85 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_86 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_87 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_88 | PASS | all checks passed | tools: estimate_test_cost, get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_c... |
| case_89 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_90 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_91 | PASS | all checks passed | tools: estimate_test_cost, get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_c... |
| case_93 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_94 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_99 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_100 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_101 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_102 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_103 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_106 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex6, get_peer_benchmarksx2, get_request, get_scope_performance, get_video_segmentsx3, lis... |
| case_107 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_109 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_111 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_112 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_113 | PASS | all checks passed | tools: estimate_test_cost, get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_c... |
| case_114 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_115 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_116 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_117 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_118 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_119 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_121 | PASS | all checks passed | tools: estimate_test_cost, get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_c... |
| case_122 | PASS | all checks passed | tools: estimate_test_cost, get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_c... |
| case_123 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_124 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_126 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_127 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_128 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_129 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_131 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_peer_benchmarks, get_request, get_scope_performance, get_video_segmentsx3, list_... |
| case_132 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex6, get_request, get_scope_performance, get_video_segmentsx4, list_case_scopes; llm call... |
| case_133 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_134 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_135 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_138 | PASS | all checks passed | tools: estimate_test_cost, get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_c... |
| case_139 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_140 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_141 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_142 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_143 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_145 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_147 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_148 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_149 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_150 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_151 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_152 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_153 | PASS | all checks passed | tools: estimate_test_cost, get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_c... |
| case_155 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_156 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_157 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex6, get_request, get_scope_performance, get_video_segmentsx4, list_case_scopes; llm call... |
| case_158 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_160 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_peer_benchmarks, get_request, get_scope_performance, get_video_segmentsx3, list_... |
| case_161 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_162 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex6, get_request, get_scope_performance, get_video_segmentsx4, list_case_scopes; llm call... |
| case_164 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_165 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_166 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_168 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_169 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_170 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex6, get_peer_benchmarksx2, get_request, get_scope_performance, get_video_segmentsx3, lis... |
| case_171 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex6, get_request, get_scope_performance, get_video_segmentsx4, list_case_scopes; llm call... |
| case_172 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_173 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_175 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_176 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_peer_benchmarks, get_request, get_scope_performance, get_video_segmentsx3, list_... |
| case_177 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_178 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_179 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_180 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_182 | PASS | all checks passed | tools: estimate_test_cost, get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_c... |
| case_183 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_184 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_188 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_189 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_190 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_peer_benchmarks, get_request, get_scope_performance, get_video_segmentsx3, list_... |
| case_191 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_192 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex6, get_request, get_scope_performance, get_video_segmentsx4, list_case_scopes; llm call... |
| case_193 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_peer_benchmarks, get_request, get_scope_performance, get_video_segmentsx3, list_... |
| case_195 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex6, get_request, get_scope_performance, get_video_segmentsx4, list_case_scopes; llm call... |
| case_196 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_197 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_198 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_199 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_200 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_201 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_202 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_205 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex6, get_request, get_scope_performance, get_video_segmentsx4, list_case_scopes; llm call... |
| case_207 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_208 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_209 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_210 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_211 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_212 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_213 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_214 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_215 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_216 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_217 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_218 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_219 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_221 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_222 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_224 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex6, get_request, get_scope_performance, get_video_segmentsx4, list_case_scopes; llm call... |
| case_225 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_226 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_227 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_228 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_229 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_peer_benchmarks, get_request, get_scope_performance, get_video_segmentsx3, list_... |
| case_231 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_232 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_233 | PASS | all checks passed | tools: estimate_test_cost, get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_c... |
| case_234 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_235 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_236 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_237 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_238 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_240 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_241 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_242 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex6, get_request, get_scope_performance, get_video_segmentsx4, list_case_scopes; llm call... |
| case_243 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_244 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_245 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_246 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_247 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_249 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex6, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_250 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_251 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_253 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_254 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_255 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_256 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_257 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex6, get_request, get_scope_performance, get_video_segmentsx4, list_case_scopes; llm call... |
| case_258 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_260 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_261 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_263 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_264 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_265 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_266 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_267 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex6, get_request, get_scope_performance, get_video_segmentsx4, list_case_scopes; llm call... |
| case_268 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_270 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_272 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_273 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_274 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_275 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex6, get_peer_benchmarksx2, get_request, get_scope_performance, get_video_segmentsx3, lis... |
| case_276 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex6, get_request, get_scope_performance, get_video_segmentsx4, list_case_scopes; llm call... |
| case_277 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_281 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_282 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_283 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_peer_benchmarks, get_request, get_scope_performance, get_video_segmentsx3, list_... |
| case_285 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_287 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_288 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_289 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_290 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_291 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_293 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_294 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_295 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_296 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_297 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_298 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_299 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_300 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex6, get_peer_benchmarksx2, get_request, get_scope_performance, get_video_segmentsx3, lis... |
| case_302 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_303 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_304 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx2, list_case_scopes; llm call... |
| case_305 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_306 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_307 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_308 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_309 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_311 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_312 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_313 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_314 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_315 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_316 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_317 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_318 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_319 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex6, get_request, get_scope_performance, get_video_segmentsx4, list_case_scopes; llm call... |
| case_320 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_322 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_323 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_325 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_326 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex6, get_request, get_scope_performance, get_video_segmentsx4, list_case_scopes; llm call... |
| case_327 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_328 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_329 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_330 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_331 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex6, get_peer_benchmarksx2, get_request, get_scope_performance, get_video_segmentsx3, lis... |
| case_332 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_333 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_334 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_335 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_336 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_337 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_339 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_340 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_342 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_343 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_346 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_347 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_348 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_349 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_350 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_351 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_352 | PASS | all checks passed | tools: estimate_test_cost, get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_c... |
| case_353 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_354 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_355 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_358 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_359 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex6, get_peer_benchmarksx2, get_request, get_scope_performance, get_video_segmentsx3, lis... |
| case_360 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_361 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_362 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_364 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_365 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_366 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_367 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_370 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_371 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex6, get_peer_benchmarksx2, get_request, get_scope_performance, get_video_segmentsx3, lis... |
| case_372 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_374 | PASS | all checks passed | tools: estimate_test_cost, get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_c... |
| case_375 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_376 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_377 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_peer_benchmarks, get_request, get_scope_performance, get_video_segmentsx3, list_... |
| case_378 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_379 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_380 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_382 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_383 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_384 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_peer_benchmarks, get_request, get_scope_performance, get_video_segmentsx3, list_... |
| case_385 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_386 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_387 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_388 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_389 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_390 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_391 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_392 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_393 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_394 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex6, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_395 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_396 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_397 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_398 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_399 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_400 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_401 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_402 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex6, get_request, get_scope_performance, get_video_segmentsx4, list_case_scopes; llm call... |
| case_404 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_406 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_407 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex6, get_request, get_scope_performance, get_video_segmentsx4, list_case_scopes; llm call... |
| case_408 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_409 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_411 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_412 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_413 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_414 | PASS | all checks passed | tools: estimate_test_cost, get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_c... |
| case_415 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_416 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_417 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_418 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_419 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_421 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_422 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_423 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_424 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex6, get_request, get_scope_performance, get_video_segmentsx4, list_case_scopes; llm call... |
| case_425 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_426 | PASS | all checks passed | tools: estimate_test_cost, get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_c... |
| case_427 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_429 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_430 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_431 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_432 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_433 | PASS | all checks passed | tools: estimate_test_cost, get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_c... |
| case_434 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_435 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_436 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_437 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_438 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_440 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_441 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_442 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_443 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_444 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_446 | PASS | all checks passed | tools: estimate_test_cost, get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_c... |
| case_447 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_448 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_449 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_450 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_451 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex6, get_request, get_scope_performance, get_video_segmentsx4, list_case_scopes; llm call... |
| case_452 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx2, list_case_scopes; llm call... |
| case_453 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_454 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_455 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_456 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_457 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_458 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_459 | PASS | all checks passed | tools: estimate_test_cost, get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_c... |
| case_460 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_461 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_462 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_463 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_464 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_465 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex6, get_request, get_scope_performance, get_video_segmentsx4, list_case_scopes; llm call... |
| case_466 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_467 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_468 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_469 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_470 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_471 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_472 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_473 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_474 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_477 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_479 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_480 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_481 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_482 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_483 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_484 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_485 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_486 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_487 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_488 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_490 | PASS | all checks passed | tools: estimate_test_cost, get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_c... |
| case_491 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_492 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_494 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_peer_benchmarks, get_request, get_scope_performance, get_video_segmentsx3, list_... |
| case_495 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_497 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_498 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_499 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_500 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_501 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_502 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_503 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_505 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_507 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_510 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_512 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_513 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_514 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_515 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_516 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_517 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_518 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_519 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_520 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_521 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_522 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_523 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_525 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_526 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_528 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_529 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_531 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex6, get_request, get_scope_performance, get_video_segmentsx4, list_case_scopes; llm call... |
| case_532 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_533 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex6, get_request, get_scope_performance, get_video_segmentsx4, list_case_scopes; llm call... |
| case_534 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_535 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_536 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_537 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_538 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_539 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_541 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_542 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_543 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_544 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_545 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_546 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_547 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_548 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_550 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_551 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_552 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_553 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_554 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_555 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_556 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_557 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_559 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_561 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx2, list_case_scopes; llm call... |
| case_562 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_565 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_567 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_568 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_569 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_570 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_571 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_572 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_573 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_574 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_575 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_576 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_577 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_578 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_579 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex6, get_request, get_scope_performance, get_video_segmentsx4, list_case_scopes; llm call... |
| case_580 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_581 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex6, get_request, get_scope_performance, get_video_segmentsx4, list_case_scopes; llm call... |
| case_582 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_584 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_585 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_586 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_587 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_588 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_589 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_590 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_591 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_592 | PASS | all checks passed | tools: estimate_test_cost, get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_c... |
| case_593 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_595 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex6, get_request, get_scope_performance, get_video_segmentsx4, list_case_scopes; llm call... |
| case_596 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_597 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_598 | PASS | all checks passed | tools: estimate_test_cost, get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_c... |
| case_599 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex6, get_request, get_scope_performance, get_video_segmentsx4, list_case_scopes; llm call... |
| case_600 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex6, get_request, get_scope_performance, get_video_segmentsx4, list_case_scopes; llm call... |
| case_601 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_peer_benchmarks, get_request, get_scope_performance, get_video_segmentsx3, list_... |
| case_602 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_603 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_604 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_605 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_606 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_607 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_608 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_609 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_610 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_611 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_612 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_613 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_614 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_617 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_618 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex6, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_619 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_620 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_621 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_622 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_624 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_625 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_626 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_627 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_628 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex6, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_629 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_631 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex6, get_request, get_scope_performance, get_video_segmentsx4, list_case_scopes; llm call... |
| case_632 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex6, get_request, get_scope_performance, get_video_segmentsx4, list_case_scopes; llm call... |
| case_634 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex3, get_request, get_scope_performance, get_video_segments, list_case_scopes; llm calls:... |
| case_635 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex4, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_638 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_639 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_640 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_641 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_642 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
| case_643 | PASS | all checks passed | tools: get_ab_tests, get_ad_limits, get_brief, get_creativex5, get_request, get_scope_performance, get_video_segmentsx3, list_case_scopes; llm call... |
