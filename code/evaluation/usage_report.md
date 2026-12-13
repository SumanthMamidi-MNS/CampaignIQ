# Token usage and cost report

Requests in the run: 500. Source: ledger rows with run_id run-20261212T164227Z.
Run id: `run-20261212T164227Z`. Started 2026-12-12T16:43:30.551462+00:00, finished 2026-12-13T08:41:45.870355+00:00.

## Totals

| Measure | Value |
| --- | ---: |
| Model calls (all) | 1304 |
| Live calls (billed) | 1282 |
| Cache hits (0 tokens) | 22 |
| Failed calls | 108 |
| Retries / fallback calls | 592 / 194 |
| Input tokens | 4,106,470 |
| Output tokens | 491,376 |
| Total tokens | 4,597,846 |
| Average input tokens per request | 8,212.9 |
| Average output tokens per request | 982.8 |
| Average total tokens per request | 9,195.7 |
| Actual cost (price settings, free tier = $0) | $0.0000 |
| Actual cost per request | $0.0000 |
| Estimated cost at paid list prices | $2.4421 |
| Estimated cost per request at list prices | $0.0049 |

## Per-model breakdown

| Provider | Model | Calls | Live | Cache hits | Input tokens | Output tokens | Total tokens | Actual cost | List-price estimate |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| gemini | gemini-3.1-flash-lite | 502 | 502 | 0 | 1,649,349 | 168,700 | 1,818,049 | $0.0000 | $0.9166 |
| gemini | gemini-3.5-flash | 20 | 20 | 0 | 84,901 | 37,961 | 122,862 | $0.0000 | $0.1204 |
| gemini | gemini-3.5-flash-lite | 546 | 524 | 22 | 1,996,680 | 210,311 | 2,206,991 | $0.0000 | $1.1248 |
| groq | openai/gpt-oss-120b | 72 | 72 | 0 | 187,479 | 59,819 | 247,298 | $0.0000 | $0.1579 |
| groq | qwen/qwen3.8-27b | 164 | 164 | 0 | 188,061 | 14,585 | 202,646 | $0.0000 | $0.1225 |
| **Total** | | 1304 | 1282 | 22 | 4,106,470 | 491,376 | 4,597,846 | $0.0000 | $2.4421 |

## By task

| Task | Calls | Input tokens | Output tokens |
| --- | ---: | ---: | ---: |
| compose | 644 | 2,366,945 | 246,784 |
| compose_missing | 1 | 5,755 | 300 |
| compose_repair | 9 | 41,240 | 3,708 |
| interpret | 650 | 1,692,530 | 240,584 |

## Price settings (USD per 1M tokens)

| Provider | Actual input | Actual output | List input | List output |
| --- | ---: | ---: | ---: | ---: |
| gemini | 0.0 | 0.0 | 0.3 | 2.5 |
| groq | 0.0 | 0.0 | 0.59 | 0.79 |

Notes: cache hits are recorded with 0 tokens, so a fully cached rerun reports 0 live tokens. Actual cost uses the configured prices (0 on the free tier). The list-price estimate applies the paid per-token prices to the same token counts. Per-request averages divide by the number of requests in the run.
