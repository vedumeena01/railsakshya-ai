# Dataset card

**Everything here is fictional.** The wording was written by us, the numbers are random and the voices are synthetic. Nothing was recorded on a railway, and no phrase is approved railway phraseology.

## What it is for
Testing whether the software reaches the right outcome when the truth is known. It is **not** evidence of accuracy on real calls.

## Contents
| Part | Size | Made by |
|---|---|---|
| Transcript scenarios | 6,000 (Telugu 46%, Hindi 35%, English 19%) | `generate_dataset.py --transcripts 6000 --seed 2027` |
| Tuning audio | 69 scenarios, 135 files, SNR 20/12/6 dB | `--audio 69 --seed 2027` |
| Analysis audio | 72 scenarios, 143 files, SNR 30/20/12/6 dB. Its errors were studied, so its figures are not quoted as results | `--audio 72 --seed 4100 --audio-set test` |
| Fresh audio, batch 1 | 72 scenarios, 147 files (Telugu 56, Hindi 7, English 9) | `--audio 72 --seed 4300 --audio-set final` |
| Fresh audio, batch 2 | 72 scenarios, 150 files (Telugu 34, Hindi 24, English 14) | `--audio 72 --seed 4500 --audio-set final2` |
| Fresh audio, batch 3 | 72 scenarios, 151 files (Telugu 47, Hindi 15, English 10) | `--audio 72 --seed 4700 --audio-set final3` |
| Fresh audio, batch 4 | 72 scenarios, 143 files (Telugu 39, Hindi 17, English 16) | `--audio 72 --seed 4900 --audio-set final4` |
| Fresh audio, unseen wording | 72 scenarios, 145 files (Telugu 46, Hindi 17, English 9). Its sentences were kept out of the grammar | `--audio 72 --seed 5100 --audio-set unseen` |
| Fresh audio, danger | 60 scenarios, 120 files (Telugu 23, Hindi 25, English 12). The protocol is in order, and one message also reports a danger | `--audio 60 --seed 5200 --audio-set danger` |
| Samples in the repository | 8 scenarios, 17 files | `samples/`, picked from the analysis audio to show different outcomes |

Generated files stay in `datasets/generated/` and are not committed. `manifest.json` records the seeds and the SHA-256 of the transcript set.

## The 23 kinds of scenario
All six operating scenarios of the challenge, two trains in one call, two gates in one call, a speaker correcting themselves, and planted faults: early and late Gate PN, missing Gate or Master PN, wrong train, direction, gate or PN read back. Further kinds have no safe automatic answer: a reply that names no train, an unclear reply, a recording that ends early, a time at the edge of the window, half a number, and the same number used for both PNs. Silent, damaged, duplicate and out-of-order recordings are covered by `tests/`.

## Which figures count
Each fresh batch was scored once before anyone looked at its errors. Those first runs are the published figures: `benchmarks/results/*_first_run.json`. Every error was then studied and its cause corrected, so a batch is no longer unseen afterwards. The files without `first_run` show the corrected engine on the same audio and are **not** quoted as results. Batches 1 to 3 measured engine 1.0; batch 4, unseen wording and danger measured engine 1.1.0.

## Truth and splits
The generator decides the facts first and writes the words from them, so the labels are true by construction. Sentence templates are split into `dev` (visible while the grammar was written) and `held` (set aside). `validate_dataset.py` rebuilds the data from its seed and fails if a template or sentence occurs in both, if an audio scenario is in two audio sets, or if any label is malformed.

## Known weaknesses
* Synthetic speech is clearer and more regular than people on a field telephone. Expect real error rates to be worse.
* Only four voices, no dialects, no real code-mixing, no crosstalk from a third line.
* Noise is generated (hum, hiss, clicks, band limiting), not recorded.
* Only the `unseen` set tests new phrasing. All other audio uses `dev` wording and tests hearing.
* Telugu makes up 245 of the 420 fresh scenarios. The Hindi and English shares are small.
* The voices and the noise generator are the same in all batches. The batches are fresh in their numbers, wording choices and noise, not in their speakers.
* The mix of scenarios is ours. Outcome shares here say nothing about how often faults occur on a railway.
* One change was made after the analysis audio was first scored: equal PNs moved from "deviation" to "review" (see [ARCHITECTURE_DECISIONS.md](../docs/research/ARCHITECTURE_DECISIONS.md), item 6), and the set was rescored with the new label.

## Licences
Text and code: this project. Voices: see [RESEARCH_REFERENCES.md](../docs/research/RESEARCH_REFERENCES.md). The `rohan` voice may not be redistributed, so files that use it stay on the machine that made them.
