# RailSakshya AI API contract v1.0.0

**Status: implemented.** Base address `http://127.0.0.1:8010/api/v1`.

[`openapi.yaml`](openapi.yaml) is generated from the running code (`python scripts/export_openapi.py`), and `tests/test_contract.py` fails if they differ. The original proposal is kept in [`openapi-proposed.yaml`](openapi-proposed.yaml), because the tests check that its promises still hold. How to call the backend is in [docs/BACKEND_GUIDE.md](../docs/BACKEND_GUIDE.md).

## Principles
1. No endpoint sends an operational command, alarm or clearance.
2. Four outcomes: `COMPLIANT`, `POTENTIAL_DEVIATION`, `REVIEW_REQUIRED`, `PROCESSING_FAILED`. A technical failure is never shown as a finding, and a recording in which nothing was found is never `COMPLIANT`.
3. Nothing is overwritten. A correction produces a second result in `reviewed`. When a later recording of the same transaction arrives, the machine judges again; every earlier evaluation stays in the database with its cause.
4. Every result carries `data_origin`, `rule_pack_version` and `model_provenance`.
5. A confidence that no model gave is `null`.

## Endpoints
| Method and path | Purpose | Success | Errors |
|---|---|---|---|
| `GET /health` | Is it running | 200 | |
| `GET /system/status` | Services, models, recent errors | 200 | |
| `GET /rule-packs` | Rule packs and their dates | 200 | |
| `GET /dashboard/summary` | Totals by outcome, gate and scenario; filter by `date_from`, `date_to`, `gate_id` | 200 | 400 |
| `POST /recordings` | Upload one recording | 201 | 400 409 413 415 |
| `GET /recordings/{id}/audio` | Original audio, with byte ranges | 200 206 | 404 416 |
| `GET /jobs` | List, with filters | 200 | 400 |
| `POST /jobs` | Queue the analysis | 202 | 404 422 |
| `GET /jobs/{id}` | Progress by stage | 200 | 404 |
| `POST /jobs/{id}/retry` | Retry a failed job | 202 | 404 409 |
| `GET /jobs/{id}/analysis` | Everything about one recording | 200 | 404 409 |
| `GET` / `POST /jobs/{id}/reviews` | Review history / add a decision | 200 / 201 | 400 404 409 |
| `GET /jobs/{id}/report?format=json\|csv\|html` | Evidence report; `html` is for printing | 200 | 404 409 |
| `GET /reports/daily?date=YYYY-MM-DD` *(added)* | One line per transaction and rule, CSV | 200 | 400 |
| `POST /stations/{code}/coverage` *(added)* | State that every call up to a time was supplied | 201 | 400 |
| `GET /audit/verify` *(added)* | Check the audit log's hash chain | 200 | |

If access tokens are configured, any endpoint except `/health` may also answer 401 or 403.

## What changed from the proposal, and why
| Change | Reason |
|---|---|
| `overall_confidence`, `role_confidence`, `asr_confidence`, span, field and rule `confidence` may be `null` | No model gives these numbers. Inventing them would mislead the reviewer. `confidence_level` says only whether the result is settled (`HIGH`) or needs a person (`LOW`) |
| Port 8010 instead of 8000 | 8000 is often taken |
| One job per recording: `POST /jobs` again returns the same job | A double click must not count a call twice |
| A rule pack cannot be chosen in `POST /jobs`; a pack not in force on the recording's day gives 422, and a day without any pack gives 422 `NO_RULE_PACK` | A call is judged by the rules of its own day |
| Uploading the same bytes gives 409 with `duplicate_of` and `job_id` | The proposal allowed two behaviours; one is simpler |
| Added to a rule: `question`, `engine_result`, `rule_source`, `readings_tested`, `readings_failing`, `error_source` | They let the page explain why a rule could not be settled and ask the deciding question |
| Added to an analysis: `reviewed`; to a transaction: `linked_recordings`, `interval_uncertainty_sec`, `notes` | One transaction may span several recordings |
| `answers` in a review | Copied from `question.answers`, so the page never builds a correction itself. The exceptions are a typed value (`accepts_value`) and a typed passage (`passage_id`, field `text`) |
| Interactive documentation page switched off | It loads scripts from a public server; this application makes no outside request |

## Errors
Every error has this shape. Validation errors use 400; `POST /jobs` uses 422.
```json
{"error": {"code": "DUPLICATE_RECORDING", "message": "This exact recording was already uploaded, so it is not counted twice.", "retryable": false, "details": {"duplicate_of": "REC-...", "job_id": "JOB-..."}, "request_id": "req-..."}}
```
Show `message` to the user and use `code` in the program. Offer "Try again" only when `retryable` is true.

## Examples
[`example_responses/`](example_responses/) holds answers captured from the real backend with the synthetic samples (`python scripts/capture_examples.py`).
