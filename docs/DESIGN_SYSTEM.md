# Design system — RailSakshya AI

> These tokens match `frontend/src/index.css`.

---

## Brand & Typography

- **Product:** RailSakshya AI — *"Every Conversation. Verifiable Evidence."*
- **Primary UI Font:** `IBM Plex Sans` (`400`, `500`, `600`, `700`) — tabular numerals enabled (`font-feature-settings: "tnum" on, "lnum" on`).
- **Evidence / Monospace Font:** `IBM Plex Mono` (`400`, `500`, `600`) for Job IDs, Gate IDs (`LC-14`), Train Numbers (`12728`), Private Numbers (`42` / `67`), Rule IDs (`RL-PN-TIMING-001`), and timestamps (`02:01.0`).

---

## Color Tokens (Light & Dark)

| Semantic Token | CSS Variable | Light | Dark | Usage |
| :--- | :--- | :--- | :--- | :--- |
| Brand Navy 900 | `--color-navy-900` | `#0B1F3A` | `#0B1F3A` | Sidebar rail, primary buttons, SM speaker badge |
| Brand Navy 800 | `--color-navy-800` | `#132D52` | `#132D52` | Sidebar hover / divider |
| Accent Teal 600 | `--color-teal-600` | `#0D7C7B` | `#0D7C7B` | Active navigation, focus ring, waveform progress, GK badge |
| Canvas | `--rs-canvas` | `#F4F6F9` | `#08111E` | Page background |
| Surface | `--rs-surface` | `#FFFFFF` | `#0F1B2D` | Cards, panels, tables |
| Surface Subtle | `--rs-surface-subtle` | `#EEF2F6` | `#16243B` | Table headers, waveform container, metadata chips |
| Hairline Border | `--rs-border` | `#D8E0EA` | `#24364F` | 1px card & table rules |
| Ink Primary | `--rs-ink` | `#0F172A` | `#F1F5F9` | Headings & primary values |
| Ink Secondary | `--rs-ink-secondary` | `#3E4E63` | `#C0CDE0` | Body descriptions |
| Ink Muted | `--rs-ink-muted` | `#5B6B80` | `#93A6BF` | Captions & labels |
| Pass / Compliant | `--rs-pass-bg` / `--rs-pass-text` | `#E6F5EF` / `#0F6A4A` | `#0F2C24` / `#7CE0B7` | Verified compliance / `PASS` |
| Fail / Deviation | `--rs-fail-bg` / `--rs-fail-text` | `#FCECEF` / `#A61B29` | `#36151C` / `#F7A2AE` | Evidence-backed exception |
| Warn / Review | `--rs-warn-bg` / `--rs-warn-text` | `#FFF4E0` / `#8C4800` | `#33240D` / `#F5CA7A` | `REVIEW_REQUIRED` / low confidence |
| Info / Demo | `--rs-info-bg` / `--rs-info-text` | `#E3F2F8` / `#0B4F6C` | `#102A38` / `#8DD3EC` | Demo notice & assurance-only rules |

---

## Screen Inventory (Built in `frontend/src/`)

1. **Overview Dashboard** — 4 derived KPI cards, Gate-Wise stacked bar chart, Outcome distribution bar chart, searchable/filterable Recent Jobs table.
2. **Audio Analysis** — Metadata strip, warning banners (duplicate/truncated/corrupt), WaveSurfer interactive waveform with speed control (`0.75x–2x`), drag-and-drop validated uploader, SHA-256 duplicate notice.
3. **Conversation Transcript** — Compact waveform + speaker-attributed turns, Telugu/Hindi/English original text + English gloss toggle, span highlighting, confidence pills, click-to-seek timestamps.
4. **Structured Info Panel** — Gate–Train–Direction transaction cards, visual `110–130s` timing bar, missing/conflicting/uncertain slot states, alternatives & audio links.
5. **Compliance Rules** — Rule-by-rule deterministic evaluation, rule pack version stamp, human-review flags, observed vs expected values.
6. **Evidence Timeline** — 5-stage linked chain (`Audio → Transcript → Extracted Event → Rule Check → Evidence Verdict`) with click-to-seek timestamps.
7. **Human Review Workspace** — Immutable original AI snapshot + append-only review form (accept, field correction, mark uncertain, escalate) + live audit trail.
8. **Report Export** — Printable HTML/PDF audit sheet watermarked `SYNTHETIC DEMONSTRATION REPORT`, JSON export, CSV export.
9. **System Status** — Explicit `DEMO_MODE` / `LIVE_API_MODE` toggle, real backend health/model reporting, rule pack card.
