#!/usr/bin/env python3
"""Starter CSS Block & Paragraph Layout Engine (Float Exclusion, Wrapping, Clear & BFC Avoidance Unimplemented).

ClawHunt Order #22793 (Bid #93482 · B6 Feature Implementation · Browser Engine · Expert · #13780).
Pure Python 3.12 standard library only.
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

EPS = 1e-9


@dataclass
class BoxMargins:
    top: float = 0.0
    right: float = 0.0
    bottom: float = 0.0
    left: float = 0.0


def _round4(val: float) -> float:
    out = round(float(val), 4)
    return 0.0 if abs(out) < 1e-9 else out


def _parse_margins(raw: Dict[str, Any]) -> BoxMargins:
    return BoxMargins(
        top=max(0.0, float(raw.get("margin_top", 0.0))),
        right=max(0.0, float(raw.get("margin_right", 0.0))),
        bottom=max(0.0, float(raw.get("margin_bottom", 0.0))),
        left=max(0.0, float(raw.get("margin_left", 0.0))),
    )


def _tokenize_paragraph(text: str, break_mode: str) -> List[Tuple[int, int]]:
    """Split paragraph text into contiguous atomic spans preserving every character."""
    if not text:
        return []
    if break_mode != "word":
        return [(i, i + 1) for i in range(len(text))]
    tokens: List[Tuple[int, int]] = []
    i = 0
    n = len(text)
    while i < n:
        if text[i].isspace():
            tokens.append((i, i + 1))
            i += 1
        else:
            j = i + 1
            while j < n and not text[j].isspace():
                j += 1
            tokens.append((i, j))
            i = j
    return tokens


def _span_width(text: str, start: int, end: int, glyph_widths: Dict[str, float], default_char_w: float) -> float:
    return sum(float(glyph_widths.get(text[k], default_char_w)) for k in range(start, end))


def _count_expected(elements: List[Dict[str, Any]]) -> Tuple[int, int]:
    """Return (expected_block_and_float_count, total_input_chars)."""
    bf_count = 0
    chars = 0
    for elem in elements:
        kind = str(elem.get("kind", "block")).lower().strip()
        if kind == "paragraph":
            chars += len(str(elem.get("text", "")))
        else:
            bf_count += 1
            children = elem.get("children") or []
            if children:
                c_bf, c_ch = _count_expected(children)
                bf_count += c_bf
                chars += c_ch
    return bf_count, chars


def _make_box(
    box_id: str,
    kind: str,
    bfc_id: str,
    x: float,
    y: float,
    width: float,
    height: float,
    margins: BoxMargins,
    clear_mode: str = "none",
    float_side: Optional[str] = None,
    paragraph_id: Optional[str] = None,
    line_index: Optional[int] = None,
    span: Optional[Tuple[int, int]] = None,
    text: Optional[str] = None,
    baseline: Optional[float] = None,
    available_interval: Optional[Tuple[float, float]] = None,
) -> Dict[str, Any]:
    box: Dict[str, Any] = {
        "id": box_id,
        "kind": kind,
        "bfc_id": bfc_id,
        "clear": clear_mode,
        "x": _round4(x),
        "y": _round4(y),
        "width": _round4(width),
        "height": _round4(height),
        "margin_box": [
            _round4(x - margins.left),
            _round4(y - margins.top),
            _round4(x + width + margins.right),
            _round4(y + height + margins.bottom),
        ],
    }
    if float_side is not None:
        box["float"] = float_side
    if paragraph_id is not None:
        box["paragraph_id"] = paragraph_id
    if line_index is not None:
        box["line_index"] = line_index
    if span is not None:
        box["start"] = span[0]
        box["end"] = span[1]
    if text is not None:
        box["text"] = text
    if baseline is not None:
        box["baseline"] = _round4(baseline)
    if available_interval is not None:
        box["available_interval"] = [_round4(available_interval[0]), _round4(available_interval[1])]
    return box


def _layout_naive_bfc(
    elements: List[Dict[str, Any]],
    container_width: float,
    bfc_id: str,
    default_line_height: float,
    default_ascent: float,
    default_char_w: float,
    glyph_widths: Dict[str, float],
    collapse_margins: bool,
    offset_x: float = 0.0,
    offset_y: float = 0.0,
) -> Tuple[List[Dict[str, Any]], Dict[str, Dict[str, Any]], float, float, Dict[str, int]]:
    """Naive starter layout: handles normal blocks & non-float paragraphs; floats & clear unimplemented."""
    boxes: List[Dict[str, Any]] = []
    paragraphs: Dict[str, Dict[str, Any]] = {}
    prev_border_bottom = 0.0
    pending_margin = 0.0
    has_prev_block = False
    stats = {
        "release_boundary_steps": 0,
        "max_steps_per_item": 0,
        "left_float_count": 0,
        "right_float_count": 0,
        "cleared_count": 0,
        "oversized_count": 0,
    }

    for elem in elements:
        kind = str(elem.get("kind", "block")).lower().strip()
        elem_id = str(elem["id"])
        margins = _parse_margins(elem)
        clear_mode = str(elem.get("clear", "none")).lower().strip()

        if kind == "float":
            # TODO: Implement CSS 2.1 left/right float exclusion intervals, monotonic top ordering,
            # clear, nearest-release-boundary stepping, and oversized fallback.
            side = str(elem.get("float", "left")).lower().strip()
            w = max(0.0, float(elem.get("width", 0.0)))
            h = max(0.0, float(elem.get("height", 0.0)))
            flow_y = prev_border_bottom + pending_margin
            if side == "right":
                stats["right_float_count"] += 1
            else:
                stats["left_float_count"] += 1
            boxes.append(
                _make_box(
                    box_id=elem_id,
                    kind="float",
                    bfc_id=bfc_id,
                    x=offset_x + margins.left,
                    y=offset_y + flow_y + margins.top,
                    width=w,
                    height=h,
                    margins=margins,
                    clear_mode=clear_mode,
                    float_side=side,
                )
            )
            continue

        if kind == "paragraph":
            text = str(elem.get("text", ""))
            break_mode = str(elem.get("break_mode", "char")).lower().strip()
            line_h = max(0.0, float(elem.get("line_height", default_line_height)))
            ascent = max(0.0, float(elem.get("ascent", default_ascent)))
            line_gap = max(0.0, float(elem.get("line_gap", 0.0)))

            if collapse_margins and has_prev_block:
                start_y = prev_border_bottom + max(pending_margin, margins.top)
            else:
                start_y = prev_border_bottom + pending_margin + margins.top

            slot_left = margins.left
            slot_right = max(slot_left, container_width - margins.right)
            avail_w = slot_right - slot_left
            tokens = _tokenize_paragraph(text, break_mode)
            line_y = start_y
            line_index = 0
            t_idx = 0
            last_line_bottom = start_y
            zero_m = BoxMargins()
            placed_text_parts: List[str] = []

            while t_idx < len(tokens):
                s0, e0 = tokens[t_idx]
                w0 = _span_width(text, s0, e0, glyph_widths, default_char_w)
                oversized = w0 > avail_w + EPS
                if oversized:
                    stats["oversized_count"] += 1
                cur_w = w0
                cur_end = e0
                t_idx += 1

                if not oversized:
                    while t_idx < len(tokens):
                        ns, ne = tokens[t_idx]
                        nw = _span_width(text, ns, ne, glyph_widths, default_char_w)
                        if cur_w + nw <= avail_w + EPS:
                            cur_w += nw
                            cur_end = ne
                            t_idx += 1
                        else:
                            break

                piece = text[s0:cur_end]
                placed_text_parts.append(piece)
                boxes.append(
                    _make_box(
                        box_id=f"{elem_id}#L{line_index}",
                        kind="line",
                        bfc_id=bfc_id,
                        x=offset_x + slot_left,
                        y=offset_y + line_y,
                        width=cur_w,
                        height=line_h,
                        margins=zero_m,
                        clear_mode=clear_mode if line_index == 0 else "none",
                        paragraph_id=elem_id,
                        line_index=line_index,
                        span=(s0, cur_end),
                        text=piece,
                        baseline=offset_y + line_y + ascent,
                        available_interval=(offset_x + slot_left, offset_x + slot_right),
                    )
                )
                last_line_bottom = line_y + line_h
                line_y = last_line_bottom + line_gap
                line_index += 1

            paragraphs[elem_id] = {
                "id": elem_id,
                "bfc_id": bfc_id,
                "text": text,
                "line_count": line_index,
                "start_y": _round4(offset_y + start_y),
                "end_y": _round4(offset_y + last_line_bottom),
                "conserved": "".join(placed_text_parts) == text,
            }
            prev_border_bottom = last_line_bottom
            pending_margin = margins.bottom
            has_prev_block = True
            continue

        # Block or BFC block (starter does not avoid floats, apply clear, or enclose child floats)
        is_bfc = bool(elem.get("establish_bfc", False))
        raw_w = elem.get("width")
        raw_h = elem.get("height")
        min_w = max(0.0, float(elem.get("min_width", 0.0)))
        children = elem.get("children") or []

        if collapse_margins and has_prev_block:
            border_top = prev_border_bottom + max(pending_margin, margins.top)
        else:
            border_top = prev_border_bottom + pending_margin + margins.top

        if raw_w is None:
            w = max(min_w, max(0.0, container_width - margins.left - margins.right))
        else:
            w = max(0.0, float(raw_w))

        child_boxes: List[Dict[str, Any]] = []
        if is_bfc and children:
            child_boxes, child_paras, inner_flow_h, _, child_stats = _layout_naive_bfc(
                elements=children,
                container_width=w,
                bfc_id=elem_id,
                default_line_height=default_line_height,
                default_ascent=default_ascent,
                default_char_w=default_char_w,
                glyph_widths=glyph_widths,
                collapse_margins=collapse_margins,
                offset_x=offset_x + margins.left,
                offset_y=offset_y + border_top,
            )
            paragraphs.update(child_paras)
            for k in ("left_float_count", "right_float_count", "oversized_count"):
                stats[k] += child_stats[k]
            h = max(0.0, float(raw_h)) if raw_h is not None else inner_flow_h
        else:
            h = max(0.0, float(raw_h)) if raw_h is not None else 0.0

        boxes.append(
            _make_box(
                box_id=elem_id,
                kind="bfc_block" if is_bfc else "block",
                bfc_id=bfc_id,
                x=offset_x + margins.left,
                y=offset_y + border_top,
                width=w,
                height=h,
                margins=margins,
                clear_mode=clear_mode,
            )
        )
        boxes.extend(child_boxes)
        prev_border_bottom = border_top + h
        pending_margin = margins.bottom
        has_prev_block = True

    normal_flow_height = prev_border_bottom + pending_margin
    return boxes, paragraphs, normal_flow_height, 0.0, stats


def run(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Run CSS block/paragraph/float layout on the given workload payload."""
    container_width = max(0.0, float(payload.get("container_width", 0.0)))
    establish_bfc = bool(payload.get("establish_bfc", True))
    default_line_height = max(0.0, float(payload.get("default_line_height", 20.0)))
    default_ascent = max(0.0, float(payload.get("default_ascent", 16.0)))
    default_char_w = max(0.0, float(payload.get("default_char_width", 10.0)))
    glyph_widths = {str(k): max(0.0, float(v)) for k, v in (payload.get("glyph_widths") or {}).items()}
    collapse_margins = bool(payload.get("collapse_margins", True))
    elements = list(payload.get("elements") or [])

    exp_bf, total_chars_in = _count_expected(elements)
    boxes, paragraphs, normal_flow_h, max_float_b, stats = _layout_naive_bfc(
        elements=elements,
        container_width=container_width,
        bfc_id="root",
        default_line_height=default_line_height,
        default_ascent=default_ascent,
        default_char_w=default_char_w,
        glyph_widths=glyph_widths,
        collapse_margins=collapse_margins,
    )
    container_height = normal_flow_h
    lines = [b for b in boxes if b["kind"] == "line"]
    bf_placed = sum(1 for b in boxes if b["kind"] != "line")
    total_chars_placed = sum(len(ln["text"]) for ln in lines)
    by_id = {b["id"]: b for b in boxes}

    return {
        "status": "ok",
        "container_width": _round4(container_width),
        "container_height": _round4(container_height),
        "normal_flow_height": _round4(normal_flow_h),
        "max_float_bottom": _round4(max_float_b),
        "establish_bfc": establish_bfc,
        "boxes": boxes,
        "lines": lines,
        "by_id": by_id,
        "paragraphs": paragraphs,
        "diagnostics": {
            "placed_count": len(boxes),
            "expected_block_and_float_count": exp_bf,
            "line_count": len(lines),
            "total_chars_input": total_chars_in,
            "total_chars_placed": total_chars_placed,
            "dropped_chars": max(0, total_chars_in - total_chars_placed),
            "dropped_boxes": max(0, exp_bf - bf_placed),
            "release_boundary_steps": stats["release_boundary_steps"],
            "max_steps_per_item": stats["max_steps_per_item"],
            "left_float_count": stats["left_float_count"],
            "right_float_count": stats["right_float_count"],
            "cleared_count": stats["cleared_count"],
            "oversized_count": stats["oversized_count"],
        },
    }


def main(argv: List[str]) -> None:
    if len(argv) < 2:
        print("Usage: python3 engine.py <payload.json>", file=sys.stderr)
        raise SystemExit(2)
    payload = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
    print(json.dumps(run(payload), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv)
