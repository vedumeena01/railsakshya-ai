# References

Collected 29-30 December 2026. **Read** = we opened and read the source. **Press** = we read a news report about it. **Search only** = we saw the title and a search summary and did **not** open the document: check it before quoting it to anyone.

## Challenge and railway context
| Source | Used for | |
|---|---|---|
| [BHASHINI x South Coast Railway Safety Innovation Challenge](https://bhashini.gov.in/sahyogi/hackathon/safety-innovation-challenge) | Requirements, dates, form limits | Read |
| Southern Railway training institute, Chapter XVI Level Crossings (railnet.in/sr/mdzti), S.R. 16.03 | Meaning of the two Private Numbers, read-back, order of steps. Southern Railway text, not South Coast Railway's | Read |
| [South Central Railway document on voice loggers for NI LC gates](https://scr.indianrailways.gov.in/cris/uploads/files/1722429023389-Voice%20Logger%20for%20Non%20-Interlocked%20LC%20Gate%20Communication.pdf) | Background on the recording equipment | Read |
| [ETV Bharat, 17 September 2026](https://www.etvbharat.com/en/bharat/railways-asks-zones-to-modify-rules-to-strengthen-safety-at-non-interlocked-level-crossing-gates-enn26091703952) and [14 November 2026](https://www.etvbharat.com/en/bharat/railway-board-revises-rules-for-operation-of-non-interlocked-level-crossing-gates-to-strengthen-passenger-safety-enn26111403854) | Changes to the rules on opening gates | Press |
| [Daily Excelsior](https://www.dailyexcelsior.com/?p=2023084) | 2025 instruction to check gates and voice loggers | Search only |

## Speech technology
| Source | Used for | |
|---|---|---|
| Readback Error Detection by Automatic Speech Recognition and Understanding: Results of HAAWAII project for Isavia's Enroute Airspace | Closest related work | Search only |
| [arXiv 2305.01155](https://arxiv.org/abs/2305.01155), Lessons Learned in ATCO2 | Speech recognition on operational radio | Search only |
| [arXiv 2611.40418](https://arxiv.org/abs/2611.40418) (read-back detection with speech LLMs), [2608.25926](https://arxiv.org/abs/2608.25926) (explainable monitoring of spoken air traffic procedures) | Related approaches in aviation | Search only |
| [arXiv 2605.03073](https://arxiv.org/abs/2605.03073) (synthetic number-dense audio for Indian-language recognition), [2602.03868](https://arxiv.org/abs/2602.03868) (Indian-language recognition in agriculture) | Background on recogniser quality | Search only |
| [BHASHINI API documentation](https://bhashini.gitbook.io/bhashini-apis) | Adapter; confirms that no confidence, timestamps or alternatives are documented | Read |

## Models and voices used
Exact addresses, sizes and SHA-256 hashes are in `scripts/models.lock.json`.

| Model | Role | Licence |
|---|---|---|
| AI4Bharat IndicConformer, Telugu and Hindi (ONNX, int8) | Offline recognition, alignment, scoring | MIT |
| Whisper small (faster-whisper, int8) | English recognition | MIT |
| Vosk small en-IN | English fallback | Apache-2.0 |
| Silero VAD | Finding speech | MIT |
| pyannote segmentation, WeSpeaker CAM++ via sherpa-onnx | Telling two voices apart. No identity is stored | MIT / Apache-2.0 code, CC-BY-4.0 weights |
| Vosk te and hi | Comparison only | Apache-2.0 |
| Piper voices padmavathi, venkatesh | Synthetic test audio, included in `samples/` | Trained on ai4bharat/indicvoices_r, CC-BY-4.0 |
| Piper voice rohan | Synthetic test audio, **not redistributed** | IIT Madras Indic TTS terms |
| Piper voice libritts | Synthetic test audio | LibriTTS-R, CC-BY-4.0 |
