# Isolated Blind Model Trial — Order #22793 / Bid #93482

- **Model / Runner**: Antigravity Isolated Blind Subagent (Gemini series, `TypeName=self`, `Model=inherit`)
- **Subagent Session ID**: `9b650315da05f23c3559f75f26a7a372`
- **Isolation Boundary**: Executed exclusively inside `/tmp/blind_trial_22793` containing ONLY `instruction.md`, `task.md`, and `starter/*` (zero access to `solution/`, `answer/`, `tests/`, `verify/`, `RUBRIC.md`, or `verify.py`).
- **Scoring Integrity**: Unedited candidate `trial/engine.py` evaluated verbatim via offline `--network=none` Docker image `b6-22793:latest` and host verifier.

---

# Engineering Notes — Order #22793 (`browser-float-layout-clear-22793`)

## Architecture & Implementation (`starter/engine.py`)

Implemented the full CSS 2.1 §9.5 float exclusion, line-by-line paragraph wrapping, `clear`, nearest-release-boundary advancement, oversized zero-drop/zero-loop fallback, and BFC float avoidance/enclosure engine using only the Python 3.12 standard library.

### Core Data Structures & Helpers
- `FloatRect(box_id, side, mx0, my0, mx1, my1)` (`frozen=True, slots=True`): immutable per-float **margin box** exclusion record.
- `BFCState`: per-BFC layout state tracking `left_floats`, `right_floats`, normal-flow margin-collapsing cursor `(prev_border_bottom, pending_margin, has_prev_block)` with `flow_y = prev_border_bottom + pending_margin`, and CSS 2.1 §9.5.1 Rule 5 `last_float_top`.
- `_float_intersects(f, y, height)`: half-open vertical overlap across `[y, y + height)` with `EPS = 1e-9`; zero-height floats (`f.my1 <= f.my0 + EPS`) never block vertically, and exact boundary touching (`y == f.my1` or `y + height == f.my0`) is non-overlapping. Zero-height probes (`height <= EPS`) test `f.my0 <= y + EPS and f.my1 > y + EPS`.
- `_band_query(state, y, height)` and `_find_band_placement(state, start_y, req_width, height, ml, mr)`:
  - Computes `slot_left = max(left_edge, ml)`, `slot_right = min(right_edge, container_width - mr)`, `avail_w = slot_right - slot_left`.
  - Fits immediately (including exact boundary touching) when `req_width <= avail_w + EPS`.
  - Advances strictly to the **nearest release boundary** `min(f.my1 for f in active if f.my1 > y + EPS)` (strictly monotonic; bounded by `len(left_floats) + len(right_floats)` steps; never 1px stepping, never skips intermediate release boundaries, never stalls in 0px corridors).
  - When `cands` is empty (all active intersecting floats cleared) and still `req_width > avail_w + EPS`, triggers the **oversized zero-drop/zero-loop fallback** returning `oversized=True` with `(ml, max(ml, container_width - mr))`.

### Layout Semantics
- **Floats**: enforce Rule 5 (`hyp_y = max(flow_y, last_float_top)`), apply `clear` (`start_y = max(hyp_y, clear_y)`), place using `outer_w`/`outer_h`. When `oversized`, both left and right floats place at `mx0 = 0.0` (`x = margin_left`); otherwise left floats use `slot_left` and right floats use `slot_right - outer_w`. Floats update `last_float_top` and do not disturb normal-flow margin collapsing state.
- **Paragraphs**: preserve margin collapsing across intervening floats via `_hypothetical_block_top`, apply `clear`, and handle empty paragraphs (`text == ""`) by emitting 0 lines, recording `start_y = end_y = start_y, conserved = True`, and advancing flow so empty clearers still clear floats. Non-empty paragraphs recompute `[slot_left, slot_right]` per line for `char` and `word` modes, greedily fill while `cur_w + nw <= avail_w + EPS` (unless oversized, emitting the single atomic token), emit exact `[start, end)`, `text`, `baseline = y + ascent`, `available_interval = [slot_left, max(slot_left, slot_right)]`, and advance `line_y = y + line_h + line_gap` with no trailing gap.
- **Normal vs. BFC Blocks**:
  - Normal blocks (`establish_bfc: false`) obey `clear` and margin collapsing without shifting around floats; if they contain `children`, child layout shares the enclosing BFC float context (shifted into local coordinates and propagating newly placed floats back) while auto height remains `inner_flow_h` (no float enclosure).
  - BFC blocks (`establish_bfc: true`) avoid outer float margin boxes and enclose inner floats (`max(inner_flow_h, inner_max_float_bottom)`). Auto-width BFCs narrow to `[eff_left, eff_right]`, obey `min_width`, never squash to `<= 0` in positive-width containers blocked by floats, and when auto-height with `children` converge via monotonic narrowing (or nearest-release-boundary stepping when narrowed too far) if deeper outer floats intrude into `[y, y + cand_h)`.
  - Internal coordinates stay unrounded across nested BFC translations (`_translate_subtree` shifts `x`, `y`, `margin_box`, `baseline`, `available_interval` x-bounds, and child `paragraphs` y-bounds) and are rounded once to 4 decimal places (`_round4`, normalizing `-0.0` to `0.0`) at output finalization.
- **Container Height**: `max(normal_flow_height, max_float_bottom)` when `establish_bfc` is `true`, else `normal_flow_height`.

## Verification & Bug Caught During Self-Testing
- During initial self-test execution (`test_self.py`), the universal invariant checker (`available_interval[0] <= available_interval[1]`) and 3-level nested BFC test immediately caught a typo in `_translate_subtree` where `available_interval[1]` was translated by `+ dy` instead of `+ dx`. Fixed to `+ dx`, and verified with both unit assertions and 60 randomized fuzz workloads.
- `python3 -m unittest test_base.py -v` (in `/tmp/blind_trial_22793/starter`): **8/8 OK**.
- `python3 -m unittest /tmp/blind_trial_22793/test_self.py -v` (in `/tmp/blind_trial_22793`): **20/20 OK** (covering `core_01`, float margins & Rule 5, intermediate release boundaries, no pocket tucking, 0px corridor, tall lines, oversized left/right floats/chars/words/BFCs, all `clear` modes & margin collapsing, BFC enclosure true/false, multi-round intruding-float BFC narrowing/stepping, 3-level nested BFC translation, non-BFC children, fractional boundary precision, degenerate zero geometries, 60 seeded randomized fuzz tests, and 300-float/3000-char performance test).
