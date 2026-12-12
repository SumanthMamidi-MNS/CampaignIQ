# Evaluation report

## Summary

Scored requests: 500. Traces found: 0.

| Verdict | Cases | Share |
| --- | ---: | ---: |
| PASS | 414 | 82.8% |
| WARN | 86 | 17.2% |
| FAIL | 0 | 0.0% |

PASS means every check passed. WARN means no check failed but at least one raised a warning. FAIL means at least one check failed.

Run notes:

- no traces found; evidence-retrieval checks were skipped (run the LLM agent to generate them)

## Check pass rates

| Group | Check | Pass | Warn | Fail | Skipped | Pass rate (of applicable) |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| evidence | funded_pairs_cite_reports | 500 | 0 | 0 | 0 | 100.0% |
| evidence | records_in_case | 500 | 0 | 0 | 0 | 100.0% |
| evidence | retrieval_traced | 0 | 0 | 0 | 500 | n/a |
| evidence | sources_exist | 500 | 0 | 0 | 0 | 100.0% |
| evidence | visible_by_as_of | 500 | 0 | 0 | 0 | 100.0% |
| reasoning | comparisons_valid | 500 | 0 | 0 | 0 | 100.0% |
| reasoning | metrics_recomputed | 500 | 0 | 0 | 0 | 100.0% |
| reasoning | proposed_tests_complete | 0 | 86 | 0 | 414 | 0.0% |
| reasoning | single_element_credit | 500 | 0 | 0 | 0 | 100.0% |
| reasoning | statuses_correct | 500 | 0 | 0 | 0 | 100.0% |
| reasoning | timestamps_exist | 0 | 0 | 0 | 500 | n/a |
| decision | budget_reconciles | 500 | 0 | 0 | 0 | 100.0% |
| decision | caps_respected | 500 | 0 | 0 | 0 | 100.0% |
| decision | eligible_scopes | 500 | 0 | 0 | 0 | 100.0% |
| decision | funded_pass_limit | 500 | 0 | 0 | 0 | 100.0% |
| decision | output_contract | 500 | 0 | 0 | 0 | 100.0% |
| decision | plan_consistent_with_metrics | 500 | 0 | 0 | 0 | 100.0% |
| decision | ranking_sane | 500 | 0 | 0 | 0 | 100.0% |

## Sample scoring against dataset/sample_output.csv

Scored file: `code/artifacts/sample_run.csv`.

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
| Proposed test present when expected | 0.0% | 0/7 |
| Creative recommendation present when expected | 0.0% | 0/7 |
| Creative recommendation given when not expected | 0.0% | 0/30 |
| Evidence source_id recall (micro) | 94.4% | 710/752 |
| Evidence source_id precision (micro) | 99.4% | 710/714 |
| Evidence source_id recall (mean per case) | 92.1% | 37 cases |

## Top failure and warning reasons

| Level | Check | Reason pattern | Cases |
| --- | --- | --- | ---: |
| WARN | reasoning/proposed_tests_complete | the request asks about a test but none is proposed | 86 |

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
| case_36 | PASS | all checks passed | no trace |
| case_37 | PASS | all checks passed | no trace |
| case_38 | PASS | all checks passed | no trace |
| case_41 | PASS | all checks passed | no trace |
| case_43 | PASS | all checks passed | no trace |
| case_44 | PASS | all checks passed | no trace |
| case_46 | PASS | all checks passed | no trace |
| case_47 | PASS | all checks passed | no trace |
| case_48 | PASS | all checks passed | no trace |
| case_49 | PASS | all checks passed | no trace |
| case_50 | PASS | all checks passed | no trace |
| case_52 | PASS | all checks passed | no trace |
| case_54 | PASS | all checks passed | no trace |
| case_55 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_57 | PASS | all checks passed | no trace |
| case_58 | PASS | all checks passed | no trace |
| case_59 | PASS | all checks passed | no trace |
| case_60 | PASS | all checks passed | no trace |
| case_61 | PASS | all checks passed | no trace |
| case_62 | PASS | all checks passed | no trace |
| case_63 | PASS | all checks passed | no trace |
| case_64 | PASS | all checks passed | no trace |
| case_65 | PASS | all checks passed | no trace |
| case_67 | PASS | all checks passed | no trace |
| case_68 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_70 | PASS | all checks passed | no trace |
| case_71 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_72 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_73 | PASS | all checks passed | no trace |
| case_74 | PASS | all checks passed | no trace |
| case_75 | PASS | all checks passed | no trace |
| case_76 | PASS | all checks passed | no trace |
| case_77 | PASS | all checks passed | no trace |
| case_78 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_80 | PASS | all checks passed | no trace |
| case_81 | PASS | all checks passed | no trace |
| case_82 | PASS | all checks passed | no trace |
| case_83 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_85 | PASS | all checks passed | no trace |
| case_86 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_87 | PASS | all checks passed | no trace |
| case_88 | PASS | all checks passed | no trace |
| case_89 | PASS | all checks passed | no trace |
| case_90 | PASS | all checks passed | no trace |
| case_91 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_93 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_94 | PASS | all checks passed | no trace |
| case_99 | PASS | all checks passed | no trace |
| case_100 | PASS | all checks passed | no trace |
| case_101 | PASS | all checks passed | no trace |
| case_102 | PASS | all checks passed | no trace |
| case_103 | PASS | all checks passed | no trace |
| case_106 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_107 | PASS | all checks passed | no trace |
| case_109 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_111 | PASS | all checks passed | no trace |
| case_112 | PASS | all checks passed | no trace |
| case_113 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_114 | PASS | all checks passed | no trace |
| case_115 | PASS | all checks passed | no trace |
| case_116 | PASS | all checks passed | no trace |
| case_117 | PASS | all checks passed | no trace |
| case_118 | PASS | all checks passed | no trace |
| case_119 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_121 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_122 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_123 | PASS | all checks passed | no trace |
| case_124 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_126 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_127 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_128 | PASS | all checks passed | no trace |
| case_129 | PASS | all checks passed | no trace |
| case_131 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_132 | PASS | all checks passed | no trace |
| case_133 | PASS | all checks passed | no trace |
| case_134 | PASS | all checks passed | no trace |
| case_135 | PASS | all checks passed | no trace |
| case_138 | PASS | all checks passed | no trace |
| case_139 | PASS | all checks passed | no trace |
| case_140 | PASS | all checks passed | no trace |
| case_141 | PASS | all checks passed | no trace |
| case_142 | PASS | all checks passed | no trace |
| case_143 | PASS | all checks passed | no trace |
| case_145 | PASS | all checks passed | no trace |
| case_147 | PASS | all checks passed | no trace |
| case_148 | PASS | all checks passed | no trace |
| case_149 | PASS | all checks passed | no trace |
| case_150 | PASS | all checks passed | no trace |
| case_151 | PASS | all checks passed | no trace |
| case_152 | PASS | all checks passed | no trace |
| case_153 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_155 | PASS | all checks passed | no trace |
| case_156 | PASS | all checks passed | no trace |
| case_157 | PASS | all checks passed | no trace |
| case_158 | PASS | all checks passed | no trace |
| case_160 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_161 | PASS | all checks passed | no trace |
| case_162 | PASS | all checks passed | no trace |
| case_164 | PASS | all checks passed | no trace |
| case_165 | PASS | all checks passed | no trace |
| case_166 | PASS | all checks passed | no trace |
| case_168 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_169 | PASS | all checks passed | no trace |
| case_170 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_171 | PASS | all checks passed | no trace |
| case_172 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_173 | PASS | all checks passed | no trace |
| case_175 | PASS | all checks passed | no trace |
| case_176 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_177 | PASS | all checks passed | no trace |
| case_178 | PASS | all checks passed | no trace |
| case_179 | PASS | all checks passed | no trace |
| case_180 | PASS | all checks passed | no trace |
| case_182 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_183 | PASS | all checks passed | no trace |
| case_184 | PASS | all checks passed | no trace |
| case_188 | PASS | all checks passed | no trace |
| case_189 | PASS | all checks passed | no trace |
| case_190 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_191 | PASS | all checks passed | no trace |
| case_192 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_193 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_195 | PASS | all checks passed | no trace |
| case_196 | PASS | all checks passed | no trace |
| case_197 | PASS | all checks passed | no trace |
| case_198 | PASS | all checks passed | no trace |
| case_199 | PASS | all checks passed | no trace |
| case_200 | PASS | all checks passed | no trace |
| case_201 | PASS | all checks passed | no trace |
| case_202 | PASS | all checks passed | no trace |
| case_205 | PASS | all checks passed | no trace |
| case_207 | PASS | all checks passed | no trace |
| case_208 | PASS | all checks passed | no trace |
| case_209 | PASS | all checks passed | no trace |
| case_210 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_211 | PASS | all checks passed | no trace |
| case_212 | PASS | all checks passed | no trace |
| case_213 | PASS | all checks passed | no trace |
| case_214 | PASS | all checks passed | no trace |
| case_215 | PASS | all checks passed | no trace |
| case_216 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_217 | PASS | all checks passed | no trace |
| case_218 | PASS | all checks passed | no trace |
| case_219 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_221 | PASS | all checks passed | no trace |
| case_222 | PASS | all checks passed | no trace |
| case_224 | PASS | all checks passed | no trace |
| case_225 | PASS | all checks passed | no trace |
| case_226 | PASS | all checks passed | no trace |
| case_227 | PASS | all checks passed | no trace |
| case_228 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_229 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_231 | PASS | all checks passed | no trace |
| case_232 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_233 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_234 | PASS | all checks passed | no trace |
| case_235 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_236 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_237 | PASS | all checks passed | no trace |
| case_238 | PASS | all checks passed | no trace |
| case_240 | PASS | all checks passed | no trace |
| case_241 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_242 | PASS | all checks passed | no trace |
| case_243 | PASS | all checks passed | no trace |
| case_244 | PASS | all checks passed | no trace |
| case_245 | PASS | all checks passed | no trace |
| case_246 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_247 | PASS | all checks passed | no trace |
| case_249 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_250 | PASS | all checks passed | no trace |
| case_251 | PASS | all checks passed | no trace |
| case_253 | PASS | all checks passed | no trace |
| case_254 | PASS | all checks passed | no trace |
| case_255 | PASS | all checks passed | no trace |
| case_256 | PASS | all checks passed | no trace |
| case_257 | PASS | all checks passed | no trace |
| case_258 | PASS | all checks passed | no trace |
| case_260 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_261 | PASS | all checks passed | no trace |
| case_263 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_264 | PASS | all checks passed | no trace |
| case_265 | PASS | all checks passed | no trace |
| case_266 | PASS | all checks passed | no trace |
| case_267 | PASS | all checks passed | no trace |
| case_268 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_270 | PASS | all checks passed | no trace |
| case_272 | PASS | all checks passed | no trace |
| case_273 | PASS | all checks passed | no trace |
| case_274 | PASS | all checks passed | no trace |
| case_275 | PASS | all checks passed | no trace |
| case_276 | PASS | all checks passed | no trace |
| case_277 | PASS | all checks passed | no trace |
| case_281 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_282 | PASS | all checks passed | no trace |
| case_283 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_285 | PASS | all checks passed | no trace |
| case_287 | PASS | all checks passed | no trace |
| case_288 | PASS | all checks passed | no trace |
| case_289 | PASS | all checks passed | no trace |
| case_290 | PASS | all checks passed | no trace |
| case_291 | PASS | all checks passed | no trace |
| case_293 | PASS | all checks passed | no trace |
| case_294 | PASS | all checks passed | no trace |
| case_295 | PASS | all checks passed | no trace |
| case_296 | PASS | all checks passed | no trace |
| case_297 | PASS | all checks passed | no trace |
| case_298 | PASS | all checks passed | no trace |
| case_299 | PASS | all checks passed | no trace |
| case_300 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_302 | PASS | all checks passed | no trace |
| case_303 | PASS | all checks passed | no trace |
| case_304 | PASS | all checks passed | no trace |
| case_305 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_306 | PASS | all checks passed | no trace |
| case_307 | PASS | all checks passed | no trace |
| case_308 | PASS | all checks passed | no trace |
| case_309 | PASS | all checks passed | no trace |
| case_311 | PASS | all checks passed | no trace |
| case_312 | PASS | all checks passed | no trace |
| case_313 | PASS | all checks passed | no trace |
| case_314 | PASS | all checks passed | no trace |
| case_315 | PASS | all checks passed | no trace |
| case_316 | PASS | all checks passed | no trace |
| case_317 | PASS | all checks passed | no trace |
| case_318 | PASS | all checks passed | no trace |
| case_319 | PASS | all checks passed | no trace |
| case_320 | PASS | all checks passed | no trace |
| case_322 | PASS | all checks passed | no trace |
| case_323 | PASS | all checks passed | no trace |
| case_325 | PASS | all checks passed | no trace |
| case_326 | PASS | all checks passed | no trace |
| case_327 | PASS | all checks passed | no trace |
| case_328 | PASS | all checks passed | no trace |
| case_329 | PASS | all checks passed | no trace |
| case_330 | PASS | all checks passed | no trace |
| case_331 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_332 | PASS | all checks passed | no trace |
| case_333 | PASS | all checks passed | no trace |
| case_334 | PASS | all checks passed | no trace |
| case_335 | PASS | all checks passed | no trace |
| case_336 | PASS | all checks passed | no trace |
| case_337 | PASS | all checks passed | no trace |
| case_339 | PASS | all checks passed | no trace |
| case_340 | PASS | all checks passed | no trace |
| case_342 | PASS | all checks passed | no trace |
| case_343 | PASS | all checks passed | no trace |
| case_346 | PASS | all checks passed | no trace |
| case_347 | PASS | all checks passed | no trace |
| case_348 | PASS | all checks passed | no trace |
| case_349 | PASS | all checks passed | no trace |
| case_350 | PASS | all checks passed | no trace |
| case_351 | PASS | all checks passed | no trace |
| case_352 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_353 | PASS | all checks passed | no trace |
| case_354 | PASS | all checks passed | no trace |
| case_355 | PASS | all checks passed | no trace |
| case_358 | PASS | all checks passed | no trace |
| case_359 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_360 | PASS | all checks passed | no trace |
| case_361 | PASS | all checks passed | no trace |
| case_362 | PASS | all checks passed | no trace |
| case_364 | PASS | all checks passed | no trace |
| case_365 | PASS | all checks passed | no trace |
| case_366 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_367 | PASS | all checks passed | no trace |
| case_370 | PASS | all checks passed | no trace |
| case_371 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_372 | PASS | all checks passed | no trace |
| case_374 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_375 | PASS | all checks passed | no trace |
| case_376 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_377 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_378 | PASS | all checks passed | no trace |
| case_379 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_380 | PASS | all checks passed | no trace |
| case_382 | PASS | all checks passed | no trace |
| case_383 | PASS | all checks passed | no trace |
| case_384 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_385 | PASS | all checks passed | no trace |
| case_386 | PASS | all checks passed | no trace |
| case_387 | PASS | all checks passed | no trace |
| case_388 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_389 | PASS | all checks passed | no trace |
| case_390 | PASS | all checks passed | no trace |
| case_391 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_392 | PASS | all checks passed | no trace |
| case_393 | PASS | all checks passed | no trace |
| case_394 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_395 | PASS | all checks passed | no trace |
| case_396 | PASS | all checks passed | no trace |
| case_397 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_398 | PASS | all checks passed | no trace |
| case_399 | PASS | all checks passed | no trace |
| case_400 | PASS | all checks passed | no trace |
| case_401 | PASS | all checks passed | no trace |
| case_402 | PASS | all checks passed | no trace |
| case_404 | PASS | all checks passed | no trace |
| case_406 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_407 | PASS | all checks passed | no trace |
| case_408 | PASS | all checks passed | no trace |
| case_409 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_411 | PASS | all checks passed | no trace |
| case_412 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_413 | PASS | all checks passed | no trace |
| case_414 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_415 | PASS | all checks passed | no trace |
| case_416 | PASS | all checks passed | no trace |
| case_417 | PASS | all checks passed | no trace |
| case_418 | PASS | all checks passed | no trace |
| case_419 | PASS | all checks passed | no trace |
| case_421 | PASS | all checks passed | no trace |
| case_422 | PASS | all checks passed | no trace |
| case_423 | PASS | all checks passed | no trace |
| case_424 | PASS | all checks passed | no trace |
| case_425 | PASS | all checks passed | no trace |
| case_426 | PASS | all checks passed | no trace |
| case_427 | PASS | all checks passed | no trace |
| case_429 | PASS | all checks passed | no trace |
| case_430 | PASS | all checks passed | no trace |
| case_431 | PASS | all checks passed | no trace |
| case_432 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_433 | PASS | all checks passed | no trace |
| case_434 | PASS | all checks passed | no trace |
| case_435 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_436 | PASS | all checks passed | no trace |
| case_437 | PASS | all checks passed | no trace |
| case_438 | PASS | all checks passed | no trace |
| case_440 | PASS | all checks passed | no trace |
| case_441 | PASS | all checks passed | no trace |
| case_442 | PASS | all checks passed | no trace |
| case_443 | PASS | all checks passed | no trace |
| case_444 | PASS | all checks passed | no trace |
| case_446 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_447 | PASS | all checks passed | no trace |
| case_448 | PASS | all checks passed | no trace |
| case_449 | PASS | all checks passed | no trace |
| case_450 | PASS | all checks passed | no trace |
| case_451 | PASS | all checks passed | no trace |
| case_452 | PASS | all checks passed | no trace |
| case_453 | PASS | all checks passed | no trace |
| case_454 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_455 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_456 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_457 | PASS | all checks passed | no trace |
| case_458 | PASS | all checks passed | no trace |
| case_459 | PASS | all checks passed | no trace |
| case_460 | PASS | all checks passed | no trace |
| case_461 | PASS | all checks passed | no trace |
| case_462 | PASS | all checks passed | no trace |
| case_463 | PASS | all checks passed | no trace |
| case_464 | PASS | all checks passed | no trace |
| case_465 | PASS | all checks passed | no trace |
| case_466 | PASS | all checks passed | no trace |
| case_467 | PASS | all checks passed | no trace |
| case_468 | PASS | all checks passed | no trace |
| case_469 | PASS | all checks passed | no trace |
| case_470 | PASS | all checks passed | no trace |
| case_471 | PASS | all checks passed | no trace |
| case_472 | PASS | all checks passed | no trace |
| case_473 | PASS | all checks passed | no trace |
| case_474 | PASS | all checks passed | no trace |
| case_477 | PASS | all checks passed | no trace |
| case_479 | PASS | all checks passed | no trace |
| case_480 | PASS | all checks passed | no trace |
| case_481 | PASS | all checks passed | no trace |
| case_482 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_483 | PASS | all checks passed | no trace |
| case_484 | PASS | all checks passed | no trace |
| case_485 | PASS | all checks passed | no trace |
| case_486 | PASS | all checks passed | no trace |
| case_487 | PASS | all checks passed | no trace |
| case_488 | PASS | all checks passed | no trace |
| case_490 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_491 | PASS | all checks passed | no trace |
| case_492 | PASS | all checks passed | no trace |
| case_494 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_495 | PASS | all checks passed | no trace |
| case_497 | PASS | all checks passed | no trace |
| case_498 | PASS | all checks passed | no trace |
| case_499 | PASS | all checks passed | no trace |
| case_500 | PASS | all checks passed | no trace |
| case_501 | PASS | all checks passed | no trace |
| case_502 | PASS | all checks passed | no trace |
| case_503 | PASS | all checks passed | no trace |
| case_505 | PASS | all checks passed | no trace |
| case_507 | PASS | all checks passed | no trace |
| case_510 | PASS | all checks passed | no trace |
| case_512 | PASS | all checks passed | no trace |
| case_513 | PASS | all checks passed | no trace |
| case_514 | PASS | all checks passed | no trace |
| case_515 | PASS | all checks passed | no trace |
| case_516 | PASS | all checks passed | no trace |
| case_517 | PASS | all checks passed | no trace |
| case_518 | PASS | all checks passed | no trace |
| case_519 | PASS | all checks passed | no trace |
| case_520 | PASS | all checks passed | no trace |
| case_521 | PASS | all checks passed | no trace |
| case_522 | PASS | all checks passed | no trace |
| case_523 | PASS | all checks passed | no trace |
| case_525 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_526 | PASS | all checks passed | no trace |
| case_528 | PASS | all checks passed | no trace |
| case_529 | PASS | all checks passed | no trace |
| case_531 | PASS | all checks passed | no trace |
| case_532 | PASS | all checks passed | no trace |
| case_533 | PASS | all checks passed | no trace |
| case_534 | PASS | all checks passed | no trace |
| case_535 | PASS | all checks passed | no trace |
| case_536 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_537 | PASS | all checks passed | no trace |
| case_538 | PASS | all checks passed | no trace |
| case_539 | PASS | all checks passed | no trace |
| case_541 | PASS | all checks passed | no trace |
| case_542 | PASS | all checks passed | no trace |
| case_543 | PASS | all checks passed | no trace |
| case_544 | PASS | all checks passed | no trace |
| case_545 | PASS | all checks passed | no trace |
| case_546 | PASS | all checks passed | no trace |
| case_547 | PASS | all checks passed | no trace |
| case_548 | PASS | all checks passed | no trace |
| case_550 | PASS | all checks passed | no trace |
| case_551 | PASS | all checks passed | no trace |
| case_552 | PASS | all checks passed | no trace |
| case_553 | PASS | all checks passed | no trace |
| case_554 | PASS | all checks passed | no trace |
| case_555 | PASS | all checks passed | no trace |
| case_556 | PASS | all checks passed | no trace |
| case_557 | PASS | all checks passed | no trace |
| case_559 | PASS | all checks passed | no trace |
| case_561 | PASS | all checks passed | no trace |
| case_562 | PASS | all checks passed | no trace |
| case_565 | PASS | all checks passed | no trace |
| case_567 | PASS | all checks passed | no trace |
| case_568 | PASS | all checks passed | no trace |
| case_569 | PASS | all checks passed | no trace |
| case_570 | PASS | all checks passed | no trace |
| case_571 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_572 | PASS | all checks passed | no trace |
| case_573 | PASS | all checks passed | no trace |
| case_574 | PASS | all checks passed | no trace |
| case_575 | PASS | all checks passed | no trace |
| case_576 | PASS | all checks passed | no trace |
| case_577 | PASS | all checks passed | no trace |
| case_578 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_579 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_580 | PASS | all checks passed | no trace |
| case_581 | PASS | all checks passed | no trace |
| case_582 | PASS | all checks passed | no trace |
| case_584 | PASS | all checks passed | no trace |
| case_585 | PASS | all checks passed | no trace |
| case_586 | PASS | all checks passed | no trace |
| case_587 | PASS | all checks passed | no trace |
| case_588 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_589 | PASS | all checks passed | no trace |
| case_590 | PASS | all checks passed | no trace |
| case_591 | PASS | all checks passed | no trace |
| case_592 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_593 | PASS | all checks passed | no trace |
| case_595 | PASS | all checks passed | no trace |
| case_596 | PASS | all checks passed | no trace |
| case_597 | PASS | all checks passed | no trace |
| case_598 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_599 | PASS | all checks passed | no trace |
| case_600 | PASS | all checks passed | no trace |
| case_601 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_602 | PASS | all checks passed | no trace |
| case_603 | PASS | all checks passed | no trace |
| case_604 | PASS | all checks passed | no trace |
| case_605 | PASS | all checks passed | no trace |
| case_606 | PASS | all checks passed | no trace |
| case_607 | PASS | all checks passed | no trace |
| case_608 | PASS | all checks passed | no trace |
| case_609 | PASS | all checks passed | no trace |
| case_610 | PASS | all checks passed | no trace |
| case_611 | PASS | all checks passed | no trace |
| case_612 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_613 | PASS | all checks passed | no trace |
| case_614 | PASS | all checks passed | no trace |
| case_617 | PASS | all checks passed | no trace |
| case_618 | PASS | all checks passed | no trace |
| case_619 | PASS | all checks passed | no trace |
| case_620 | PASS | all checks passed | no trace |
| case_621 | PASS | all checks passed | no trace |
| case_622 | PASS | all checks passed | no trace |
| case_624 | PASS | all checks passed | no trace |
| case_625 | PASS | all checks passed | no trace |
| case_626 | PASS | all checks passed | no trace |
| case_627 | WARN | proposed_tests_complete: the request asks about a test but none is proposed | no trace |
| case_628 | PASS | all checks passed | no trace |
| case_629 | PASS | all checks passed | no trace |
| case_631 | PASS | all checks passed | no trace |
| case_632 | PASS | all checks passed | no trace |
| case_634 | PASS | all checks passed | no trace |
| case_635 | PASS | all checks passed | no trace |
| case_638 | PASS | all checks passed | no trace |
| case_639 | PASS | all checks passed | no trace |
| case_640 | PASS | all checks passed | no trace |
| case_641 | PASS | all checks passed | no trace |
| case_642 | PASS | all checks passed | no trace |
| case_643 | PASS | all checks passed | no trace |
