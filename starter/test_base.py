#!/usr/bin/env python3
"""Baseline smoke tests (8 non-float block/paragraph cases) that both starter and reference solutions must pass."""
from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

import engine


class TestBaselineSmoke(unittest.TestCase):
    def test_01_cli_sample_invocation(self) -> None:
        sample = Path(__file__).resolve().parent / "sample.json"
        proc = subprocess.run(
            [sys.executable, str(Path(__file__).resolve().parent / "engine.py"), str(sample)],
            capture_output=True,
            text=True,
            check=True,
        )
        out = json.loads(proc.stdout)
        self.assertEqual(out["status"], "ok")
        self.assertEqual(out["diagnostics"]["dropped_chars"], 0)
        self.assertEqual(out["diagnostics"]["dropped_boxes"], 0)
        # header [0..30] + collapsed(10,10)=10 -> intro line0 "ABCDEFGHIJKL" [40..60], line1 "MNOP" [64..84] -> footer [92..116]
        self.assertEqual(out["by_id"]["intro#L0"]["text"], "ABCDEFGHIJKL")
        self.assertEqual((out["by_id"]["intro#L0"]["start"], out["by_id"]["intro#L0"]["end"]), (0, 12))
        self.assertEqual(out["by_id"]["intro#L0"]["baseline"], 56.0)
        self.assertEqual(out["by_id"]["intro#L0"]["available_interval"], [0.0, 120.0])
        self.assertEqual(out["by_id"]["intro#L1"]["text"], "MNOP")
        self.assertEqual((out["by_id"]["intro#L1"]["start"], out["by_id"]["intro#L1"]["end"]), (12, 16))
        self.assertEqual(out["by_id"]["intro#L1"]["y"], 64.0)
        self.assertEqual(out["by_id"]["intro#L1"]["baseline"], 80.0)
        self.assertEqual(out["by_id"]["footer"]["y"], 92.0)
        self.assertEqual(out["container_height"], 116.0)

    def test_02_vertical_blocks_auto_and_explicit_width(self) -> None:
        wl = {
            "container_width": 400,
            "elements": [
                {"kind": "block", "id": "b1", "height": 50, "margin_left": 20, "margin_right": 30},
                {"kind": "block", "id": "b2", "width": 180, "height": 40, "margin_left": 15},
            ],
        }
        out = engine.run(wl)
        self.assertEqual(out["by_id"]["b1"]["x"], 20.0)
        self.assertEqual(out["by_id"]["b1"]["width"], 350.0)
        self.assertEqual(out["by_id"]["b2"]["x"], 15.0)
        self.assertEqual(out["by_id"]["b2"]["y"], 50.0)
        self.assertEqual(out["by_id"]["b2"]["width"], 180.0)
        self.assertEqual(out["container_height"], 90.0)

    def test_03_normal_block_margin_collapsing(self) -> None:
        wl = {
            "container_width": 300,
            "collapse_margins": True,
            "elements": [
                {"kind": "block", "id": "a", "height": 30, "margin_top": 10, "margin_bottom": 25},
                {"kind": "block", "id": "b", "height": 40, "margin_top": 15, "margin_bottom": 12},
            ],
        }
        out = engine.run(wl)
        self.assertEqual(out["by_id"]["a"]["y"], 10.0)
        self.assertEqual(out["by_id"]["b"]["y"], 65.0)
        self.assertEqual(out["container_height"], 117.0)

    def test_04_normal_block_non_collapsing_margins(self) -> None:
        wl = {
            "container_width": 300,
            "collapse_margins": False,
            "elements": [
                {"kind": "block", "id": "a", "height": 30, "margin_top": 10, "margin_bottom": 25},
                {"kind": "block", "id": "b", "height": 40, "margin_top": 15, "margin_bottom": 12},
            ],
        }
        out = engine.run(wl)
        self.assertEqual(out["by_id"]["a"]["y"], 10.0)
        self.assertEqual(out["by_id"]["b"]["y"], 80.0)
        self.assertEqual(out["container_height"], 132.0)

    def test_05_paragraph_char_wrapping_with_glyph_widths(self) -> None:
        wl = {
            "container_width": 45,
            "default_char_width": 10,
            "glyph_widths": {"W": 20, "i": 5},
            "default_line_height": 18,
            "default_ascent": 14,
            "elements": [
                {"kind": "paragraph", "id": "p", "line_gap": 2, "text": "WiWiA"}
            ],
        }
        out = engine.run(wl)
        # W(20)+i(5)+W(20)=45 fits on line 0; i(5)+A(10)=15 on line 1
        self.assertEqual(out["by_id"]["p#L0"]["text"], "WiW")
        self.assertEqual(out["by_id"]["p#L0"]["width"], 45.0)
        self.assertEqual(out["by_id"]["p#L0"]["baseline"], 14.0)
        self.assertEqual(out["by_id"]["p#L1"]["text"], "iA")
        self.assertEqual(out["by_id"]["p#L1"]["y"], 20.0)
        self.assertEqual(out["by_id"]["p#L1"]["baseline"], 34.0)
        self.assertTrue(out["paragraphs"]["p"]["conserved"])

    def test_06_paragraph_word_break_mode_character_conservation(self) -> None:
        wl = {
            "container_width": 80,
            "default_char_width": 10,
            "glyph_widths": {" ": 6},
            "elements": [
                {"kind": "paragraph", "id": "p", "break_mode": "word", "text": "hello world wide"}
            ],
        }
        out = engine.run(wl)
        # "hello "(56) fits; "world"(50) won't fit -> L0="hello ", L1="world ", L2="wide"
        self.assertEqual([ln["text"] for ln in out["lines"]], ["hello ", "world ", "wide"])
        self.assertEqual("".join(ln["text"] for ln in out["lines"]), "hello world wide")
        self.assertEqual(out["diagnostics"]["dropped_chars"], 0)

    def test_07_oversized_char_no_floats_zero_drop(self) -> None:
        wl = {
            "container_width": 30,
            "default_char_width": 10,
            "glyph_widths": {"@": 50},
            "elements": [
                {"kind": "paragraph", "id": "p", "text": "AB@CD"}
            ],
        }
        out = engine.run(wl)
        self.assertEqual(out["diagnostics"]["dropped_chars"], 0)
        self.assertEqual([ln["text"] for ln in out["lines"]], ["AB", "@", "CD"])
        self.assertEqual(out["by_id"]["p#L1"]["width"], 50.0)
        self.assertEqual(out["by_id"]["p#L1"]["x"], 0.0)

    def test_08_empty_paragraph_and_bfc_children_without_floats(self) -> None:
        empty = engine.run({
            "container_width": 200,
            "elements": [{"kind": "paragraph", "id": "ep", "text": ""}],
        })
        self.assertEqual(empty["lines"], [])
        self.assertTrue(empty["paragraphs"]["ep"]["conserved"])
        self.assertEqual(empty["container_height"], 0.0)

        nested = engine.run(
            {
                "container_width": 300,
                "elements": [
                    {
                        "kind": "block",
                        "id": "card",
                        "establish_bfc": True,
                        "width": 200,
                        "children": [
                            {"kind": "block", "id": "c1", "height": 25},
                            {"kind": "paragraph", "id": "cp", "text": "ABCD"},
                        ],
                    }
                ],
            }
        )
        self.assertEqual(nested["by_id"]["card"]["height"], 45.0)
        self.assertEqual(nested["by_id"]["cp#L0"]["y"], 25.0)
        self.assertEqual(nested["container_height"], 45.0)


if __name__ == "__main__":
    unittest.main()
