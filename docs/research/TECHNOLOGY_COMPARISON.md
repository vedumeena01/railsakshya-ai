# Technology comparison

What we compared, what we chose and why. **Measured** means that we ran it on our own synthetic telephone audio on 30 December 2026. **Documented** means that we read it in the project's own documentation. Anything else is a judgement and is marked so.

## Speech recognition

| Option | Telugu | Hindi | English | Word times | Alternatives | Offline | Decision |
|---|---|---|---|---|---|---|---|
| BHASHINI ASR (ULCA/Dhruva) | Documented | Documented | Documented | Not documented | Not documented | No | Intended main recogniser. **Not measured: no credentials** |
| AI4Bharat IndicConformer (ONNX, 8-bit) | 43 of 71 numbers | 26 of 64 | Not offered by this model | Yes, by alignment | Yes, by scoring | Yes | **Used** for Telugu and Hindi, and to align and check BHASHINI |
| Whisper small (faster-whisper, 8-bit) | 0 of 71 | 6 of 64 | 67 of 73 | Yes | No | Yes | **Used** for English only |
| Vosk small | 2 of 71 | 11 of 64 | 30 of 73 | Yes | No | Yes | Fallback for English |

The figures are gate, train and Private Numbers recovered exactly from the plain transcript of 30 unseen turns for each language, at 6 to 30 dB (`benchmarks/results/asr.json`). They are small samples of synthetic speech and say nothing certain about real calls. Larger Whisper models and cloud services other than BHASHINI were not measured: the first are too slow without a graphics card (judgement), the second would send recordings to a third party.

## Finding speech

| Option | Speech found at 6 / 12 / 20 dB | Decision |
|---|---|---|
| Silero VAD | 22% / 58% / 95% | |
| Wiener filter, then Silero VAD | 93% / 96% / 94% | **Used.** The filtered sound is not used for recognition, because it made transcripts worse |

Source: `frontend_detection.json`, measured on tuning audio.

## Telling the speakers apart

| Option | For | Against | Decision |
|---|---|---|---|
| Separate channels | Exact | Only if the logger records them | **Used** when present |
| sherpa-onnx (pyannote segmentation, CAM++ embeddings) | Small, offline, no account needed | Weak on very short turns | **Used** otherwise |
| pyannote.audio pipeline | Widely used | Needs PyTorch and an account to download; much larger to install | Not used, not measured |

Voices only separate two unnamed speakers. The role comes from the messages. No identity is stored.

## Understanding the messages

| Option | For | Against | Decision |
|---|---|---|---|
| Word lists and a number grammar | Every result can be explained; repeatable | Unknown wording is not understood: 0 of 600 cases settled with phrasing it had never seen | **Used** |
| Small classifier (TF-IDF, logistic regression) | Suggests a meaning for unknown wording | Can be wrong | **Used only to ask a question**, never to decide |
| Large language model | Handles new wording | May answer differently each time, cannot prove which rule it applied, needs a graphics card or a cloud | Not used, not measured |

## Deciding compliance

| Option | For | Against | Decision |
|---|---|---|---|
| Best transcript, always right or wrong | Simple | Accused 64 of 69 fully correct synthetic calls (`baseline.json`); 90 of 98 with the first engine (`baseline_engine_1.0.json`) | Baseline only |
| Best transcript, with our "unclear" outcome | Simpler than all readings | First engine: settled 15 of 216 cases, 14 right | Baseline only |
| Rules on every plausible reading | First engine: settled 31 of 216, 30 right; accused 0 of the 98 correct calls. Engine 1.1.0 on new calls: 7 of 72, 6 right; 0 of 69. It knows which value to ask about | Most cases go to a person | **Used** |
| A trained model for the verdict | None without real labelled cases | Cannot be explained | Not used |

## Storage and interface

| Need | Choice | Main alternative | Why |
|---|---|---|---|
| Database | SQLite, append-only tables | PostgreSQL | One file, nothing to administer. `backend/store.py` is the only part to replace for a zone |
| API | FastAPI | Flask, Django | Typed contract; the OpenAPI file is generated from the code |
| Interface | React, TypeScript, Vite | Streamlit | Audio linked to evidence needs fine control |
| Audio reading | PyAV | ffmpeg program | Installed with the Python packages |
