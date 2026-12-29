# Reference Implementation Notes — Order #22793 / Bid #93482 (`browser-float-layout-clear-22793`)

## Architecture & Guarantees
1. **Active Left/Right Float Exclusion Intervals (CSS 2.1 §9.5.1)**:
   - Maintains separate per-BFC `left_floats` and `right_floats` margin-box exclusion intervals `(mx0, my0, mx1, my1)`.
   - Enforces CSS 2.1 Rule 5 monotonic float top ordering (`my0 >= max(flow_y, last_float_top, clear_y)`), Rule 2/3 horizontal band queries `[left_edge, right_edge]` across the full vertical span `[y, y + height)`, and right-to-left placement (`mx0 = slot_right - outer_w`) for right floats.
2. **Nearest-Release-Boundary Advancement (Zero 1px Stepping, Zero Stall/Loop)**:
   - `_find_band_placement` advances `y` strictly to `min(f.my1 for f in active if f.my1 > y + EPS)`, guaranteeing monotonic progress bounded by `<= len(left_floats) + len(right_floats)` steps per item, with exact fractional-coordinate precision and an explicit zero-width stall guard.
3. **Line-by-Line Paragraph Wrapping & Strict Character Conservation (`逐行断行` & `字符守恒`)**:
   - Tokenizes paragraphs deterministically (`char` or `word` mode) using the synthetic glyph width table (`glyph_widths`, `default_char_width`) without external font files.
   - Computes per-line `[slot_left, slot_right]` across `[y, y + line_height)` so lines within the same paragraph widen dynamically as left and right floats end at different heights; reports exact `[start, end)`, `text`, `baseline = y + ascent`, and `available_interval`.
   - Handles empty paragraphs (`空段`), exact boundary touching (`边界接触`), and oversized atomic characters/words/floats/BFC blocks (`超宽字`/`超宽词`) by advancing until all active floats clear and placing immediately at `mx0 = 0` / `x = margin_left` with zero character/box loss.
4. **Clearance (`clear: left | right | both | none`), Margin Collapsing & BFC Avoidance/Enclosure**:
   - Applies side-specific `clear` to floats, normal blocks, BFC blocks, and paragraphs (including empty paragraphs), preserving margin collapsing across intervening out-of-flow floats.
   - BFC blocks (`establish_bfc: true`) avoid active outer floats via narrowing or nearest-release-boundary stepping, converge against deeper intruding floats, and expand parent/nested BFC height (`max(normal_flow_height, max_float_bottom)`) to enclose all descendant floats.
