# Domain notes: SM–GK communication at non-interlocked gates

These notes explain design decisions. They are **not** operating instructions, and none of them has been validated by South Coast Railway.

## What published rule text says

Source: Chapter XVI "Level Crossings", hosted by Southern Railway's training institute (railnet.in/sr/mdzti), S.R. 16.03(iii)(a)(ii)–(iii). **This is Southern Railway text, not South Coast Railway's.** Paraphrased:

1. Before authorising a movement, the SM advises the gateman of the train's number, description, direction and probable time, and **gives a private number (PN)**.
2. The gateman must **acknowledge by repeating the particulars**.
3. The gateman closes and secures the gate against road traffic.
4. **Then** the gateman gives a private number to the SM.
5. The SM's PN is an assurance that he *informed* the gateman. The gateman's PN is an assurance that the gate *is closed*. Both are entered in a register.

### Consequences for the software

* **Master PN and Gate PN are two different assurances, not one number repeated.** A check that they are equal would flag every correct call. "PN mismatch" is therefore modelled as (a) a read-back that differs from the number given, (b) the same number offered as both PNs, or (c) a PN attached to the wrong gate or train. The definition needs railway confirmation.
* **Repeating the particulars is a checkable step.** A gateman who repeats the wrong train number has accepted a different train. We compare read-back with instruction.
* **Order matters physically.** Closing a gate takes time. A Gate PN a few seconds after the instruction means the assurance was probably given *before* the gate was shut. Early is a safety signal, not only late.

## 2026 rule changes (press reports, not the letters themselves)

ETV Bharat, [17 September 2026](https://www.etvbharat.com/en/bharat/railways-asks-zones-to-modify-rules-to-strengthen-safety-at-non-interlocked-level-crossing-gates-enn26091703952) and [14 November 2026](https://www.etvbharat.com/en/bharat/railway-board-revises-rules-for-operation-of-non-interlocked-level-crossing-gates-to-strengthen-passenger-safety-enn26111403854): the Railway Board told zones to amend their rules on **opening** gates. As reported, the gateman first confirms that every train for which PNs were exchanged has passed complete (tail board or tail lamp seen), and only then seeks the SM's authorisation, again with a PN. The instructions were revised within about two months.

* Rules change mid-year, so **rule packs carry a version and an effective date**, and a recording is judged by the pack in force on the day it was made.
* We could not obtain the letters, so letter numbers and exact wording are unverified.

Context: in July 2025 the Ministry told zones to check at least two non-interlocked gates daily and confirm voice loggers were recording, after a school-van collision ([Daily Excelsior](https://www.dailyexcelsior.com/?p=2023084)). Random sampling is the practice this system would extend to every call.

## Not found in any public source

PN digit count, exact spoken wording, normally-open/normally-closed differences in phraseology, voice-logger codec/channel layout, and any official basis for the 120-second figure other than the challenge page. All are configurable.
