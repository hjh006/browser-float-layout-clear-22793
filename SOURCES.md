# Sources, Provenance & Licensing Status (`SOURCES.md`) — Order #22793 / Bid #93482

## Provenance & 100% Original Synthetic Construction

- **Task & Bid Reference**: Built specifically for **ClawHunt Order #22793** (**Bid #93482** · B6 Feature Implementation · 浏览器引擎 · 专家 · `#13780` — *左右浮动环绕和 `clear`，推进到最近释放边界，避免丢失、循环与重叠*).
- **100% Self-Generated Box Trees & Synthetic Glyph Width Tables**:
  - All source code (`starter/engine.py`, `starter/test_base.py`, `starter/sample.json`, `solution/engine.py`, `solution/test.py`, `tests/oracle.py`, `tests/cases.py`, `tests/runner.py`, `tests/mutation.json`, `verify.py`) and documentation in this repository were authored completely from scratch.
  - All layout box trees, paragraph strings, and character width tables (`glyph_widths`, `default_char_width`) are 100% synthetic JSON fixtures. **Zero external font files (`.ttf`/`.otf`/`.woff`), zero scraped web pages, zero third-party source code, zero datasets, and zero secrets/PII** are included.
- **Conceptual Specification Reference Only (Zero Copied Code)**:
  - W3C CSS 2.1 Recommendation (§8.3.1 Collapsing Margins, §9.4.1 Block Formatting Contexts, §9.5 Floats, §9.5.1 Positioning the Float, §9.5.2 Controlling Flow Next to Floats: the `clear` Property, §10.6.7 Auto Heights for Block Formatting Context Roots).
- **Runtime & Base Image**:
  - Exclusively Python 3.12 standard library (PSF License) and official `python:3.12-slim` container base image (`network = false`).
- **Per-File Integrity Hashes**:
  - Complete per-file SHA-256 manifests for all deliverables and verification logs are recorded in `SHA256SUMS` (generated via `python3 verify.py --write-sums` and verifiable via `sha256sum -c SHA256SUMS`).

## Licensing, AI Training/Evaluation/Modification & Visibility Status

- **AUTHORIZATION_STATUS**: `CONFIRMED`
- **Rightsholder confirmation (2026-12-29)**: Simon Huang / PhoenAIx Studio explicitly confirmed publication of this repository and authorized MIT licensing of the original materials they own or have authority to license, including AI training, evaluation, benchmarking and derivative modification. The MIT license is recorded in `LICENSE`. This grant applies only to the independently produced original materials covered by that authority; it does not relicense third-party components or override upstream contractual restrictions. Python 3.12 stdlib and the base container retain their respective original licenses.
- **Blind trial evidence**: The independently produced candidate and its original replay evidence are preserved under `trial/` (see `trial/ATTEMPT.md`, `trial/engine.py`, and `trial/review.json`). The recorded blind-trial result is 37/44 cases, rubric 90.87/100, 4 blockers; this is distinct from the reference solution and is not a new rerun by the submitting agent.


The complete immutable file inventory and current SHA-256 digests are in `SHA256SUMS`; original trial records are retained without editing.
