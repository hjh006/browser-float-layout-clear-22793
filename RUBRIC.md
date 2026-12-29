# Scoring Rubric — `browser-float-layout-clear-22793` (Order #22793 / Bid #93482)

100% executable via `tests/runner.py` and `verify.py`, covering **Test Quality & Functional Correctness**, **Code Quality**, **Modification Scope**, and **Code Style** plus 9 hard blocking criteria (`BLOCKING.md`).

| Dimension | Weight | Executable Check | Pass Threshold |
| :--- | ---: | :--- | :--- |
| **1. Test Quality & Functional Correctness** | **60%** | 8/8 baseline smoke + **44/44** hidden scenarios (`core` 20 [55%], `edge` 18 [35%], `legacy` 6 [10%]) audited by the independent integer-grid occupancy & invariant oracle (`tests/oracle.py`, outputting first conflicting line & ASCII layout diagram) + **10/10** semantic fault controls / mutants (`tests/mutation.json`, explicitly including off-by-one boundary `边界差一`, wrong `clear` `错误清除`, and zero-width stall `零宽停滞`) + determinism | 44/44 PASS, 8/8 baseline PASS, 0 blockers, 10/10 mutants killed |
| **2. Code Quality** | **15%** | Runtime invariants (strict character conservation `字符守恒`, active float exclusion, nearest-release-boundary advancement) + AST audit (`evaluate_code_quality`): stdlib-only imports, zero bare `except:`, zero test cheat literals, modular decomposition (`>= 7` functions), zero stray debug prints | `>= 0.80` (reference: `1.00`) |
| **3. Modification Scope** | **15%** | Unified diff & workspace scope check (`evaluate_modification_scope`): strictly limited to target `engine.py`, zero judge/harness tampering, non-empty patch vs `starter/engine.py`, bounded line count (`<= 1200`), preserved `run(payload)` entrypoint | `1.00` required |
| **4. Code Style & Standards** | **10%** | AST + lexical & domain-structure audit (`evaluate_code_style`): normalized 4-decimal coordinate units, explicit `line_index`/`baseline`/`available_interval`, structured data models (`dataclass`), zero tabs, zero trailing whitespace, max line length `<= 140`, module docstring, zero unused imports, `from __future__ import annotations` | `>= 0.80` (reference: `1.00`) |

```bash
python3 verify.py --all --report-out evidence/report.json
bash tests/test.sh solution
```
