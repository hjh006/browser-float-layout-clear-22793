# 左右浮动环绕和 `clear`：逐行文字绕排、最近释放边界推进与零丢失/零循环/零重叠（Order #22793 / Bid #93482）

## Overview

You are given a deterministic Python 3.12 layout engine (`starter/engine.py`) that passes all 8 baseline non-float smoke tests in `starter/test_base.py`, laying out normal vertical blocks and basic paragraphs without floats.

Implement full **CSS 2.1 §9.5 left/right float placement, line-by-line paragraph wrapping around staggered dual-side floats, `clear`, nearest-release-boundary advancement, oversized zero-drop/zero-loop fallback, and BFC float avoidance & enclosure** in **`engine.py`** (Python 3.12 standard library only) while preserving the `run(payload)` API, CLI interface, output schema, and all 8 baseline tests.

## Input Contract (`run(payload: dict) -> dict`)

Top-level fields:
- `container_width`: float `>= 0` (containing block content width `[0, container_width]`).
- `establish_bfc`: bool (default `true`). When `true`, `container_height = max(normal_flow_height, max_float_bottom)`. When `false`, `container_height = normal_flow_height` (overhanging floats do not expand container height).
- `default_line_height`: float `>= 0` (default `20.0`).
- `default_ascent`: float `>= 0` (default `16.0`).
- `default_char_width`: float `>= 0` (default `10.0`).
- `glyph_widths`: optional `dict[str, float]` mapping individual characters to synthetic glyph widths (default `{}`; no external font files). Missing characters use `default_char_width`.
- `collapse_margins`: bool (default `true`).
- `elements`: ordered list of elements, each one of three kinds:
  1. `kind: "float"`: `{id, float: "left"|"right", width, height, clear?: "none"|"left"|"right"|"both", margin_top?, margin_right?, margin_bottom?, margin_left?}` (all margins default `0.0`, non-negative).
  2. `kind: "paragraph"`: `{id, text: str, break_mode?: "char"|"word" (default "char"), line_height?, ascent?, line_gap? (default 0.0), clear?, margin_top?, margin_right?, margin_bottom?, margin_left?}`.
  3. `kind: "block"`: `{id, width? (null/omitted = auto), height? (null/omitted = auto if children else 0.0), min_width? (default 0.0), establish_bfc?: bool (default false), clear?, margin_top?, margin_right?, margin_bottom?, margin_left?, children?: [...]}`.

## Output Contract

```json
{
  "status": "ok",
  "container_width": 300.0,
  "container_height": 80.0,
  "normal_flow_height": 80.0,
  "max_float_bottom": 60.0,
  "establish_bfc": true,
  "boxes": [
    {
      "id": "fl",
      "kind": "float",
      "float": "left",
      "clear": "none",
      "bfc_id": "root",
      "x": 0.0,
      "y": 0.0,
      "width": 100.0,
      "height": 60.0,
      "margin_box": [0.0, 0.0, 100.0, 60.0]
    },
    {
      "id": "p1#L0",
      "kind": "line",
      "paragraph_id": "p1",
      "clear": "none",
      "bfc_id": "root",
      "line_index": 0,
      "start": 0,
      "end": 12,
      "text": "ABCDEFGHIJKL",
      "x": 100.0,
      "y": 0.0,
      "width": 120.0,
      "height": 20.0,
      "baseline": 16.0,
      "available_interval": [100.0, 220.0],
      "margin_box": [100.0, 0.0, 220.0, 20.0]
    }
  ],
  "lines": [ "...all boxes with kind == 'line'..." ],
  "by_id": { "fl": { "..." }, "p1#L0": { "..." } },
  "paragraphs": {
    "p1": { "id": "p1", "bfc_id": "root", "text": "...", "line_count": 4, "start_y": 0.0, "end_y": 80.0, "conserved": true }
  },
  "diagnostics": {
    "placed_count": 6,
    "expected_block_and_float_count": 2,
    "line_count": 4,
    "total_chars_input": 62,
    "total_chars_placed": 62,
    "dropped_chars": 0,
    "dropped_boxes": 0,
    "release_boundary_steps": 0,
    "max_steps_per_item": 0,
    "left_float_count": 1,
    "right_float_count": 1,
    "cleared_count": 0,
    "oversized_count": 0
  }
}
```
Round all numeric outputs to 4 decimal places (normalizing `-0.0` to `0.0`).

## Exact Specification & Invariants

### 1. Active Float Exclusion Intervals & Vertical Band Query
- Each placed float records its **margin box** exclusion `(mx0, my0, mx1, my1)` in its BFC's `left_floats` or `right_floats` list, where:
  - `outer_w = margin_left + width + margin_right`, `outer_h = margin_top + height + margin_bottom`,
  - Border box is `(x, y, width, height) = (mx0 + margin_left, my0 + margin_top, width, height)`,
  - `margin_box = [mx0, my0, mx0 + outer_w, my0 + outer_h]`.
- Vertical intersection predicate `_float_intersects(f, y, height)` (with `EPS = 1e-9`):
  - Zero-height floats (`f.my1 <= f.my0 + EPS`) do NOT vertically block other boxes (`False`).
  - For positive-height floats (`f.my1 > f.my0 + EPS`):
    - If `height > EPS`: `f.my0 < y + height - EPS and f.my1 > y + EPS` (strict half-open overlap across the FULL vertical span `[y, y + height)` — boundary touching `f.my1 == y` or `f.my0 == y + height` is NOT an overlap!).
    - If `height <= EPS` (probing a zero-height box at `y`): `f.my0 <= y + EPS and f.my1 > y + EPS`.
- Available float-free horizontal band across `[y, y + height)`:
  - `left_edge = max((f.mx1 for f in left_floats if intersects(f, y, height)), default=0.0)`
  - `right_edge = min((f.mx0 for f in right_floats if intersects(f, y, height)), default=container_width)`
  - With horizontal margins `(ml, mr)` of a paragraph or BFC block: `slot_left = max(left_edge, ml)`, `slot_right = min(right_edge, container_width - mr)`, `avail_w = slot_right - slot_left`.

### 2. Nearest-Release-Boundary Advancement & Zero-Drop/Zero-Loop Oversized Guarantee
Given `(start_y, req_width, height, ml, mr)`:
1. Initialize `y = start_y`, `steps = 0`.
2. Query `(left_edge, right_edge, active)` over `[y, y + height)` and compute `slot_left`, `slot_right`, `avail_w = slot_right - slot_left`.
3. **Fit (including exact boundary touching `req_width == avail_w`)**: if `req_width <= avail_w + EPS`, return `(y, slot_left, slot_right, steps, oversized=False)`.
4. **Release candidates**: `cands = [f.my1 for f in active if f.my1 > y + EPS]`.
5. **Oversized fallback (zero drop, zero loop)**: if `cands` is empty (NO active floats intersect `[y, y + height)`), immediately return `(y, ml, max(ml, container_width - mr), steps, oversized=True)`.
6. **Nearest release boundary**: otherwise set `y = min(cands)` and `steps += 1` and repeat.
   - Because each step consumes at least one distinct float bottom `f.my1 > y + EPS`, `steps <= len(left_floats) + len(right_floats)` is strictly bounded (NEVER 1px stepping, NEVER infinite loops, NEVER zero-width stall!).

### 3. CSS 2.1 §9.5.1 Float Placement Rules
- **Monotonic Top Ordering (Rule 5)**: `hyp_y = max(flow_y, last_float_top)`, `start_y = max(hyp_y, clear_y)`.
- Find `(my0, slot_left, slot_right, steps, oversized)` with `req_width = outer_w`, `height = outer_h`, `ml = 0`, `mr = 0`.
- **Horizontal placement (exact deterministic rule)**:
  - If `oversized` (all active floats cleared, `outer_w > container_width`): `mx0 = 0.0` for **BOTH left and right floats** (equivalently `max(0.0, container_width - outer_w) = 0.0`, border-box `x = margin_left`, guaranteeing non-negative coordinates and zero overlap with subsequent floats).
  - Else if `side == "left"`: `mx0 = slot_left`.
  - Else (`side == "right"`): `mx0 = slot_right - outer_w`.
- Update `last_float_top = max(last_float_top, my0)`. Floats do NOT collapse margins and do NOT alter `prev_border_bottom`, `pending_margin`, or `has_prev_block`.

### 4. Line-by-Line Paragraph Wrapping (`逐行断行`) & Character Conservation (`字符守恒`)
- Tokenization preserving EVERY character (`"".join(text[s:e]) == text`):
  - `break_mode == "char"` (default): every single character `[(i, i + 1)]`.
  - `break_mode == "word"`: maximal non-whitespace runs `(i, j)` alternating with individual whitespace characters `(i, i + 1)`.
- Paragraph top: `hyp_y = _hypothetical_block_top(state, margin_top)`, `start_y = max(hyp_y, clear_y)`.
- **Empty paragraph (`text == ""`)**: emits 0 lines, records `paragraphs[id]` with `line_count=0, start_y=end_y=start_y, conserved=True`, and advances `prev_border_bottom = start_y, pending_margin = margin_bottom, has_prev_block = True` (so an empty clearer still clears floats for subsequent elements!).
- **Non-empty paragraph**: for each line (`line_index = 0, 1, ...`) starting at `line_y` (initially `start_y`):
  1. Take first unplaced token `(s0, e0)` of width `w0`.
  2. Place `(w0, line_height)` via `_find_band_placement` starting at `line_y` (with paragraph's `margin_left`, `margin_right`).
  3. If `not oversized`, greedily append subsequent tokens while `cur_w + next_w <= (slot_right - slot_left) + EPS`.
  4. Emit `kind: "line"` with `id = f"{para_id}#L{line_index}"`, `x = slot_left`, `y = y`, `width = cur_w`, `height = line_height`, `baseline = y + ascent`, `available_interval = [slot_left, max(slot_left, slot_right)]`, `start = s0`, `end = cur_end`, `text = text[s0:cur_end]`, `clear = clear_mode if line_index == 0 else "none"`.
  5. Advance `line_y = y + line_height + line_gap` (no trailing `line_gap` after final line).
- Canonical example (`core_01`): `container_width=300`, `default_char_width=10`, `line_height=20`, `ascent=16`, Left float `100x60` (`[0,0,100,60]`), Right float `80x40` (`[220,0,300,40]`):
  - Line 0 (`y=0`, `baseline=16`): `available_interval=[100, 220]` (12 chars)
  - Line 1 (`y=20`, `baseline=36`): `available_interval=[100, 220]` (12 chars)
  - Line 2 (`y=40`, `baseline=56`): right float released -> `available_interval=[100, 300]` (20 chars)
  - Line 3 (`y=60`, `baseline=76`): left float released -> `available_interval=[0, 300]` (remaining chars)

### 5. `clear`, Margin Collapsing & BFC Avoidance / Enclosure
- `_compute_clear_y(clear_mode)`: `"left"` -> `max(f.my1 for f in left_floats)`, `"right"` -> `max(f.my1 for f in right_floats)`, `"both"` -> `max(f.my1 for f in left_floats + right_floats)`, `"none"` -> `0.0` (0.0 if matching list empty). Increment `cleared_count` iff `clear_y > hyp_y + EPS`.
- **Margin collapsing**: track `(prev_border_bottom, pending_margin, has_prev_block)` with `flow_y = prev_border_bottom + pending_margin`. For in-flow blocks/BFC blocks/paragraphs, `hyp_y = prev_border_bottom + max(pending_margin, margin_top)` when `collapse_margins and has_prev_block`, else `flow_y + margin_top`. Intervening floats do NOT break collapsing between adjacent in-flow elements.
- **Normal block (`establish_bfc: false`)**: `x = margin_left`, `y = max(hyp_y, clear_y)`, `width = explicit_w` or `max(min_width, max(0.0, container_width - ml - mr))` (does NOT shift around floats per CSS 2.1 §9.5).
- **BFC block (`establish_bfc: true`)**: refuses to overlap outer float margin boxes!
  - Explicit `width`: if `children` and `height` is null, lay out `children` in a fresh inner BFC of width `w` with `h = max(inner_flow_h, inner_max_float_bottom)`; then find `(y, slot_left)` via `_find_band_placement`.
  - Auto `width` (`width` is null): narrows to available `[eff_left, eff_right]` (at least `min_width`, never squashing to `<= 0` when active floats block a positive-width container), stepping down via nearest release boundaries when too narrow, and if auto-height with `children`, monotonically narrowing `eff_left`/`eff_right` (or stepping down) if a deeper outer float intrudes into `[y, y + inner_h)`. Translate all child boxes (including `baseline`, `available_interval`, `margin_box`, and child `paragraphs` y-bounds) by `(bfc_x, bfc_y)`.
- **Container height**: `max(normal_flow_height, max_float_bottom)` if `establish_bfc` is `true`, else `normal_flow_height`.

## Constraints
- Python 3.12 standard library only (`from __future__ import annotations`, zero third-party packages).
- Edit only `engine.py`.
- 100% deterministic across repeated invocations.
