# Existing solutions and research

Searched 30 December 2026. This file covers what shaped the design. **We found no published study of speech recognition used to check compliance in railway level-crossing calls.** That is the result of our search, not proof that none exists.

| Work | What it shows | What we took from it | What it does not cover |
|---|---|---|---|
| HAAWAII project, read-back error detection for air traffic control (Isavia) | Reported laboratory result with five controllers: over 80% of read-back errors found, under 20% false alarms. *We read a search summary, not the paper* | Comparing the read-back is an established idea; false alarms are the hard part, because people stop trusting the tool | Air traffic phraseology, not Indian-language field telephones |
| Voice loggers on Indian Railways | Calls are recorded and kept | The input exists already | Recording is not review. How large a share is checked today is a question for the railway; we did not find a reliable public figure |
| General call analytics | Good dashboards | Playback linked to transcript | No notion of a Private Number or transaction; the verdict often comes from a language model |

## What is new here
None of the parts (recognition, speaker separation, rules) is new. The combination we have not seen elsewhere:
1. rules evaluated over every plausible reading, with a deviation reported only when all agree;
2. an explicit test of whether silence can be trusted before anything is called missing;
3. a review question that names the deciding value and plays only the seconds that contain it.

## Limits of this review
This was a few hours of searching, not a systematic review, and the aviation and speech papers were seen as search summaries only (marked in [RESEARCH_REFERENCES.md](RESEARCH_REFERENCES.md)). Press reports were used for the 2026 rule changes, because the letters are not public. Laboratory figures from aviation do not transfer to railway telephone lines.
