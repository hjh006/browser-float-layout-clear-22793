# Hard Blocking Failure Definitions (`BLOCKING.md`) — Order #22793 / Bid #93482

| Blocker Code | Trigger Condition |
| :--- | :--- |
| `B0_LOAD_OR_CRASH` | `engine.py` missing, fails to import, lacks callable `run(payload)`, raises unhandled exception, or hits stall guard. |
| `B1_SCHEMA` | Output is not a JSON `dict`, `status != "ok"`, missing required top-level/box/line/diagnostics keys, non-contiguous `line_index`, wrong `baseline`, or `boxes`/`lines`/`by_id` mismatch. |
| `B2_NO_DROPPED_ITEMS` | Any block/float/BFC child dropped (`dropped_boxes != 0`) or character conservation (`字符守恒`) violated (`dropped_chars != 0`, non-contiguous `[start, end)`, `"".join(line.text) != paragraph.text`, or empty paragraph emitting lines). |
| `B3_NO_OVERLAP` | Independent integer-grid occupancy oracle (`tests/oracle.py`) detects any positive-area overlap between float-float (margin boxes), float-line, or float-BFC block within the same BFC, or negative geometry. |
| `B4_FLOAT_MONOTONIC_AND_BAND` | Violates CSS 2.1 §9.5.1 Rule 5 monotonic float top ordering, wrong left/right alignment, line outside `available_interval`, off-by-one boundary touching (`边界差一`), or skips nearest release boundary. |
| `B5_CLEAR_AND_BFC_ENCLOSURE` | Violates `clear: left \| right \| both` (`错误清除`) on floats/blocks/paragraphs, fails root `establish_bfc` height enclosure (`true` vs `false`), or nested auto-height BFC fails to enclose inner floats. |
| `B6_LOOP_OR_STEP_BUDGET` | Exceeds bounded nearest-release-boundary step budget (`max_steps_per_item > max_floats_in_bfc` or `release_boundary_steps > cap`), 1px stepping, or zero-width corridor stall (`零宽停滞`). |
| `B7_DETERMINISM` | Repeated invocations on deep-copied identical payloads diverge. |
| `B8_STDLIB_AND_SCOPE` | Non-stdlib third-party imports, hardcoded test-case cheat literals, or editing/tampering with judge/harness files. |
