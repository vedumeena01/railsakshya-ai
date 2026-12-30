# Self-review, 30 December 2026

**Two rounds were made on this day.** Sections 1 to 5 describe the first round, on engine 1.0. Section 6 describes the second, which led to engine 1.1.1. The figures in sections 1 to 5 are those of the first round.

Five passes over the finished system. Each lists what was wrong, what changed and how it was checked. The reviewer was the same AI agent (Claude Code) that built most of it, so an independent check is still worth having.

**State after the review:** 204 Python tests and 15 web page tests pass, none skipped. Ruff and mypy (strict) report nothing. Coverage without the two speech model tests was 79% of lines and branches, before the tests for the metrics were added; the untested part is mostly the code that drives the speech models, which the audio benchmarks run instead.

## 1. Architecture
| Problem found | Change | Check |
|---|---|---|
| A review and an analysis that finished together could wait for each other forever: two locks were taken in opposite order | One order everywhere | Test on the order; 395 reviews and 56 calls at once without a stop |
| Every upload judged the whole station again. 60 calls took 2.0 s per upload, growing with the square | Only movements that involve the new recording | 0.4 s at 60 calls; a test compares both results |
| The web page asked the backend for a demo record at start (404) | Fixed in `App.tsx` | Web page tests |

## 2. Correctness
| Problem found | Change | Check |
|---|---|---|
| Dates far outside any rule pack gave a server error | Clear 400 or 422 answers | Tests |
| `setup.ps1` failed at the last step on a clean computer: PowerShell turned a one-item list into letters | Fixed; it now also prefers the tested Python 3.13 | Setup and start run in an empty user profile with the speech models already present |
| The first ZIP lacked the phrase classifier (`intent.npz`), so the unpacked copy failed 4 tests | Included; the packaging script now refuses to build without the files the program needs | All 204 tests pass in the unpacked copy |
| The test file for the speech models could not be imported, so those tests had silently not run | Fixed | Both pass |
| The formulas behind the reported error rates had no tests | Tests against values worked out by hand | `tests/test_metrics.py` |

## 3. AI reliability
| Problem found | Change | Check |
|---|---|---|
| **A correct call was accused** (fresh batch 2). The recogniser lost a digit of a train number and the repair step filled in a wrong one | A repaired number never counts as checked | Regression test; 0 of 48 in fresh batch 3 |
| **A faulty call was passed after review** (fresh batch 3). The last digit of a gate number had run into the next word, and the shorter number was accepted | Both lengths stay open | Regression test. **Not measured on new audio** |
| After confirming a whole message, the reviewer was asked for its meaning again | The confirmation settles it | Test; browser |

Still open: in 4 of 1,851 random faulty transcripts a wrong gate number was misheard as exactly the expected one, and the call was passed. No rule can see that from one recording.

## 4. Dataset and evaluation
| Problem found | Change |
|---|---|
| Results on a batch stop being independent once its errors have been studied | First runs are kept in separate files, and only they are quoted |
| One total hid a large difference between languages | Results by language are stated: Telugu 30 of 137, Hindi 0 of 46, English 1 of 33 settled without a person |
| There was no fair comparison with a simple system | A baseline without an "unclear" outcome: it accuses 90 of 98 fully correct calls, ours 0 of 98 |
| Speed had been measured while three programs ran at once | Measured again alone: 0.43 of real time, 1.1 GB memory |

Weaknesses that remain: synthetic voices, only four speakers, generated noise, wording written by us, small Hindi and English shares, and the same voices in all batches. On wording that the grammar had never seen, 0 of 600 transcripts were settled without a person. Real calls will be harder.

## 5. As a competition judge
| Question | Honest answer |
|---|---|
| Does it work on real calls? | Unknown. None was available |
| Does it use BHASHINI? | An adapter exists and is tested against the documented format only. There were no credentials |
| Does it save work today? | Partly: 185 of 216 fresh cases still went to a person, who then hears a small part of the audio |
| Is the core idea supported? | Yes, on synthetic audio: 1 wrong accusation in 145 calls without a proven fault, 0 of 71 faulty calls passed |
| Are the rules right? | They are our reading of public text and must be approved |
| Can it be copied? | The parts are known techniques. The combination and the tests are the contribution |

The proposal and the presentation say all of this openly.

## 6. Second round: trying to make it fail
The question was: how could a judge break this? Most of the answers were real faults.

| Problem found | Change | Check |
|---|---|---|
| **A call with every number in order and the words "stop the train" was called compliant** | Every word that no phrase, number or everyday word explains is kept. Such a call goes to a person, with the remark first | 60 new calls with a danger in them: 0 passed as compliant, the remark pointed out in 55 |
| Nobody was asked when a Private Number was the same as in the movement before, and a cancellation that was not repeated back went unmentioned | Rule R22 asks; rule R23 only informs, because the public text does not say whether it is mandatory | Tests |
| **A call was accused** (fresh batch 4). The gate in the first of two instructions was not heard, and both replies were tied to the wrong train | A reply that also fits a movement with unheard particulars is a question, not a match | Regression test |
| **A call was accused after review** (fresh batch 4). "Seven two" in Telugu was misheard as "cancelled", and the rules for a cancelled train were used | No accusation from the rules of a scenario that is itself in doubt | Regression test |
| **A call was accused** (danger set). "Twenty one" was cut off after "twenty" | A number at the end of a passage that ends in a round ten is not treated as checked | Regression test |
| A call was accused when the station's gate list was not known (fresh batch 4). "Eight zero" came out as one garbled word and was read as gate 8 | A garbled number is also compared with longer ones | Regression test |
| With wording it had never seen, the reviewer could type a sentence but not say what it means, so 48 of 59 cases stayed open and 2 were settled wrongly | The page now asks what kind of message it is, and nothing is called missing until that is answered | On the same calls: 39 settled, all right, 20 open. **This is not an independent test** |

First runs with engine 1.1.0:

| | Known wording (72) | Unseen wording (72) | Danger (60) |
|---|---|---|---|
| Settled without a person | 7, 6 right | 0 | 1, wrongly |
| Accused without a proven fault | 1 of 53 | 0 of 46 | 1 of 60 |
| Passed as compliant with a fault or a danger in it | 0 of 19 | 0 of 26 | 0 of 60 |

What this round did not achieve: the share of calls settled without a person did not rise. It was 31 of 216 with engine 1.0 and is 7 of 72 now. The engine is safer and knows more wording, but it still asks too often. The corrections above were made after these runs and have not been measured on new audio.
