# AI engine

From a sound file to findings. No language model takes part in any decision.

| Step | File |
|---|---|
| Read audio, measure quality, find speech | `audio.py` |
| Separate voices | `diarize.py` |
| Recognise speech | `asr/` (IndicConformer, Whisper, Vosk, BHASHINI adapter), `recordings.py` |
| Numbers, words and phrases in Telugu, Hindi, English | `numbers.py`, `lexicon.py`, `phonetic.py`, `intent.py` |
| Messages with every plausible reading | `extract.py` |
| Who is speaking | `roles.py` |
| Messages to Gate-Train-Direction movements | `correlate.py` |
| Rules on every plausible reading, and the deciding question | `rules.py` |
| All of it together, and reviewer answers | `pipeline.py` |

Why it is built this way: [docs/research/ARCHITECTURE_DECISIONS.md](../docs/research/ARCHITECTURE_DECISIONS.md). The rules are in `config/rulepacks/`. They are demonstration rules that the railway has not approved.
