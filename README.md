<div align="center">

<a href="#quick-start"><picture><source media="(max-width: 640px)" srcset=".github/assets/banner-mobile.svg"><img src=".github/assets/banner.svg" width="100%" alt="RailSakshya AI: checks recorded level crossing calls, and asks a person when a number is unclear"></picture></a>

<a href="#quick-start"><img src=".github/assets/btn-quickstart.svg" width="160" alt="Quick start"></a>
<a href="#results"><img src=".github/assets/btn-results.svg" width="160" alt="Results"></a>
<a href="#limitations"><img src=".github/assets/btn-limits.svg" width="160" alt="Limitations"></a>

RailSakshya AI listens to recorded calls between a Station Master and a Gate Keeper and checks them against written rules. It works offline in Telugu, Hindi and English. When a number could be heard two ways, it does not guess: it asks a reviewer and plays the clip.

<a href="https://github.com/vedumeena01/railsakshya-ai/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/vedumeena01/railsakshya-ai/ci.yml?branch=main&style=flat-square&label=CI&labelColor=161F2D" height="24" alt="CI status"></a> <img src="https://img.shields.io/badge/Python%203.13-161F2D?style=flat-square&logo=python&logoColor=DCE9F7" height="24" alt="Python 3.13"> <img src="https://img.shields.io/badge/ONNX%20Runtime-161F2D?style=flat-square&logo=onnx&logoColor=DCE9F7" height="24" alt="ONNX Runtime"> <img src="https://img.shields.io/badge/FastAPI-161F2D?style=flat-square&logo=fastapi&logoColor=DCE9F7" height="24" alt="FastAPI"> <img src="https://img.shields.io/badge/SQLite-161F2D?style=flat-square&logo=sqlite&logoColor=DCE9F7" height="24" alt="SQLite"> <img src="https://img.shields.io/badge/React-161F2D?style=flat-square&logo=react&logoColor=DCE9F7" height="24" alt="React"> <img src="https://img.shields.io/badge/TypeScript-161F2D?style=flat-square&logo=typescript&logoColor=DCE9F7" height="24" alt="TypeScript">

</div>

<div align="center">

<img src=".github/assets/numbers-1.svg" width="410" alt="343 automated tests pass. 0 of 60 synthetic calls with a danger in them were passed as compliant"> <img src=".github/assets/numbers-2.svg" width="410" alt="7 of 72 new call sets settled without a person. 1 of 53 calls without a proven fault wrongly flagged">

</div>

> [!IMPORTANT]
> This is a prototype for reviewing calls after the event. It never sends a command, a clearance or an alarm, and it has no connection to live railway systems. It has only been tested on synthetic calls, and its rules are demonstration rules that no railway authority has approved.

## How it works

<div align="center">

<a href="#how-it-works"><picture><source media="(max-width: 640px)" srcset=".github/assets/flow-mobile.svg"><img src=".github/assets/flow.svg" width="100%" alt="A recording is transcribed, the facts are extracted, the rules judge every plausible reading, and a person answers what is left"></picture></a>

</div>

| Step | What it does |
| :-- | :-- |
| **Recording** | Stores the original untouched with its SHA-256, finds the speech and tells the two speakers apart. |
| **Transcribe** | IndicConformer for Telugu and Hindi, Whisper small for English. Both run on the CPU, without internet. |
| **Extract** | Finds the gate, train, direction and Private Numbers, and keeps the other ways each one could be heard. |
| **Judge** | Runs a dated rule pack on every plausible reading. It reports a deviation only if all of them fail. Words the protocol does not explain, such as "stop the train", go to a person first. No language model decides. |
| **Review** | Asks the questions that would settle the case and plays the clip for each. The answer is stored beside the machine's result, never over it. |

The rules cover the Private Numbers of both sides, the read-back of gate, train and direction, the order of the messages, and the 110 to 130 second window between the two numbers. They are plain data in [`config/rulepacks/`](config/rulepacks), so a changed rule needs no change in the code.

## Quick start

You need Windows, Python 3.13 and about 2 GB of disk space. Only the first command uses the internet: it downloads the packages and the speech models.

```powershell
git clone https://github.com/vedumeena01/railsakshya-ai.git
cd railsakshya-ai
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
powershell -ExecutionPolicy Bypass -File scripts\start.ps1 -Demo
```

This opens `http://127.0.0.1:8010` and analyses the 17 synthetic calls in [`samples/`](samples). No account or API key is needed. Every setting is listed in [`.env.example`](.env.example).

<div align="center">

<img src=".github/assets/terminal.svg" width="760" alt="Terminal recording of the demo: one case compliant, one potential deviation, and six that go to a person in whole or in part">

</div>

Three of the eight cases were built with a fault that the software does not claim by itself. It asks a person instead, and the program prints a note about each (left out of the picture).

<details>
<summary><b>Screenshots</b></summary>
<br>

**The questions a reviewer gets, each with its clip**

<img src="docs/images/review.png" width="100%" alt="Review page of a call with a warning in it: two questions, each with a play button and possible answers">

**Overview of the analysed calls**

<img src="docs/images/overview.png" width="100%" alt="Overview page with totals and outcomes by gate">

**Evidence timeline**

<img src="docs/images/timeline.png" width="100%" alt="Timeline of one transaction">

**Transcript**

<img src="docs/images/transcript.png" width="100%" alt="Transcript of one call with its speakers and times">

</details>

## Results

Measured on new synthetic telephone audio. Each set was scored once, with a fixed version of the engine, before anyone looked at the errors.

| | Sentence patterns it knows | Patterns it has never seen | A danger reported in the call |
| :-- | :-- | :-- | :-- |
| Call sets | 72 | 72 | 60 |
| Settled without a person | 7, and 6 of them were right | 0 | 1, wrongly |
| Reported as a deviation without a proven fault | 1 of 53 | 0 of 46 | 1 of 60 |
| Passed as compliant with a fault or a danger in it | 0 of 19 | 0 of 26 | 0 of 60 |
| Right after review, with a simulated reviewer who hears perfectly | 47 of 49, none left open | 9 of 11, and 48 of 59 left open | not measured |

A reviewed case with known patterns took 4 answers and 16 seconds of audio (median). A minute of audio takes about 26 seconds on a laptop CPU.

**It still asks too often.** The first version settled 31 of 216 call sets, 30 of them right. Since then the engine has become stricter, and the share did not rise.

**Why it asks at all.** We also forced the same recogniser and rules to answer only right or wrong. That version accused 64 of 69 fully correct calls. With the third answer, "ask a person", it accused none of them.

| Settled without a person, known patterns | |
| :-- | :-- |
| By language | Telugu 5 of 39, Hindi 0 of 17, English 2 of 16 |
| By noise (signal over noise) | 30 dB: 5 of 18, 20 dB: 2 of 18, 12 and 6 dB: none |

Every result file is in [`benchmarks/results/`](benchmarks/results), and the [dataset card](datasets/DATASET_CARD.md) describes the audio. The faults these runs showed are corrected in version 1.1.1 and covered by tests. The corrected version has not been measured on new audio. The [self-review](docs/reports/SELF_REVIEW.md) lists each fault.

## API

| Endpoint | Purpose |
| :-- | :-- |
| `POST /api/v1/recordings` | Upload one recording |
| `POST /api/v1/jobs` | Queue its analysis |
| `GET /api/v1/jobs/{id}/analysis` | Transcript, facts, rules, evidence and open questions |
| `POST /api/v1/jobs/{id}/reviews` | Answer a question, then the rules run again |
| `GET /api/v1/jobs/{id}/report` | Evidence report as JSON, CSV or a printable page |
| `GET /api/v1/audit/verify` | Check the hash chain of the audit log |

The full list is in the [API contract](contracts/API_CONTRACT.md) and the generated [OpenAPI file](contracts/openapi.yaml). The [backend guide](docs/BACKEND_GUIDE.md) shows the usual sequence of calls.

## Tests

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 -Dev
$py = "$env:USERPROFILE\.railsakshya\venv\Scripts\python.exe"
& $py -m pytest tests
cd frontend; npm ci; npm test
```

There are 324 Python tests and 19 for the web page. Two of the Python tests need the speech models, so CI leaves them out.

<details>
<summary><b>Project layout</b></summary>
<br>

```
ai_engine/      audio, recognition, speakers, extraction, transactions, rule engine
backend/        FastAPI server, append-only SQLite store, reports
frontend/       React and TypeScript source of the web page
webapp/         built copy of the page, served by the backend
config/         dated rule packs and station settings
contracts/      API contract, OpenAPI files, example responses
datasets/       generator and validator for the synthetic calls
samples/        17 synthetic calls for the demo
benchmarks/     benchmark programs and every measured result
tests/          Python tests
scripts/        setup, start, demo, model download
docs/           guides, design decisions, comparisons, self-review
```

</details>

## Limitations

- No real railway recording has been tested. Synthetic speech is clearer than a field telephone, so expect more errors on real calls.
- Most calls go to a person: 65 of 72 with sentence patterns it knows, and all 72 with patterns it does not.
- It has accused wrongly: twice in the 204 newest call sets. The causes are corrected, but new audio has not tested that yet.
- It can overlook a warning that uses only everyday words, or that the recogniser did not write down.
- If a number is misheard as exactly the expected one, the software cannot notice it.
- Wording outside its word lists is not understood. That leads to a question, not to a verdict.
- The rules and the 110 to 130 second window are for demonstration. A railway authority would have to approve its own rule pack first.
- The BHASHINI connection is written to the public documentation and tested against a stand-in. It has never run against the real service, because we have no credentials.
- One recording is analysed at a time, on one computer. Access tokens can be set for several people, but there are no user accounts and stored files are not encrypted, so keep it on that computer.

## Documents

| Document | What is in it |
| :-- | :-- |
| [Architecture decisions](docs/research/ARCHITECTURE_DECISIONS.md) | 16 choices and their reasons |
| [Technology comparison](docs/research/TECHNOLOGY_COMPARISON.md) | Which recognisers were compared, and how they did |
| [Railway domain notes](docs/research/RAILWAY_DOMAIN_NOTES.md) | What the public sources say about these calls |
| [References](docs/research/RESEARCH_REFERENCES.md) | Sources, models and their licences |
| [Self-review](docs/reports/SELF_REVIEW.md) | What was wrong and how it was fixed, written by the AI coding agent that built most of the system |
| [All documents](docs/README.md) | Index of the `docs` folder |

## License

No licence has been chosen yet, so all rights are reserved for now. The speech models and voices keep their own licences, listed in the [references](docs/research/RESEARCH_REFERENCES.md).

Built for the [BHASHINI × South Coast Railway Safety Innovation Challenge](https://bhashini.gov.in/sahyogi/hackathon/safety-innovation-challenge). This is an independent project. It is not affiliated with or endorsed by Indian Railways or BHASHINI.

<div align="center">

<a href="https://github.com/vedumeena01"><img src=".github/assets/footer.svg" width="100%" alt="More projects by Vedprakash Meena"></a>

Built by [Vedprakash Meena](https://github.com/vedumeena01) &nbsp;·&nbsp; [Portfolio](https://vedumeena01.github.io) &nbsp;·&nbsp; [LinkedIn](https://linkedin.com/in/vedprakash-meena-58a427309)

</div>
