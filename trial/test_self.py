#!/usr/bin/env python3
"""Thorough self-test suite for CSS 2.1 float layout, wrapping, clear, and BFC engine (Order #22793)."""
from __future__ import annotations

import json
import random
import sys
import time
import unittest
from pathlib import Path
from typing import Any, Dict, List

STARTER_DIR = Path(__file__).resolve().parent / "starter"
if str(STARTER_DIR) not in sys.path:
    sys.path.insert(0, str(STARTER_DIR))

import engine  # noqa: E402

TOL = 1e-3


def _rects_overlap(a: List[float], b: List[float], tol: float = TOL) -> bool:
    """True iff two half-open rectangles [x0, y0, x1, y1] have positive interior overlap."""
    ox = min(a[2], b[2]) - max(a[0], b[0])
    oy = min(a[3], b[3]) - max(a[1], b[1])
    return ox > tol and oy > tol


class LayoutInvariantMixin:
    def assert_invariants(self: unittest.TestCase, wl: Dict[str, Any], out: Dict[str, Any]) -> None:
        self.assertEqual(out["status"], "ok")
        diag = out["diagnostics"]
        self.assertEqual(diag["dropped_chars"], 0, f"dropped chars: {diag}")
        self.assertEqual(diag["dropped_boxes"], 0, f"dropped boxes: {diag}")
        self.assertEqual(diag["total_chars_input"], diag["total_chars_placed"])
        self.assertEqual(diag["placed_count"], len(out["boxes"]))
        self.assertEqual(diag["line_count"], len(out["lines"]))

        # Container height enclosure invariant
        if out["establish_bfc"]:
            self.assertAlmostEqual(
                out["container_height"],
                max(out["normal_flow_height"], out["max_float_bottom"]),
                places=4,
            )
        else:
            self.assertAlmostEqual(out["container_height"], out["normal_flow_height"], places=4)

        # Determinism check
        out2 = engine.run(wl)
        self.assertEqual(json.dumps(out, sort_keys=True), json.dumps(out2, sort_keys=True))

        # No -0.0 in serialized JSON
        raw_json = json.dumps(out)
        self.assertNotIn("-0.0", raw_json)

        # Paragraph conservation & line span invariants
        lines_by_para: Dict[str, List[Dict[str, Any]]] = {}
        for ln in out["lines"]:
            lines_by_para.setdefault(ln["paragraph_id"], []).append(ln)
            ai = ln["available_interval"]
            self.assertLessEqual(ai[0], ai[1] + TOL, f"inverted available_interval on {ln['id']}: {ai}")
            self.assertAlmostEqual(ln["x"], ai[0], places=4, msg=f"line x != available_interval[0] on {ln['id']}")

        for pid, pinfo in out["paragraphs"].items():
            self.assertTrue(pinfo["conserved"], f"paragraph {pid} not conserved")
            plines = lines_by_para.get(pid, [])
            self.assertEqual(pinfo["line_count"], len(plines))
            reconstructed = "".join(ln["text"] for ln in plines)
            self.assertEqual(reconstructed, pinfo["text"])
            cursor = 0
            prev_y = -1.0
            for idx, ln in enumerate(plines):
                self.assertEqual(ln["line_index"], idx)
                self.assertEqual(ln["start"], cursor)
                self.assertEqual(ln["end"], cursor + len(ln["text"]))
                self.assertEqual(pinfo["text"][ln["start"] : ln["end"]], ln["text"])
                cursor = ln["end"]
                self.assertGreaterEqual(ln["y"], prev_y - TOL)
                prev_y = ln["y"]
            self.assertEqual(cursor, len(pinfo["text"]))
            if plines:
                self.assertAlmostEqual(pinfo["start_y"], plines[0]["y"], places=4)
                self.assertAlmostEqual(pinfo["end_y"], plines[-1]["y"] + plines[-1]["height"], places=4)
            else:
                self.assertAlmostEqual(pinfo["start_y"], pinfo["end_y"], places=4)

        # Per-BFC geometric invariants
        by_bfc: Dict[str, List[Dict[str, Any]]] = {}
        for b in out["boxes"]:
            by_bfc.setdefault(b["bfc_id"], []).append(b)

        for bfc_id, bfc_boxes in by_bfc.items():
            floats = [b for b in bfc_boxes if b["kind"] == "float"]
            # Monotonic float top ordering (Rule 5)
            prev_top = -1.0
            for f in floats:
                fmb = f["margin_box"]
                self.assertGreaterEqual(fmb[1], prev_top - TOL, f"Rule 5 violated in {bfc_id}: {f}")
                prev_top = fmb[1]
                # Non-negative float margin_box left coordinate inside root
                if bfc_id == "root":
                    self.assertGreaterEqual(fmb[0], -TOL, f"negative float mx0: {f}")

            # Zero float-float margin-box overlap
            for i in range(len(floats)):
                for j in range(i + 1, len(floats)):
                    a = floats[i]
                    b = floats[j]
                    self.assertFalse(
                        _rects_overlap(a["margin_box"], b["margin_box"]),
                        f"Float overlap in {bfc_id}: {a['id']} {a['margin_box']} vs {b['id']} {b['margin_box']}",
                    )

            # Zero line-float and bfc_block-float overlap
            for item in bfc_boxes:
                if item["kind"] not in ("line", "bfc_block"):
                    continue
                rect = [item["x"], item["y"], item["x"] + item["width"], item["y"] + item["height"]]
                for f in floats:
                    self.assertFalse(
                        _rects_overlap(rect, f["margin_box"]),
                        f"{item['kind']} {item['id']} {rect} overlaps float {f['id']} {f['margin_box']} in {bfc_id}",
                    )


class TestFloatLayoutAndClear(unittest.TestCase, LayoutInvariantMixin):
    def test_core_01_canonical_dual_staggered_wrapping(self) -> None:
        text = "".join(chr(ord("A") + (i % 26)) for i in range(62))
        wl = {
            "container_width": 300,
            "establish_bfc": True,
            "default_line_height": 20,
            "default_ascent": 16,
            "default_char_width": 10,
            "elements": [
                {"kind": "float", "id": "fl", "float": "left", "width": 100, "height": 60},
                {"kind": "float", "id": "fr", "float": "right", "width": 80, "height": 40},
                {"kind": "paragraph", "id": "p1", "text": text},
            ],
        }
        out = engine.run(wl)
        self.assert_invariants(wl, out)

        self.assertEqual(out["by_id"]["fl"]["margin_box"], [0.0, 0.0, 100.0, 60.0])
        self.assertEqual(out["by_id"]["fr"]["margin_box"], [220.0, 0.0, 300.0, 40.0])

        l0 = out["by_id"]["p1#L0"]
        l1 = out["by_id"]["p1#L1"]
        l2 = out["by_id"]["p1#L2"]
        l3 = out["by_id"]["p1#L3"]

        self.assertEqual((l0["x"], l0["y"], l0["width"], l0["baseline"]), (100.0, 0.0, 120.0, 16.0))
        self.assertEqual(l0["available_interval"], [100.0, 220.0])
        self.assertEqual((l0["start"], l0["end"]), (0, 12))

        self.assertEqual((l1["x"], l1["y"], l1["width"], l1["baseline"]), (100.0, 20.0, 120.0, 36.0))
        self.assertEqual(l1["available_interval"], [100.0, 220.0])
        self.assertEqual((l1["start"], l1["end"]), (12, 24))

        self.assertEqual((l2["x"], l2["y"], l2["width"], l2["baseline"]), (100.0, 40.0, 200.0, 56.0))
        self.assertEqual(l2["available_interval"], [100.0, 300.0])
        self.assertEqual((l2["start"], l2["end"]), (24, 44))

        self.assertEqual((l3["x"], l3["y"], l3["width"], l3["baseline"]), (0.0, 60.0, 180.0, 76.0))
        self.assertEqual(l3["available_interval"], [0.0, 300.0])
        self.assertEqual((l3["start"], l3["end"]), (44, 62))

        self.assertEqual(out["normal_flow_height"], 80.0)
        self.assertEqual(out["max_float_bottom"], 60.0)
        self.assertEqual(out["container_height"], 80.0)
        self.assertEqual(out["diagnostics"]["left_float_count"], 1)
        self.assertEqual(out["diagnostics"]["right_float_count"], 1)
        self.assertEqual(out["diagnostics"]["release_boundary_steps"], 0)

    def test_float_margins_and_rule5_monotonic_ordering(self) -> None:
        wl = {
            "container_width": 300,
            "elements": [
                {
                    "kind": "float",
                    "id": "f1",
                    "float": "left",
                    "width": 80,
                    "height": 50,
                    "margin_left": 10,
                    "margin_right": 10,
                    "margin_top": 5,
                    "margin_bottom": 5,
                },
                {
                    "kind": "float",
                    "id": "f2",
                    "float": "left",
                    "width": 60,
                    "height": 30,
                    "margin_left": 5,
                    "margin_right": 5,
                },
                {
                    "kind": "float",
                    "id": "f3",
                    "float": "right",
                    "width": 60,
                    "height": 40,
                    "margin_left": 10,
                    "margin_right": 10,
                    "margin_top": 10,
                },
                {"kind": "float", "id": "f4", "float": "left", "width": 100, "height": 20},
                {"kind": "float", "id": "f5", "float": "left", "width": 40, "height": 20},
                {"kind": "float", "id": "f6", "float": "right", "width": 40, "height": 20},
            ],
        }
        out = engine.run(wl)
        self.assert_invariants(wl, out)

        self.assertEqual(out["by_id"]["f1"]["x"], 10.0)
        self.assertEqual(out["by_id"]["f1"]["y"], 5.0)
        self.assertEqual(out["by_id"]["f1"]["margin_box"], [0.0, 0.0, 100.0, 60.0])
        self.assertEqual(out["by_id"]["f2"]["margin_box"], [100.0, 0.0, 170.0, 30.0])
        self.assertEqual(out["by_id"]["f3"]["x"], 230.0)
        self.assertEqual(out["by_id"]["f3"]["y"], 10.0)
        self.assertEqual(out["by_id"]["f3"]["margin_box"], [220.0, 0.0, 300.0, 50.0])
        self.assertEqual(out["by_id"]["f4"]["margin_box"], [100.0, 30.0, 200.0, 50.0])
        self.assertEqual(out["by_id"]["f5"]["margin_box"], [100.0, 50.0, 140.0, 70.0])
        self.assertEqual(out["by_id"]["f6"]["margin_box"], [260.0, 50.0, 300.0, 70.0])
        self.assertEqual(out["diagnostics"]["release_boundary_steps"], 2)
        self.assertEqual(out["diagnostics"]["max_steps_per_item"], 1)

    def test_nearest_release_boundary_never_skips_intermediate(self) -> None:
        wl = {
            "container_width": 300,
            "elements": [
                {"kind": "float", "id": "f1", "float": "left", "width": 100, "height": 50},
                {"kind": "float", "id": "f2", "float": "left", "width": 80, "height": 20},
                {"kind": "float", "id": "f3", "float": "right", "width": 100, "height": 80},
                {"kind": "float", "id": "f4", "float": "left", "width": 100, "height": 30},
            ],
        }
        out = engine.run(wl)
        self.assert_invariants(wl, out)
        self.assertEqual(out["by_id"]["f4"]["margin_box"], [100.0, 20.0, 200.0, 50.0])
        self.assertEqual(out["diagnostics"]["release_boundary_steps"], 1)

    def test_no_tucking_into_pocket_behind_active_float(self) -> None:
        wl = {
            "container_width": 300,
            "elements": [
                {"kind": "float", "id": "f1", "float": "left", "width": 100, "height": 20},
                {"kind": "float", "id": "f2", "float": "left", "width": 80, "height": 50},
                {"kind": "float", "id": "f3", "float": "right", "width": 100, "height": 80},
                {"kind": "float", "id": "f4", "float": "left", "width": 110, "height": 30},
            ],
        }
        out = engine.run(wl)
        self.assert_invariants(wl, out)
        self.assertEqual(out["by_id"]["f4"]["margin_box"], [0.0, 50.0, 110.0, 80.0])
        self.assertEqual(out["diagnostics"]["release_boundary_steps"], 2)

    def test_zero_px_corridor_no_stall_exact_release(self) -> None:
        wl = {
            "container_width": 200,
            "default_char_width": 10,
            "default_line_height": 20,
            "elements": [
                {"kind": "float", "id": "fl", "float": "left", "width": 120, "height": 60},
                {"kind": "float", "id": "fr", "float": "right", "width": 80, "height": 40},
                {"kind": "paragraph", "id": "p", "line_gap": 5, "text": "ABCDEFGHIJKLMNOP"},
            ],
        }
        out = engine.run(wl)
        self.assert_invariants(wl, out)
        # 0px corridor on [0, 40) -> L0 steps directly to y=40; L1 at y=40+20+5=65 (past fl.my1=60!)
        l0 = out["by_id"]["p#L0"]
        l1 = out["by_id"]["p#L1"]
        self.assertEqual((l0["x"], l0["y"], l0["text"]), (120.0, 40.0, "ABCDEFGH"))
        self.assertEqual(l0["available_interval"], [120.0, 200.0])
        self.assertEqual((l1["x"], l1["y"], l1["text"]), (0.0, 65.0, "IJKLMNOP"))
        self.assertEqual(l1["available_interval"], [0.0, 200.0])
        # No trailing line_gap
        self.assertEqual(out["paragraphs"]["p"]["end_y"], 85.0)
        self.assertEqual(out["normal_flow_height"], 85.0)
        self.assertEqual(out["diagnostics"]["release_boundary_steps"], 1)

    def test_tall_line_full_vertical_span_query(self) -> None:
        wl = {
            "container_width": 300,
            "default_char_width": 10,
            "default_line_height": 25,
            "default_ascent": 20,
            "elements": [
                {"kind": "float", "id": "fl", "float": "left", "width": 100, "height": 40},
                {"kind": "paragraph", "id": "p", "text": "A" * 50},
            ],
        }
        out = engine.run(wl)
        self.assert_invariants(wl, out)
        self.assertEqual(out["by_id"]["p#L0"]["available_interval"], [100.0, 300.0])
        self.assertEqual(out["by_id"]["p#L1"]["available_interval"], [100.0, 300.0])
        self.assertEqual(out["by_id"]["p#L2"]["available_interval"], [0.0, 300.0])
        self.assertEqual(out["by_id"]["p#L1"]["baseline"], 45.0)

    def test_oversized_left_and_right_floats_zero_drop_zero_overlap(self) -> None:
        wl = {
            "container_width": 200,
            "elements": [
                {"kind": "float", "id": "f1", "float": "left", "width": 80, "height": 30},
                {
                    "kind": "float",
                    "id": "f_over_r",
                    "float": "right",
                    "width": 240,
                    "height": 40,
                    "margin_left": 10,
                    "margin_right": 10,
                },
                {"kind": "float", "id": "f_over_l", "float": "left", "width": 250, "height": 25},
                {"kind": "float", "id": "f_norm", "float": "right", "width": 50, "height": 20},
            ],
        }
        out = engine.run(wl)
        self.assert_invariants(wl, out)

        self.assertEqual(out["by_id"]["f_over_r"]["x"], 10.0)
        self.assertEqual(out["by_id"]["f_over_r"]["y"], 30.0)
        self.assertEqual(out["by_id"]["f_over_r"]["margin_box"], [0.0, 30.0, 260.0, 70.0])
        self.assertEqual(out["by_id"]["f_over_l"]["margin_box"], [0.0, 70.0, 250.0, 95.0])
        self.assertEqual(out["by_id"]["f_norm"]["margin_box"], [150.0, 95.0, 200.0, 115.0])
        self.assertEqual(out["diagnostics"]["oversized_count"], 2)

    def test_oversized_char_and_word_with_active_floats(self) -> None:
        wl = {
            "container_width": 100,
            "default_char_width": 10,
            "glyph_widths": {"@": 140, " ": 5},
            "default_line_height": 20,
            "elements": [
                {"kind": "float", "id": "f1", "float": "left", "width": 40, "height": 50},
                {"kind": "paragraph", "id": "p_char", "margin_left": 8, "text": "AB@CD"},
                {"kind": "float", "id": "f2", "float": "right", "width": 30, "height": 40},
                {
                    "kind": "paragraph",
                    "id": "p_word",
                    "break_mode": "word",
                    "margin_left": 5,
                    "margin_right": 5,
                    "text": "hi SUPERLONGWORD ok",
                },
            ],
        }
        out = engine.run(wl)
        self.assert_invariants(wl, out)

        self.assertEqual(out["by_id"]["p_char#L0"]["text"], "AB")
        self.assertEqual((out["by_id"]["p_char#L0"]["x"], out["by_id"]["p_char#L0"]["y"]), (40.0, 0.0))
        self.assertEqual(out["by_id"]["p_char#L1"]["text"], "@")
        self.assertEqual((out["by_id"]["p_char#L1"]["x"], out["by_id"]["p_char#L1"]["y"]), (8.0, 50.0))
        self.assertEqual(out["by_id"]["p_char#L2"]["text"], "CD")
        self.assertEqual((out["by_id"]["p_char#L2"]["x"], out["by_id"]["p_char#L2"]["y"]), (8.0, 70.0))

        self.assertEqual(out["by_id"]["p_word#L0"]["text"], "hi ")
        self.assertEqual((out["by_id"]["p_word#L0"]["x"], out["by_id"]["p_word#L0"]["y"]), (5.0, 90.0))
        self.assertEqual(out["by_id"]["p_word#L1"]["text"], "SUPERLONGWORD")
        self.assertEqual((out["by_id"]["p_word#L1"]["x"], out["by_id"]["p_word#L1"]["y"]), (5.0, 130.0))
        self.assertEqual(out["by_id"]["p_word#L2"]["text"], " ok")
        self.assertEqual((out["by_id"]["p_word#L2"]["x"], out["by_id"]["p_word#L2"]["y"]), (5.0, 150.0))
        self.assertEqual(out["diagnostics"]["oversized_count"], 2)

    def test_clear_modes_and_margin_collapse_true_and_false_across_floats(self) -> None:
        wl = {
            "container_width": 300,
            "collapse_margins": True,
            "elements": [
                {"kind": "block", "id": "b0", "height": 20, "margin_bottom": 25},
                {"kind": "float", "id": "fl", "float": "left", "width": 80, "height": 60},
                {"kind": "float", "id": "fr", "float": "right", "width": 80, "height": 100},
                {"kind": "block", "id": "b1", "height": 10, "margin_top": 15, "margin_bottom": 10},
                {"kind": "block", "id": "b_cl", "height": 10, "clear": "left", "margin_top": 5},
                {"kind": "block", "id": "b_noop", "height": 10, "clear": "left"},
                {"kind": "paragraph", "id": "p_cr", "clear": "right", "text": "HI"},
                {"kind": "float", "id": "fl2", "float": "left", "width": 60, "height": 50},
                {"kind": "float", "id": "fr2", "float": "right", "width": 60, "height": 30},
                {"kind": "float", "id": "f_cb", "float": "left", "width": 50, "height": 20, "clear": "both"},
                {"kind": "paragraph", "id": "ep_cb", "clear": "both", "text": "", "margin_bottom": 15},
                {"kind": "block", "id": "b_after", "height": 20, "margin_top": 5},
            ],
        }
        out = engine.run(wl)
        self.assert_invariants(wl, out)

        self.assertEqual(out["by_id"]["b1"]["y"], 45.0)
        self.assertEqual(out["by_id"]["b1"]["x"], 0.0)
        self.assertEqual(out["by_id"]["b1"]["width"], 300.0)
        self.assertEqual(out["by_id"]["b_cl"]["y"], 105.0)
        self.assertEqual(out["by_id"]["b_noop"]["y"], 115.0)
        self.assertEqual(out["by_id"]["p_cr#L0"]["y"], 145.0)
        self.assertEqual(out["by_id"]["p_cr#L0"]["clear"], "right")
        self.assertEqual(out["by_id"]["f_cb"]["y"], 215.0)
        self.assertEqual(out["paragraphs"]["ep_cb"]["line_count"], 0)
        self.assertEqual(out["paragraphs"]["ep_cb"]["start_y"], 235.0)
        self.assertEqual(out["paragraphs"]["ep_cb"]["end_y"], 235.0)
        self.assertEqual(out["by_id"]["b_after"]["y"], 250.0)
        self.assertEqual(out["diagnostics"]["cleared_count"], 4)

        # Verify collapse_margins=False does not collapse across float
        wl_nc = {
            "container_width": 300,
            "collapse_margins": False,
            "elements": [
                {"kind": "block", "id": "b0", "height": 20, "margin_bottom": 25},
                {"kind": "float", "id": "fl", "float": "left", "width": 80, "height": 60},
                {"kind": "block", "id": "b1", "height": 10, "margin_top": 15},
            ],
        }
        out_nc = engine.run(wl_nc)
        self.assert_invariants(wl_nc, out_nc)
        self.assertEqual(out_nc["by_id"]["fl"]["y"], 45.0)
        self.assertEqual(out_nc["by_id"]["b1"]["y"], 60.0)

    def test_bfc_enclosure_true_vs_false(self) -> None:
        base = {
            "container_width": 300,
            "elements": [
                {"kind": "float", "id": "f1", "float": "left", "width": 100, "height": 120},
                {"kind": "block", "id": "b1", "height": 30},
            ],
        }
        out_true = engine.run({**base, "establish_bfc": True})
        out_false = engine.run({**base, "establish_bfc": False})
        self.assert_invariants({**base, "establish_bfc": True}, out_true)
        self.assert_invariants({**base, "establish_bfc": False}, out_false)

        self.assertEqual(out_true["container_height"], 120.0)
        self.assertEqual(out_false["container_height"], 30.0)
        self.assertEqual(out_false["max_float_bottom"], 120.0)

    def test_bfc_block_explicit_and_auto_width_avoidance_and_narrowing(self) -> None:
        wl = {
            "container_width": 300,
            "elements": [
                {"kind": "float", "id": "fl", "float": "left", "width": 100, "height": 60},
                {"kind": "float", "id": "fr", "float": "right", "width": 80, "height": 40},
                {"kind": "block", "id": "bfc_narrow", "establish_bfc": True, "height": 30},
                {"kind": "block", "id": "bfc_step", "establish_bfc": True, "width": 150, "height": 20},
                {"kind": "block", "id": "bfc_full", "establish_bfc": True, "min_width": 250, "height": 20},
            ],
        }
        out = engine.run(wl)
        self.assert_invariants(wl, out)

        self.assertEqual(
            (out["by_id"]["bfc_narrow"]["x"], out["by_id"]["bfc_narrow"]["y"], out["by_id"]["bfc_narrow"]["width"]),
            (100.0, 0.0, 120.0),
        )
        self.assertEqual(
            (out["by_id"]["bfc_step"]["x"], out["by_id"]["bfc_step"]["y"], out["by_id"]["bfc_step"]["width"]),
            (100.0, 40.0, 150.0),
        )
        self.assertEqual(
            (out["by_id"]["bfc_full"]["x"], out["by_id"]["bfc_full"]["y"], out["by_id"]["bfc_full"]["width"]),
            (0.0, 60.0, 300.0),
        )

    def test_bfc_auto_width_never_squashes_in_zero_corridor(self) -> None:
        wl = {
            "container_width": 200,
            "elements": [
                {"kind": "float", "id": "fl", "float": "left", "width": 100, "height": 40},
                {"kind": "float", "id": "fr", "float": "right", "width": 100, "height": 60},
                {"kind": "block", "id": "bfc", "establish_bfc": True, "height": 20},
            ],
        }
        out = engine.run(wl)
        self.assert_invariants(wl, out)
        self.assertEqual(
            (out["by_id"]["bfc"]["x"], out["by_id"]["bfc"]["y"], out["by_id"]["bfc"]["width"]),
            (0.0, 40.0, 100.0),
        )
        self.assertEqual(out["diagnostics"]["release_boundary_steps"], 1)

    def test_bfc_intruding_deeper_float_multi_round_narrowing_and_stepping(self) -> None:
        # Round 1: char-mode paragraph fits beside inner floats; narrowing reflows inner floats taller!
        wl_char = {
            "container_width": 300,
            "default_char_width": 10,
            "default_line_height": 20,
            "default_ascent": 16,
            "elements": [
                {"kind": "float", "id": "f1", "float": "left", "width": 50, "height": 20},
                {"kind": "float", "id": "f2", "float": "right", "width": 120, "height": 60, "clear": "left"},
                {
                    "kind": "block",
                    "id": "card",
                    "establish_bfc": True,
                    "children": [
                        {"kind": "float", "id": "if1", "float": "left", "width": 100, "height": 30},
                        {"kind": "float", "id": "if2", "float": "left", "width": 100, "height": 30},
                        {"kind": "paragraph", "id": "cp", "text": "HELLO"},
                    ],
                },
            ],
        }
        out_c = engine.run(wl_char)
        self.assert_invariants(wl_char, out_c)
        card = out_c["by_id"]["card"]
        self.assertEqual((card["x"], card["y"], card["width"], card["height"]), (50.0, 0.0, 130.0, 60.0))
        self.assertEqual(out_c["by_id"]["cp#L0"]["text"], "HEL")
        self.assertEqual((out_c["by_id"]["cp#L0"]["x"], out_c["by_id"]["cp#L0"]["y"]), (150.0, 0.0))
        self.assertEqual(out_c["by_id"]["cp#L0"]["available_interval"], [150.0, 180.0])
        self.assertEqual(out_c["by_id"]["cp#L1"]["text"], "LO")
        self.assertEqual((out_c["by_id"]["cp#L1"]["x"], out_c["by_id"]["cp#L1"]["y"]), (150.0, 20.0))

        # Round 2: word-mode "HELLO" (50px > 30px) drops to y=60 -> height grows to 80 -> hits f3 at [0, 70, 80, 120]!
        # Triggers second monotonic narrowing: eff_left 50 -> 80, eff_right 180 -> width 100!
        wl_multi = {
            "container_width": 300,
            "default_char_width": 10,
            "default_line_height": 20,
            "elements": [
                {"kind": "float", "id": "f1", "float": "left", "width": 50, "height": 20},
                {"kind": "float", "id": "f2", "float": "right", "width": 120, "height": 50, "clear": "left"},
                {"kind": "float", "id": "f3", "float": "left", "width": 80, "height": 50, "clear": "right"},
                {
                    "kind": "block",
                    "id": "card",
                    "establish_bfc": True,
                    "children": [
                        {"kind": "float", "id": "if1", "float": "left", "width": 100, "height": 30},
                        {"kind": "float", "id": "if2", "float": "left", "width": 100, "height": 30},
                        {"kind": "paragraph", "id": "cp", "break_mode": "word", "text": "HELLO"},
                    ],
                },
            ],
        }
        out_m = engine.run(wl_multi)
        self.assert_invariants(wl_multi, out_m)
        card_m = out_m["by_id"]["card"]
        self.assertEqual((card_m["x"], card_m["y"], card_m["width"], card_m["height"]), (80.0, 0.0, 100.0, 80.0))
        self.assertEqual((out_m["by_id"]["cp#L0"]["x"], out_m["by_id"]["cp#L0"]["y"]), (80.0, 60.0))
        self.assertEqual(out_m["by_id"]["cp#L0"]["available_interval"], [80.0, 180.0])

        # Round 3: Deeper float forces narrowing below min_width -> steps to intermediate release boundary y=40!
        wl_step = {
            "container_width": 300,
            "elements": [
                {"kind": "float", "id": "f1", "float": "left", "width": 100, "height": 40},
                {"kind": "float", "id": "f2", "float": "right", "width": 100, "height": 50, "clear": "left"},
                {
                    "kind": "block",
                    "id": "card",
                    "establish_bfc": True,
                    "min_width": 150,
                    "children": [{"kind": "block", "id": "inner_b", "height": 60}],
                },
            ],
        }
        out_s = engine.run(wl_step)
        self.assert_invariants(wl_step, out_s)
        card_s = out_s["by_id"]["card"]
        self.assertEqual((card_s["x"], card_s["y"], card_s["width"], card_s["height"]), (0.0, 40.0, 200.0, 60.0))
        self.assertEqual(out_s["by_id"]["inner_b"]["y"], 40.0)
        self.assertEqual(out_s["diagnostics"]["release_boundary_steps"], 1)

    def test_oversized_bfc_clears_gap_separated_deeper_float(self) -> None:
        wl = {
            "container_width": 100,
            "elements": [
                {"kind": "float", "id": "f1", "float": "left", "width": 40, "height": 30},
                {"kind": "float", "id": "f_tall", "float": "left", "width": 40, "height": 50},
                {"kind": "float", "id": "f2", "float": "left", "width": 60, "height": 30},
                {
                    "kind": "block",
                    "id": "over_bfc",
                    "establish_bfc": True,
                    "min_width": 140,
                    "margin_left": 10,
                    "children": [{"kind": "block", "id": "c1", "height": 40}],
                },
            ],
        }
        out = engine.run(wl)
        self.assert_invariants(wl, out)
        ob = out["by_id"]["over_bfc"]
        self.assertEqual((ob["x"], ob["y"], ob["width"], ob["height"]), (10.0, 80.0, 140.0, 40.0))
        self.assertEqual(out["by_id"]["c1"]["x"], 10.0)
        self.assertEqual(out["by_id"]["c1"]["y"], 80.0)
        self.assertEqual(out["diagnostics"]["oversized_count"], 1)

    def test_three_level_nested_bfc_translation_and_isolation(self) -> None:
        wl = {
            "container_width": 400,
            "default_char_width": 10,
            "default_line_height": 20,
            "default_ascent": 15,
            "elements": [
                {"kind": "float", "id": "r_fl", "float": "left", "width": 60, "height": 100},
                {
                    "kind": "block",
                    "id": "outer",
                    "establish_bfc": True,
                    "margin_top": 10,
                    "children": [
                        {"kind": "float", "id": "o_fl", "float": "left", "width": 40, "height": 80},
                        {
                            "kind": "block",
                            "id": "inner",
                            "establish_bfc": True,
                            "margin_top": 5,
                            "children": [
                                {"kind": "float", "id": "i_fr", "float": "right", "width": 50, "height": 40},
                                {"kind": "paragraph", "id": "deep_p", "text": "ABCDEFGH"},
                            ],
                        },
                    ],
                },
            ],
        }
        out = engine.run(wl)
        self.assert_invariants(wl, out)

        self.assertEqual(out["by_id"]["outer"]["x"], 60.0)
        self.assertEqual(out["by_id"]["outer"]["y"], 10.0)
        self.assertEqual(out["by_id"]["outer"]["width"], 340.0)
        self.assertEqual(out["by_id"]["outer"]["height"], 80.0)

        self.assertEqual(out["by_id"]["inner"]["bfc_id"], "outer")
        self.assertEqual(out["by_id"]["inner"]["x"], 100.0)
        self.assertEqual(out["by_id"]["inner"]["y"], 15.0)
        self.assertEqual(out["by_id"]["inner"]["width"], 300.0)
        self.assertEqual(out["by_id"]["inner"]["height"], 40.0)

        ln = out["by_id"]["deep_p#L0"]
        self.assertEqual(ln["bfc_id"], "inner")
        self.assertEqual((ln["x"], ln["y"], ln["baseline"]), (100.0, 15.0, 30.0))
        self.assertEqual(ln["available_interval"], [100.0, 350.0])
        self.assertEqual(out["paragraphs"]["deep_p"]["start_y"], 15.0)
        self.assertEqual(out["paragraphs"]["deep_p"]["end_y"], 35.0)

    def test_non_bfc_block_with_children_shares_parent_bfc(self) -> None:
        wl = {
            "container_width": 300,
            "establish_bfc": True,
            "default_char_width": 10,
            "default_line_height": 20,
            "elements": [
                {"kind": "float", "id": "f_out", "float": "left", "width": 80, "height": 50},
                {
                    "kind": "block",
                    "id": "div",
                    "establish_bfc": False,
                    "margin_left": 10,
                    "children": [
                        {"kind": "float", "id": "f_in", "float": "right", "width": 60, "height": 100},
                        {"kind": "paragraph", "id": "p_in", "text": "ABCD"},
                    ],
                },
                {"kind": "block", "id": "after", "height": 20, "clear": "right"},
            ],
        }
        out = engine.run(wl)
        self.assert_invariants(wl, out)

        self.assertEqual(out["by_id"]["div"]["height"], 20.0)
        self.assertEqual(out["by_id"]["f_in"]["bfc_id"], "root")
        self.assertEqual(out["by_id"]["p_in#L0"]["x"], 80.0)
        self.assertEqual(out["by_id"]["after"]["y"], 100.0)
        self.assertEqual(out["max_float_bottom"], 100.0)

    def test_fractional_boundary_touching_and_single_pass_rounding(self) -> None:
        # 0.1 + 0.2 == 0.30000000000000004 in IEEE-754 -> must still fit exact boundary via EPS!
        wl = {
            "container_width": 0.3,
            "default_char_width": 0.1,
            "default_line_height": 0.3,
            "default_ascent": 0.2,
            "elements": [
                {"kind": "paragraph", "id": "p", "text": "ABC"},
                {
                    "kind": "block",
                    "id": "b1",
                    "establish_bfc": True,
                    "margin_left": 1.0 / 3.0,
                    "width": 1.0,
                    "children": [
                        {
                            "kind": "block",
                            "id": "b2",
                            "establish_bfc": True,
                            "margin_left": 1.0 / 3.0,
                            "width": 1.0 / 3.0,
                            "height": 1.0 / 3.0,
                        }
                    ],
                },
            ],
        }
        out = engine.run(wl)
        self.assert_invariants(wl, out)
        # "ABC" = 0.1 + 0.1 + 0.1 == 0.3 fits on single line!
        self.assertEqual(out["paragraphs"]["p"]["line_count"], 1)
        self.assertEqual(out["by_id"]["p#L0"]["text"], "ABC")
        # 1/3 + 1/3 = 0.666666... -> single-pass round4 gives 0.6667 (not 0.3333 + 0.3333 = 0.6666!)
        self.assertEqual(out["by_id"]["b2"]["x"], 0.6667)

    def test_degenerate_zero_height_floats_zero_width_container_and_excess_margins(self) -> None:
        wl1 = {
            "container_width": 200,
            "default_char_width": 10,
            "default_line_height": 20,
            "glyph_widths": {"\u200b": 0.0},
            "elements": [
                {"kind": "float", "id": "fz", "float": "left", "width": 150, "height": 0},
                {"kind": "paragraph", "id": "p", "text": "A\u200bB"},
            ],
        }
        out1 = engine.run(wl1)
        self.assert_invariants(wl1, out1)
        self.assertEqual(out1["by_id"]["p#L0"]["x"], 0.0)
        self.assertEqual(out1["by_id"]["p#L0"]["width"], 20.0)

        wl2 = {
            "container_width": 0,
            "default_char_width": 10,
            "default_line_height": 20,
            "elements": [
                {"kind": "float", "id": "f1", "float": "left", "width": 50, "height": 30},
                {"kind": "float", "id": "f2", "float": "right", "width": 40, "height": 20},
                {"kind": "paragraph", "id": "p", "text": "AB"},
                {"kind": "block", "id": "b", "establish_bfc": True, "height": 15},
            ],
        }
        out2 = engine.run(wl2)
        self.assert_invariants(wl2, out2)
        self.assertEqual(out2["by_id"]["f1"]["margin_box"], [0.0, 0.0, 50.0, 30.0])
        self.assertEqual(out2["by_id"]["f2"]["margin_box"], [0.0, 30.0, 40.0, 50.0])
        self.assertEqual(out2["by_id"]["p#L0"]["y"], 50.0)
        self.assertEqual(out2["by_id"]["p#L1"]["y"], 70.0)
        self.assertEqual(out2["by_id"]["b"]["y"], 90.0)

        wl3 = {
            "container_width": 100,
            "elements": [
                {"kind": "float", "id": "f1", "float": "left", "width": 40, "height": 30},
                {"kind": "paragraph", "id": "p", "margin_left": 60, "margin_right": 60, "text": "XY"},
                {"kind": "block", "id": "b", "establish_bfc": True, "margin_left": 70, "margin_right": 50, "height": 20},
            ],
        }
        out3 = engine.run(wl3)
        self.assert_invariants(wl3, out3)
        self.assertEqual(out3["by_id"]["p#L0"]["y"], 30.0)
        self.assertEqual(out3["by_id"]["p#L0"]["x"], 60.0)
        self.assertEqual(out3["by_id"]["p#L0"]["available_interval"], [60.0, 60.0])
        self.assertEqual(out3["by_id"]["b"]["x"], 70.0)

    def test_randomized_fuzz_invariants(self) -> None:
        rng = random.Random(22793)
        clear_choices = ["none", "none", "none", "left", "right", "both"]

        for trial in range(60):
            cw = rng.choice([0.0, 60.0, 120.0, 200.0, 300.0, 450.0])
            elements: List[Dict[str, Any]] = []
            n_elems = rng.randint(5, 25)
            for idx in range(n_elems):
                kind = rng.choices(["float", "paragraph", "block"], weights=[5, 3, 3])[0]
                eid = f"t{trial}_e{idx}"
                clear = rng.choice(clear_choices)
                mt = rng.choice([0.0, 0.0, 5.0, 12.0])
                mb = rng.choice([0.0, 0.0, 8.0, 15.0])
                ml = rng.choice([0.0, 0.0, 5.0, 20.0])
                mr = rng.choice([0.0, 0.0, 5.0, 20.0])

                if kind == "float":
                    elements.append(
                        {
                            "kind": "float",
                            "id": eid,
                            "float": rng.choice(["left", "right"]),
                            "width": rng.choice([0.0, 30.0, 60.0, 100.0, 180.0, cw + 40.0]),
                            "height": rng.choice([0.0, 15.0, 35.0, 60.0, 90.0]),
                            "clear": clear,
                            "margin_top": mt,
                            "margin_right": mr,
                            "margin_bottom": mb,
                            "margin_left": ml,
                        }
                    )
                elif kind == "paragraph":
                    mode = rng.choice(["char", "word"])
                    if rng.random() < 0.15:
                        text = ""
                    else:
                        words = [
                            "".join(rng.choices("abcWi@", k=rng.randint(1, 7)))
                            for _ in range(rng.randint(1, 8))
                        ]
                        text = " ".join(words)
                    elements.append(
                        {
                            "kind": "paragraph",
                            "id": eid,
                            "text": text,
                            "break_mode": mode,
                            "line_height": rng.choice([12.0, 20.0, 28.0]),
                            "ascent": 10.0,
                            "line_gap": rng.choice([0.0, 4.0]),
                            "clear": clear,
                            "margin_top": mt,
                            "margin_right": mr,
                            "margin_bottom": mb,
                            "margin_left": ml,
                        }
                    )
                else:
                    is_bfc = rng.choice([True, False])
                    elem: Dict[str, Any] = {
                        "kind": "block",
                        "id": eid,
                        "establish_bfc": is_bfc,
                        "clear": clear,
                        "margin_top": mt,
                        "margin_right": mr,
                        "margin_bottom": mb,
                        "margin_left": ml,
                    }
                    if rng.random() < 0.5:
                        elem["width"] = rng.choice([40.0, 100.0, cw + 30.0])
                    else:
                        elem["min_width"] = rng.choice([0.0, 50.0, 140.0])
                    if rng.random() < 0.5:
                        elem["height"] = rng.choice([0.0, 20.0, 45.0])
                    if is_bfc and rng.random() < 0.5:
                        elem["children"] = [
                            {
                                "kind": "float",
                                "id": f"{eid}_cf",
                                "float": rng.choice(["left", "right"]),
                                "width": rng.choice([30.0, 70.0]),
                                "height": rng.choice([25.0, 55.0]),
                            },
                            {
                                "kind": "paragraph",
                                "id": f"{eid}_cp",
                                "text": "hello world",
                                "break_mode": rng.choice(["char", "word"]),
                            },
                        ]
                    elements.append(elem)

            wl = {
                "container_width": cw,
                "establish_bfc": rng.choice([True, False]),
                "collapse_margins": rng.choice([True, False]),
                "default_char_width": 10.0,
                "glyph_widths": {"W": 22.0, "i": 4.0, "@": 85.0, " ": 6.0},
                "elements": elements,
            }
            out = engine.run(wl)
            self.assert_invariants(wl, out)

    def test_large_scale_performance_and_bounded_steps(self) -> None:
        elements: List[Dict[str, Any]] = []
        for i in range(300):
            elements.append(
                {
                    "kind": "float",
                    "id": f"f{i}",
                    "float": "left" if i % 2 == 0 else "right",
                    "width": 40 + (i % 5) * 15,
                    "height": 20 + (i % 7) * 10,
                }
            )
        elements.append({"kind": "paragraph", "id": "big_p", "text": "ABCDEFGHIJ " * 300, "break_mode": "word"})
        wl = {"container_width": 400, "elements": elements}
        t0 = time.perf_counter()
        out = engine.run(wl)
        elapsed = time.perf_counter() - t0
        self.assert_invariants(wl, out)
        self.assertLess(elapsed, 1.0, f"Too slow: {elapsed:.3f}s")
        self.assertLessEqual(out["diagnostics"]["max_steps_per_item"], 300)


if __name__ == "__main__":
    unittest.main()
