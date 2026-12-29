#!/usr/bin/env python3
"""20 comprehensive self-tests for reference solution/engine.py (Order #22793 / Bid #93482)."""
from __future__ import annotations

import copy
import json
import unittest

import engine


class TestReferenceFloatLayout(unittest.TestCase):
    def test_01_staggered_dual_side_line_by_line_wrapping(self) -> None:
        wl = {
            "container_width": 300,
            "default_line_height": 20,
            "default_ascent": 16,
            "default_char_width": 10,
            "elements": [
                {"kind": "float", "id": "fl", "float": "left", "width": 100, "height": 60},
                {"kind": "float", "id": "fr", "float": "right", "width": 80, "height": 40},
                {"kind": "paragraph", "id": "p1", "text": "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789abcdefgh"},
            ],
        }
        out = engine.run(wl)
        self.assertEqual(out["by_id"]["p1#L0"]["available_interval"], [100.0, 220.0])
        self.assertEqual(out["by_id"]["p1#L0"]["text"], "ABCDEFGHIJKL")
        self.assertEqual(out["by_id"]["p1#L0"]["baseline"], 16.0)
        self.assertEqual(out["by_id"]["p1#L1"]["available_interval"], [100.0, 220.0])
        self.assertEqual(out["by_id"]["p1#L2"]["available_interval"], [100.0, 300.0])
        self.assertEqual(out["by_id"]["p1#L2"]["y"], 40.0)
        self.assertEqual(out["by_id"]["p1#L2"]["baseline"], 56.0)
        self.assertTrue(out["paragraphs"]["p1"]["conserved"])
        self.assertEqual(out["diagnostics"]["dropped_chars"], 0)

    def test_02_pinched_canyon_advances_to_nearest_release_boundary(self) -> None:
        wl = {
            "container_width": 300,
            "default_char_width": 10,
            "elements": [
                {"kind": "float", "id": "fl", "float": "left", "width": 150, "height": 80},
                {"kind": "float", "id": "fr", "float": "right", "width": 145, "height": 40},
                {"kind": "paragraph", "id": "p", "text": "ABCDEFGHIJKLMNOP"},
            ],
        }
        out = engine.run(wl)
        self.assertEqual(out["by_id"]["p#L0"]["y"], 40.0)
        self.assertEqual(out["by_id"]["p#L0"]["x"], 150.0)
        self.assertEqual(out["by_id"]["p#L0"]["available_interval"], [150.0, 300.0])
        self.assertEqual(out["diagnostics"]["release_boundary_steps"], 1)

    def test_03_zero_width_pinched_corridor_no_stall(self) -> None:
        wl = {
            "container_width": 300,
            "default_char_width": 10,
            "elements": [
                {"kind": "float", "id": "fl", "float": "left", "width": 150, "height": 40},
                {"kind": "float", "id": "fr", "float": "right", "width": 150, "height": 70},
                {"kind": "paragraph", "id": "p", "text": "HELLO"},
            ],
        }
        out = engine.run(wl)
        self.assertEqual((out["by_id"]["p#L0"]["x"], out["by_id"]["p#L0"]["y"]), (0.0, 40.0))
        self.assertEqual(out["diagnostics"]["dropped_chars"], 0)

    def test_04_multi_stage_release_steps_3_heights(self) -> None:
        wl = {
            "container_width": 300,
            "elements": [
                {"kind": "float", "id": "l1", "float": "left", "width": 80, "height": 100},
                {"kind": "float", "id": "l2", "float": "left", "width": 60, "height": 40},
                {"kind": "float", "id": "r1", "float": "right", "width": 70, "height": 70},
                {"kind": "float", "id": "r2", "float": "right", "width": 50, "height": 25},
                {"kind": "float", "id": "l3", "float": "left", "width": 180, "height": 20},
            ],
        }
        out = engine.run(wl)
        self.assertEqual((out["by_id"]["l3"]["x"], out["by_id"]["l3"]["y"]), (80.0, 70.0))
        self.assertEqual(out["diagnostics"]["release_boundary_steps"], 3)

    def test_05_monotonic_float_top_rule5(self) -> None:
        wl = {
            "container_width": 300,
            "elements": [
                {"kind": "float", "id": "l1", "float": "left", "width": 180, "height": 80},
                {"kind": "float", "id": "l2", "float": "left", "width": 150, "height": 40},
                {"kind": "float", "id": "r1", "float": "right", "width": 60, "height": 30},
            ],
        }
        out = engine.run(wl)
        self.assertEqual(out["by_id"]["l2"]["y"], 80.0)
        self.assertEqual((out["by_id"]["r1"]["x"], out["by_id"]["r1"]["y"]), (240.0, 80.0))

    def test_06_clear_left_only_clears_left_floats(self) -> None:
        wl = {
            "container_width": 300,
            "default_char_width": 10,
            "elements": [
                {"kind": "float", "id": "fl", "float": "left", "width": 90, "height": 40},
                {"kind": "float", "id": "fr", "float": "right", "width": 100, "height": 100},
                {"kind": "paragraph", "id": "p", "clear": "left", "text": "ABCDEFGHIJ"},
            ],
        }
        out = engine.run(wl)
        self.assertEqual((out["by_id"]["p#L0"]["x"], out["by_id"]["p#L0"]["y"]), (0.0, 40.0))
        self.assertEqual(out["by_id"]["p#L0"]["available_interval"], [0.0, 200.0])

    def test_07_clear_right_only_clears_right_floats(self) -> None:
        wl = {
            "container_width": 300,
            "default_char_width": 10,
            "elements": [
                {"kind": "float", "id": "fl", "float": "left", "width": 100, "height": 100},
                {"kind": "float", "id": "fr", "float": "right", "width": 90, "height": 40},
                {"kind": "paragraph", "id": "p", "clear": "right", "text": "ABCDEFGHIJ"},
            ],
        }
        out = engine.run(wl)
        self.assertEqual((out["by_id"]["p#L0"]["x"], out["by_id"]["p#L0"]["y"]), (100.0, 40.0))
        self.assertEqual(out["by_id"]["p#L0"]["available_interval"], [100.0, 300.0])

    def test_08_clear_both_and_clear_on_floats(self) -> None:
        wl = {
            "container_width": 300,
            "elements": [
                {"kind": "float", "id": "l1", "float": "left", "width": 80, "height": 50},
                {"kind": "float", "id": "r1", "float": "right", "width": 80, "height": 90},
                {"kind": "float", "id": "l2", "float": "left", "clear": "left", "width": 70, "height": 60},
                {"kind": "float", "id": "l3", "float": "left", "clear": "both", "width": 60, "height": 20},
            ],
        }
        out = engine.run(wl)
        self.assertEqual((out["by_id"]["l2"]["x"], out["by_id"]["l2"]["y"]), (0.0, 50.0))
        self.assertEqual((out["by_id"]["l3"]["x"], out["by_id"]["l3"]["y"]), (0.0, 110.0))

    def test_09_empty_paragraph_clear_advances_flow(self) -> None:
        wl = {
            "container_width": 300,
            "elements": [
                {"kind": "float", "id": "fl", "float": "left", "width": 100, "height": 85},
                {"kind": "paragraph", "id": "ep", "clear": "left", "text": ""},
                {"kind": "float", "id": "fr", "float": "right", "width": 80, "height": 30},
            ],
        }
        out = engine.run(wl)
        self.assertEqual(out["paragraphs"]["ep"]["line_count"], 0)
        self.assertEqual(out["paragraphs"]["ep"]["start_y"], 85.0)
        self.assertEqual(out["by_id"]["fr"]["y"], 85.0)

    def test_10_oversized_char_clears_floats_zero_drop(self) -> None:
        wl = {
            "container_width": 120,
            "default_char_width": 10,
            "glyph_widths": {"@": 160},
            "elements": [
                {"kind": "float", "id": "fl", "float": "left", "width": 40, "height": 60},
                {"kind": "float", "id": "fr", "float": "right", "width": 30, "height": 40},
                {"kind": "paragraph", "id": "p", "text": "ABCDE@FG"},
            ],
        }
        out = engine.run(wl)
        self.assertEqual([ln["text"] for ln in out["lines"]], ["ABCDE", "@", "FG"])
        self.assertEqual((out["by_id"]["p#L1"]["x"], out["by_id"]["p#L1"]["y"]), (0.0, 60.0))
        self.assertEqual(out["diagnostics"]["dropped_chars"], 0)

    def test_11_oversized_left_and_right_floats_zero_drop(self) -> None:
        wl = {
            "container_width": 200,
            "elements": [
                {"kind": "float", "id": "l1", "float": "left", "width": 60, "height": 50},
                {"kind": "float", "id": "big_l", "float": "left", "width": 250, "height": 30},
                {"kind": "float", "id": "big_r", "float": "right", "width": 240, "height": 25},
            ],
        }
        out = engine.run(wl)
        self.assertEqual((out["by_id"]["big_l"]["x"], out["by_id"]["big_l"]["y"]), (0.0, 50.0))
        self.assertEqual((out["by_id"]["big_r"]["x"], out["by_id"]["big_r"]["y"]), (0.0, 80.0))
        self.assertEqual(out["diagnostics"]["dropped_boxes"], 0)

    def test_12_boundary_touching_exact_fit(self) -> None:
        wl = {
            "container_width": 300,
            "default_char_width": 10,
            "elements": [
                {"kind": "float", "id": "fl", "float": "left", "width": 100, "height": 40},
                {"kind": "float", "id": "fr", "float": "right", "width": 100, "height": 40},
                {"kind": "paragraph", "id": "p", "text": "0123456789ABCDEFGHIJ0123456789"},
            ],
        }
        out = engine.run(wl)
        self.assertEqual(out["by_id"]["p#L0"]["width"], 100.0)
        self.assertEqual(out["by_id"]["p#L0"]["x"], 100.0)
        self.assertEqual(out["by_id"]["p#L2"]["y"], 40.0)
        self.assertEqual(out["by_id"]["p#L2"]["available_interval"], [0.0, 300.0])

    def test_13_fractional_and_large_scale_release_boundary(self) -> None:
        wl = {
            "container_width": 200,
            "elements": [
                {"kind": "float", "id": "tall", "float": "left", "width": 195, "height": 50000.5},
                {"kind": "float", "id": "nxt", "float": "left", "width": 100, "height": 20.25},
            ],
        }
        out = engine.run(wl)
        self.assertEqual(out["by_id"]["nxt"]["y"], 50000.5)
        self.assertEqual(out["diagnostics"]["release_boundary_steps"], 1)

    def test_14_tall_line_avoids_deeper_intruding_float(self) -> None:
        wl = {
            "container_width": 300,
            "default_char_width": 10,
            "elements": [
                {"kind": "float", "id": "f1", "float": "left", "width": 150, "height": 30},
                {"kind": "float", "id": "f2", "float": "left", "width": 260, "height": 40},
                {"kind": "paragraph", "id": "p", "line_height": 50, "break_mode": "word", "text": "TallWord"},
            ],
        }
        out = engine.run(wl)
        self.assertEqual(out["by_id"]["p#L0"]["y"], 70.0)

    def test_15_float_margin_box_exclusions(self) -> None:
        wl = {
            "container_width": 300,
            "default_char_width": 10,
            "elements": [
                {
                    "kind": "float",
                    "id": "fl",
                    "float": "left",
                    "width": 80,
                    "height": 40,
                    "margin_left": 5,
                    "margin_right": 15,
                    "margin_top": 5,
                    "margin_bottom": 10,
                },
                {"kind": "paragraph", "id": "p", "text": "ABCD"},
                {"kind": "block", "id": "b", "clear": "left", "height": 10},
            ],
        }
        out = engine.run(wl)
        self.assertEqual(out["by_id"]["fl"]["margin_box"], [0.0, 0.0, 100.0, 55.0])
        self.assertEqual(out["by_id"]["p#L0"]["x"], 100.0)
        self.assertEqual(out["by_id"]["b"]["y"], 55.0)

    def test_16_bfc_block_narrowing_and_stepping(self) -> None:
        wl = {
            "container_width": 300,
            "elements": [
                {"kind": "float", "id": "fl", "float": "left", "width": 90, "height": 100},
                {"kind": "float", "id": "fr", "float": "right", "width": 80, "height": 50},
                {"kind": "block", "id": "b_auto", "establish_bfc": True, "min_width": 80, "height": 30},
                {"kind": "block", "id": "b_fix", "establish_bfc": True, "width": 200, "height": 30},
            ],
        }
        out = engine.run(wl)
        self.assertEqual((out["by_id"]["b_auto"]["x"], out["by_id"]["b_auto"]["width"]), (90.0, 130.0))
        self.assertEqual((out["by_id"]["b_fix"]["x"], out["by_id"]["b_fix"]["y"]), (90.0, 50.0))

    def test_17_parent_bfc_enclosure_true_vs_false(self) -> None:
        base = {
            "container_width": 300,
            "elements": [
                {"kind": "float", "id": "fl", "float": "left", "width": 100, "height": 120},
                {"kind": "block", "id": "b", "height": 20},
            ],
        }
        bfc_on = engine.run({**base, "establish_bfc": True})
        bfc_off = engine.run({**base, "establish_bfc": False})
        self.assertEqual(bfc_on["container_height"], 120.0)
        self.assertEqual(bfc_off["container_height"], 20.0)

    def test_18_nested_bfc_encloses_inner_floats_and_avoids_outer(self) -> None:
        wl = {
            "container_width": 320,
            "elements": [
                {"kind": "float", "id": "outer_l", "float": "left", "width": 100, "height": 120},
                {
                    "kind": "block",
                    "id": "inner",
                    "establish_bfc": True,
                    "width": 200,
                    "children": [
                        {"kind": "float", "id": "in_r", "float": "right", "width": 60, "height": 85},
                        {"kind": "paragraph", "id": "in_p", "text": "ABCD"},
                    ],
                },
            ],
        }
        out = engine.run(wl)
        self.assertEqual((out["by_id"]["inner"]["x"], out["by_id"]["inner"]["height"]), (100.0, 85.0))
        self.assertEqual(out["by_id"]["in_r"]["x"], 240.0)

    def test_19_margin_collapse_across_float_and_clearance(self) -> None:
        wl = {
            "container_width": 300,
            "collapse_margins": True,
            "elements": [
                {"kind": "block", "id": "a", "height": 30, "margin_bottom": 25},
                {"kind": "float", "id": "fl", "float": "left", "width": 100, "height": 90},
                {"kind": "paragraph", "id": "p", "margin_top": 15, "text": "ABCD"},
                {"kind": "block", "id": "c", "clear": "left", "margin_top": 20, "height": 20},
            ],
        }
        out = engine.run(wl)
        self.assertEqual(out["by_id"]["fl"]["y"], 55.0)
        self.assertEqual(out["by_id"]["p#L0"]["y"], 55.0)
        self.assertEqual(out["by_id"]["c"]["y"], 145.0)

    def test_20_determinism_and_zero_width_container(self) -> None:
        wl = {
            "container_width": 0,
            "elements": [
                {"kind": "float", "id": "l1", "float": "left", "width": 40, "height": 20},
                {"kind": "float", "id": "r1", "float": "right", "width": 30, "height": 25},
                {"kind": "paragraph", "id": "p", "text": "XYZ"},
            ],
        }
        o1 = engine.run(copy.deepcopy(wl))
        o2 = engine.run(copy.deepcopy(wl))
        self.assertEqual(json.dumps(o1, sort_keys=True), json.dumps(o2, sort_keys=True))
        self.assertEqual(o1["diagnostics"]["dropped_chars"], 0)
        self.assertEqual(o1["diagnostics"]["dropped_boxes"], 0)


if __name__ == "__main__":
    unittest.main()
