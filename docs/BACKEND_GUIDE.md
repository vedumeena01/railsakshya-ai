# Using the backend

Everything here was run on 30 December 2026. The endpoint table, error shape and the list of contract changes are in [contracts/API_CONTRACT.md](../contracts/API_CONTRACT.md).

## Start
```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1        # once: packages and speech models, about 2 GB of disk
powershell -ExecutionPolicy Bypass -File scripts\start.ps1 -Demo  # backend, web app and sample calls on http://127.0.0.1:8010
```
Frontend development against the live backend:
```powershell
cd frontend; $env:VITE_APP_MODE='LIVE_API_MODE'; $env:VITE_API_BASE_URL='http://127.0.0.1:8010/api/v1'; npm run dev
```
Build the copy that the backend serves:
```powershell
cd frontend; npx vite build --mode backend --outDir ../webapp --emptyOutDir
```

## The usual sequence
```bash
curl -F file=@samples/S4101-00016-c0.wav -F station_code=DEMO -F recorded_at=2026-12-29T09:10:00+05:30 -F data_origin=SYNTHETIC_DEMO http://127.0.0.1:8010/api/v1/recordings
curl -H "content-type: application/json" -d '{"recording_id":"REC-..."}' http://127.0.0.1:8010/api/v1/jobs
curl http://127.0.0.1:8010/api/v1/jobs/JOB-...            # every second until completed or failed
curl http://127.0.0.1:8010/api/v1/jobs/JOB-.../analysis
```
Real answers are in `contracts/example_responses/`.

**Send `station_code` and `recorded_at` whenever they are known.** Calls are linked across recordings only within one station and data origin, and an interval between two recordings can only be measured if both have a time.

## Audio
WAV, MP3, FLAC, OGG, M4A up to 50 MB, any sample rate, one or two channels. The original file is stored untouched. Broken, empty, very short (under 0.1 s) or very long (over 4 h) files give 400 `AUDIO_UNREADABLE`.

## Job states
`queued` → `processing` → `completed` or `failed`. Stages run in the order shown by `stages`. One recording is analysed at a time. If the program stops, unfinished jobs continue at the next start. A finished job's result **can change** when a neighbouring recording arrives, for example when the reply to an instruction comes in a later call. Reload the list after each upload.

## Answering a review question
`rule_evaluations[].question` has `prompt`, a clip (`recording_id`, `start_sec`, `end_sec`) and `answers`. Post the chosen entry back unchanged:
```json
{"decision": "CORRECT_FIELDS", "reviewer_name": "Test Reviewer", "comment": "Heard 47", "answers": [{"target_id": "REC-1.s3", "field": "pn", "value": "47"}]}
```
If `accepts_value` is true, a typed value may be sent with `target_id = event_id`. When no offered answer fits, let the reviewer type the passage: `{"target_id": question.passage_id, "field": "text", "value": "..."}`. One spoken message per line; `-` means that nothing relevant was said. Typing a passage replaces earlier answers about it.

After each answer, load the analysis again: usually one or two further questions follow. Before a deviation is reported, the reviewer is asked to confirm each message it rests on. The new result appears in `reviewed`; `overall_verdict` stays as the machine left it. `components/ReviewQuestions.tsx` does all this.

## Settings
See `.env.example`. Set `RAILSAKSHYA_TOKENS` before letting any other computer connect; the backend refuses to start on a shared address without it. Each entry is `role:name:token`; a review carries the name that belongs to the token, whatever name was typed. Send `Authorization: Bearer <token>`. The web app asks for the token when the backend needs one and keeps it for that browser tab only.

## Known limits
* `POST /jobs` answers 422 `NO_RULE_PACK` when no rule pack covers the recording's day. Show the message; do not offer a retry.
* Progress within a stage is coarse.
* Hindi and English calls almost always end in review (first runs in `benchmarks/results/`: Hindi 0 of 46 and English 1 of 33 settled without a person); that is honest behaviour, not a fault in the page.
* `auto` chooses between Telugu and Hindi only. English must be selected.
* `text_english_gloss` is always null: the backend does not translate.

## Good next steps for the frontend
1. A sign-in field for the access token.
2. A button that opens `/jobs/{id}/report?format=html` and one for `/reports/daily`.
3. Show `linked_recordings` as links between the calls of one transaction.
4. A form for `/stations/{code}/coverage`.
