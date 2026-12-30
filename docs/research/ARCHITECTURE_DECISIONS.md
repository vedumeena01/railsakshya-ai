# Architecture decisions

Each entry says what we chose, why, and what would change our mind. Numbers come from `benchmarks/results/`; all audio is synthetic.

## 1. Judge every plausible reading, not the best transcript
Speech recognisers confuse numbers. If "57" is heard as "47", a single-transcript system accuses someone who did nothing wrong. We keep the plausible values of each number, run the rules on every combination, and report a deviation only when all of them fail. When they disagree, the system names the one value that decides the case and asks a person to hear it.
*Cost:* more cases go to people. *Would change our mind:* evidence on real calls that the review load is unworkable even after calibration.

## 2. One unchecked transcript can never support a deviation
A value counts as checked if the acoustic model scores it clearly above its rivals, a second recogniser agrees, every word has confidence of at least 0.9, or a person typed it. In simulation with 6% of digits misheard, false accusations were 0 of 418. With two recognisers that can make the same error, they were 2 of 418: agreement is good evidence, not proof.

What this is worth: forced to say only right or wrong, the same recogniser and rules accused 90 of 98 fully correct calls in the three fresh audio sets. With this method it was 0 of 98, and 1 of 145 when the calls that have no safe automatic answer are included (`baseline.json`, `audio_*_first_run.json`).

## 3. "Not heard" is different from "not said"
Claiming that a message is missing needs proof of silence: the recordings cover the time it was due, no speech there was unintelligible, and no message with unknown wording is left over. Between recordings, someone must state that all calls were supplied (`POST /stations/{code}/coverage`).

## 4. The rules are ordinary code; no language model decides
The rules live in dated YAML files with a source for every rule. A recording is judged by the pack in force on its own day, in Indian time, because railway instructions changed twice in autumn 2026. A language model could not give the same answer twice or name the clause it applied.

## 5. The Master PN and Gate PN are not expected to match
Published rule text makes them two separate assurances. Comparing them for equality would flag every correct call.

## 6. Equal PNs are a question, not a deviation
We first treated "Gate PN equals Master PN" as a deviation. Our own fresh-seed test then flagged a correct call, because two independent two-digit numbers match by chance once in 100. Across thousands of calls a day that would be a stream of false accusations, so rule R08 now asks a person.

## 7. Clean the audio to find speech, not to recognise it
On noisy lines the voice detector missed most speech (22% found at 6 dB). A Wiener filter raised that to 93%. The same filter made Telugu transcripts worse at every noise level, so recognition always gets the untouched signal (`frontend_*.json`).

## 8. Ask the recogniser about known phrases
Besides reading the transcript, we ask the acoustic model how well each protocol phrase fits the sound. On tuning audio, the transcript alone contained 54% of the phrases spoken; scoring found 73% at 96% precision.

## 9. A repaired number is a question, not evidence
When the transcript has too few digits, we search the sound for the missing one. In the second fresh set that search filled in a wrong digit of a train number and a correct call was accused. A repaired number now never counts as checked. In the third fresh set a gate number was cut short because its last digit had run into the next word; the shorter number was then accepted. Now a number word that is glued to the next word keeps both lengths open, and when sound and transcript disagree the written value always stays among the plausible readings. Both cases are regression tests. The second change has not been measured on new audio.

## 10. English uses a different recogniser
IndicConformer has no English model. On 30 unseen turns, Whisper small recovered 67 of 73 English numbers and Vosk 30 of 73, so Whisper is used for English and Vosk is the fallback. For Telugu and Hindi, Whisper was the worst of the three. `auto` therefore chooses only between Telugu and Hindi; English must be selected.

## 11. BHASHINI through an adapter, with an offline model beside it
The documented BHASHINI response is a transcript without confidence, timestamps or alternatives. The offline IndicConformer model supplies those: it aligns BHASHINI's words to the audio and scores alternatives. The same model lets the whole system run without a network. **The adapter follows the public documentation and has not been run against the live service: we have no credentials.**

## 12. SQLite, one worker, one computer
A station's or division's recordings fit easily, installation is one folder, and nothing leaves the machine. Results, reviews and the audit log are append-only, enforced by the database. For a zone-wide service, `backend/store.py` is the only file that knows about SQLite.

## 13. Corrections sit beside the machine's result
A correction creates a new, separately stored evaluation. The original stays, so error rates can still be measured and nobody can quietly rewrite a finding.

## 14. An answer settles only what was asked
Confirming one number does not vouch for the rest of the message. After a person has touched a case, a deviation needs every message it rests on to be confirmed whole. Otherwise one click could turn a mishearing somewhere else into an accusation. A confirmation of the whole message also settles its meaning, because the question names it. Typing a passage replaces every earlier answer about it.
*Cost:* a median of three to four answers per case with the simulated reviewer.

## 15. Unknown confidence is null
Whisper, IndicConformer and BHASHINI do not give calibrated probabilities. The API returns `null` where no model produced a number, and says what any number means (`asr_confidence_kind`).

## 16. Only the calls that can change are judged again
A new recording can change earlier results of its station, for example when a reply arrives in a later call. Judging everything again for each upload took 2.0 seconds at 60 calls and grew with the square of the number of calls. Now only movements that involve the new recording are judged: 0.4 seconds at 60 calls and 1.6 at 120. A test proves that the result is the same. Judging and database locks are always taken in one order; an earlier version could have stopped forever when a review and an analysis finished together.
