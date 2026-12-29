#!/usr/bin/env python3
"""Reference CSS 2.1 Float Placement, Line-by-Line Text Wrapping, Clear & BFC Engine.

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


@dataclass
class FloatExclusion:
    float_id: str
    side: str
    mx0: float
    my0: float
    mx1: float
    my1: float


@dataclass
class BfcState:
    container_width: float
    bfc_id: str
    default_line_height: float
    default_ascent: float
    default_char_w: float
    glyph_widths: Dict[str, float]
    collapse_margins: bool
    left_floats: List[FloatExclusion]
    right_floats: List[FloatExclusion]
    prev_border_bottom: float = 0.0
    pending_margin: float = 0.0
    has_prev_block: bool = False
    last_float_top: float = 0.0

    @property
    def flow_y(self) -> float:
        return self.prev_border_bottom + self.pending_margin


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


def _translate_boxes(boxes: List[Dict[str, Any]], dx: float, dy: float) -> List[Dict[str, Any]]:
    shifted: List[Dict[str, Any]] = []
    for b in boxes:
        nb = dict(b)
        nb["x"] = _round4(b["x"] + dx)
        nb["y"] = _round4(b["y"] + dy)
        mb = b["margin_box"]
        nb["margin_box"] = [
            _round4(mb[0] + dx),
            _round4(mb[1] + dy),
            _round4(mb[2] + dx),
            _round4(mb[3] + dy),
        ]
        if "baseline" in b:
            nb["baseline"] = _round4(b["baseline"] + dy)
        if "available_interval" in b:
            iv = b["available_interval"]
            nb["available_interval"] = [_round4(iv[0] + dx), _round4(iv[1] + dx)]
        shifted.append(nb)
    return shifted


def _translate_paragraphs(paragraphs: Dict[str, Dict[str, Any]], dy: float) -> Dict[str, Dict[str, Any]]:
    shifted: Dict[str, Dict[str, Any]] = {}
    for pid, info in paragraphs.items():
        ni = dict(info)
        ni["start_y"] = _round4(info["start_y"] + dy)
        ni["end_y"] = _round4(info["end_y"] + dy)
        shifted[pid] = ni
    return shifted


def _float_intersects(flt: FloatExclusion, y: float, height: float) -> bool:
    """Return True if positive-height float exclusion intersects vertical span [y, y + height)."""
    if flt.my1 <= flt.my0 + EPS:
        return False
    if height > EPS:
        return flt.my0 < y + height - EPS and flt.my1 > y + EPS
    return flt.my0 <= y + EPS and flt.my1 > y + EPS


def _query_available_band(
    state: BfcState,
    y: float,
    height: float,
) -> Tuple[float, float, List[FloatExclusion]]:
    """Compute float-free horizontal interval [left_edge, right_edge] across [y, y + height)."""
    active_left = [f for f in state.left_floats if _float_intersects(f, y, height)]
    active_right = [f for f in state.right_floats if _float_intersects(f, y, height)]
    left_edge = max((f.mx1 for f in active_left), default=0.0)
    right_edge = min((f.mx0 for f in active_right), default=state.container_width)
    return left_edge, right_edge, active_left + active_right


def _compute_clear_y(clear_mode: str, state: BfcState) -> float:
    """Compute CSS 2.1 §9.5.2 clearance floor from preceding left/right/both floats."""
    if clear_mode == "left":
        return max((f.my1 for f in state.left_floats), default=0.0)
    if clear_mode == "right":
        return max((f.my1 for f in state.right_floats), default=0.0)
    if clear_mode == "both":
        return max((f.my1 for f in state.left_floats + state.right_floats), default=0.0)
    return 0.0


def _hypothetical_block_top(state: BfcState, margin_top: float) -> float:
    if state.collapse_margins and state.has_prev_block:
        return state.prev_border_bottom + max(state.pending_margin, margin_top)
    return state.flow_y + margin_top


def _record_steps(stats: Dict[str, int], steps: int) -> None:
    stats["release_boundary_steps"] += steps
    if steps > stats["max_steps_per_item"]:
        stats["max_steps_per_item"] = steps


def _find_band_placement(
    state: BfcState,
    start_y: float,
    req_width: float,
    height: float,
    margin_left: float = 0.0,
    margin_right: float = 0.0,
) -> Tuple[float, float, float, int, bool]:
    """Advance y strictly to the nearest release boundary until req_width fits or all floats clear."""
    y = start_y
    steps = 0
    max_steps = len(state.left_floats) + len(state.right_floats) + 2
    while True:
        left_edge, right_edge, active = _query_available_band(state, y, height)
        slot_left = max(left_edge, margin_left)
        slot_right = min(right_edge, state.container_width - margin_right)
        avail_w = slot_right - slot_left

        if req_width <= avail_w + EPS:
            return y, slot_left, slot_right, steps, False

        release_candidates = [f.my1 for f in active if f.my1 > y + EPS]
        if not release_candidates:
            # Oversized fallback: all active floats cleared; place immediately without dropping or looping.
            return y, margin_left, max(margin_left, state.container_width - margin_right), steps, True

        next_y = min(release_candidates)
        if next_y <= y + EPS or steps >= max_steps:
            raise RuntimeError(f"Zero-width layout stall detected at y={y}")
        y = next_y
        steps += 1


def _place_float(
    elem: Dict[str, Any],
    state: BfcState,
    stats: Dict[str, int],
) -> Dict[str, Any]:
    elem_id = str(elem["id"])
    side = str(elem.get("float", "left")).lower().strip()
    if side not in ("left", "right"):
        side = "left"
    clear_mode = str(elem.get("clear", "none")).lower().strip()
    margins = _parse_margins(elem)
    width = max(0.0, float(elem.get("width", 0.0)))
    height = max(0.0, float(elem.get("height", 0.0)))
    outer_w = margins.left + width + margins.right
    outer_h = margins.top + height + margins.bottom

    hyp_y = max(state.flow_y, state.last_float_top)
    clear_y = _compute_clear_y(clear_mode, state)
    if clear_y > hyp_y + EPS:
        stats["cleared_count"] += 1
    start_y = max(hyp_y, clear_y)

    my0, slot_left, slot_right, steps, oversized = _find_band_placement(
        state=state,
        start_y=start_y,
        req_width=outer_w,
        height=outer_h,
    )
    _record_steps(stats, steps)
    if oversized:
        stats["oversized_count"] += 1
        mx0 = 0.0
    elif side == "right":
        mx0 = slot_right - outer_w
    else:
        mx0 = slot_left

    border_x = mx0 + margins.left
    border_y = my0 + margins.top
    excl = FloatExclusion(
        float_id=elem_id,
        side=side,
        mx0=mx0,
        my0=my0,
        mx1=mx0 + outer_w,
        my1=my0 + outer_h,
    )
    if side == "right":
        state.right_floats.append(excl)
        stats["right_float_count"] += 1
    else:
        state.left_floats.append(excl)
        stats["left_float_count"] += 1

    state.last_float_top = max(state.last_float_top, my0)
    return _make_box(
        box_id=elem_id,
        kind="float",
        bfc_id=state.bfc_id,
        x=border_x,
        y=border_y,
        width=width,
        height=height,
        margins=margins,
        clear_mode=clear_mode,
        float_side=side,
    )


def _place_paragraph(
    elem: Dict[str, Any],
    state: BfcState,
    stats: Dict[str, int],
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    elem_id = str(elem["id"])
    text = str(elem.get("text", ""))
    break_mode = str(elem.get("break_mode", "char")).lower().strip()
    clear_mode = str(elem.get("clear", "none")).lower().strip()
    margins = _parse_margins(elem)
    line_h = max(0.0, float(elem.get("line_height", state.default_line_height)))
    ascent = max(0.0, float(elem.get("ascent", state.default_ascent)))
    line_gap = max(0.0, float(elem.get("line_gap", 0.0)))

    hyp_y = _hypothetical_block_top(state, margins.top)
    clear_y = _compute_clear_y(clear_mode, state)
    if clear_y > hyp_y + EPS:
        stats["cleared_count"] += 1
    start_y = max(hyp_y, clear_y)

    tokens = _tokenize_paragraph(text, break_mode)
    placed: List[Dict[str, Any]] = []
    placed_parts: List[str] = []
    line_y = start_y
    line_index = 0
    t_idx = 0
    last_line_bottom = start_y
    zero_m = BoxMargins()

    while t_idx < len(tokens):
        s0, e0 = tokens[t_idx]
        w0 = _span_width(text, s0, e0, state.glyph_widths, state.default_char_w)

        y, slot_left, slot_right, steps, oversized = _find_band_placement(
            state=state,
            start_y=line_y,
            req_width=w0,
            height=line_h,
            margin_left=margins.left,
            margin_right=margins.right,
        )
        _record_steps(stats, steps)
        if oversized:
            stats["oversized_count"] += 1

        avail_w = max(0.0, slot_right - slot_left)
        cur_w = w0
        cur_end = e0
        t_idx += 1

        if not oversized:
            while t_idx < len(tokens):
                ns, ne = tokens[t_idx]
                nw = _span_width(text, ns, ne, state.glyph_widths, state.default_char_w)
                if cur_w + nw <= avail_w + EPS:
                    cur_w += nw
                    cur_end = ne
                    t_idx += 1
                else:
                    break

        piece = text[s0:cur_end]
        placed_parts.append(piece)
        placed.append(
            _make_box(
                box_id=f"{elem_id}#L{line_index}",
                kind="line",
                bfc_id=state.bfc_id,
                x=slot_left,
                y=y,
                width=cur_w,
                height=line_h,
                margins=zero_m,
                clear_mode=clear_mode if line_index == 0 else "none",
                paragraph_id=elem_id,
                line_index=line_index,
                span=(s0, cur_end),
                text=piece,
                baseline=y + ascent,
                available_interval=(slot_left, max(slot_left, slot_right)),
            )
        )
        last_line_bottom = y + line_h
        line_y = last_line_bottom + line_gap
        line_index += 1

    para_summary = {
        "id": elem_id,
        "bfc_id": state.bfc_id,
        "text": text,
        "line_count": line_index,
        "start_y": _round4(start_y),
        "end_y": _round4(last_line_bottom),
        "conserved": "".join(placed_parts) == text,
    }
    state.prev_border_bottom = last_line_bottom
    state.pending_margin = margins.bottom
    state.has_prev_block = True
    return placed, para_summary


def _empty_stats() -> Dict[str, int]:
    return {
        "release_boundary_steps": 0,
        "max_steps_per_item": 0,
        "left_float_count": 0,
        "right_float_count": 0,
        "cleared_count": 0,
        "oversized_count": 0,
    }


def _merge_child_stats(parent: Dict[str, int], child: Dict[str, int]) -> None:
    parent["release_boundary_steps"] += child["release_boundary_steps"]
    parent["max_steps_per_item"] = max(parent["max_steps_per_item"], child["max_steps_per_item"])
    parent["left_float_count"] += child["left_float_count"]
    parent["right_float_count"] += child["right_float_count"]
    parent["cleared_count"] += child["cleared_count"]
    parent["oversized_count"] += child["oversized_count"]


def _place_auto_width_bfc_block(
    elem_id: str,
    state: BfcState,
    start_y: float,
    explicit_h: Optional[float],
    min_w: float,
    margins: BoxMargins,
    children: List[Dict[str, Any]],
) -> Tuple[float, float, float, float, List[Dict[str, Any]], Dict[str, Dict[str, Any]], Dict[str, int], int, bool]:
    """Place an auto-width BFC block without overlapping outer floats, enclosing inner floats."""
    y = start_y
    steps = 0
    full_avail = max(0.0, state.container_width - margins.left - margins.right)
    max_steps = len(state.left_floats) + len(state.right_floats) + 2

    while True:
        probe_h = explicit_h if explicit_h is not None else 0.0
        left_e, right_e, active = _query_available_band(state, y, probe_h)
        eff_left = max(left_e, margins.left)
        eff_right = min(right_e, state.container_width - margins.right)
        eff_avail = eff_right - eff_left

        too_narrow = eff_avail < min_w - EPS or (
            eff_avail <= EPS and bool(active) and full_avail > EPS
        )
        if too_narrow:
            cands = [f.my1 for f in active if f.my1 > y + EPS]
            if cands:
                next_y = min(cands)
                if next_y <= y + EPS or steps >= max_steps:
                    raise RuntimeError(f"Zero-width BFC stall at y={y}")
                y = next_y
                steps += 1
                continue
            placed_w = max(min_w, full_avail)
            oversized = min_w > full_avail + EPS
            if children:
                c_boxes, c_paras, c_flow, c_flt, c_stats = _layout_bfc(
                    elements=children,
                    container_width=placed_w,
                    bfc_id=elem_id,
                    default_line_height=state.default_line_height,
                    default_ascent=state.default_ascent,
                    default_char_w=state.default_char_w,
                    glyph_widths=state.glyph_widths,
                    collapse_margins=state.collapse_margins,
                )
                h = explicit_h if explicit_h is not None else max(c_flow, c_flt)
                return y, margins.left, placed_w, h, c_boxes, c_paras, c_stats, steps, oversized
            return y, margins.left, placed_w, (explicit_h or 0.0), [], {}, _empty_stats(), steps, oversized

        if not children or explicit_h is not None:
            placed_w = max(min_w, max(0.0, eff_avail))
            if children:
                c_boxes, c_paras, _, _, c_stats = _layout_bfc(
                    elements=children,
                    container_width=placed_w,
                    bfc_id=elem_id,
                    default_line_height=state.default_line_height,
                    default_ascent=state.default_ascent,
                    default_char_w=state.default_char_w,
                    glyph_widths=state.glyph_widths,
                    collapse_margins=state.collapse_margins,
                )
                return y, eff_left, placed_w, float(explicit_h), c_boxes, c_paras, c_stats, steps, False
            return y, eff_left, placed_w, (explicit_h or 0.0), [], {}, _empty_stats(), steps, False

        # Auto-width + auto-height BFC block with children: converge width against intruding floats.
        while True:
            cand_w = max(min_w, max(0.0, eff_right - eff_left))
            c_boxes, c_paras, c_flow, c_flt, c_stats = _layout_bfc(
                elements=children,
                container_width=cand_w,
                bfc_id=elem_id,
                default_line_height=state.default_line_height,
                default_ascent=state.default_ascent,
                default_char_w=state.default_char_w,
                glyph_widths=state.glyph_widths,
                collapse_margins=state.collapse_margins,
            )
            inner_h = max(c_flow, c_flt)
            b_left, b_right, b_active = _query_available_band(state, y, inner_h)
            new_left = max(eff_left, b_left, margins.left)
            new_right = min(eff_right, b_right, state.container_width - margins.right)
            if new_left <= eff_left + EPS and new_right >= eff_right - EPS:
                return y, eff_left, cand_w, inner_h, c_boxes, c_paras, c_stats, steps, False

            new_avail = new_right - new_left
            if new_avail >= min_w - EPS and (new_avail > EPS or full_avail <= EPS):
                eff_left, eff_right = new_left, new_right
                continue

            cands = [f.my1 for f in b_active if f.my1 > y + EPS]
            if not cands:
                return y, margins.left, max(min_w, full_avail), inner_h, c_boxes, c_paras, c_stats, steps, False
            y = min(cands)
            steps += 1
            break


def _place_block(
    elem: Dict[str, Any],
    state: BfcState,
    stats: Dict[str, int],
) -> Tuple[List[Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    elem_id = str(elem["id"])
    clear_mode = str(elem.get("clear", "none")).lower().strip()
    margins = _parse_margins(elem)
    is_bfc = bool(elem.get("establish_bfc", False))
    raw_w = elem.get("width")
    raw_h = elem.get("height")
    min_w = max(0.0, float(elem.get("min_width", 0.0)))
    children = elem.get("children") or []

    hyp_y = _hypothetical_block_top(state, margins.top)
    clear_y = _compute_clear_y(clear_mode, state)
    if clear_y > hyp_y + EPS:
        stats["cleared_count"] += 1
    start_y = max(hyp_y, clear_y)
    explicit_h: Optional[float] = None if raw_h is None else max(0.0, float(raw_h))

    if not is_bfc:
        w = (
            max(0.0, float(raw_w))
            if raw_w is not None
            else max(min_w, max(0.0, state.container_width - margins.left - margins.right))
        )
        h = explicit_h if explicit_h is not None else 0.0
        box = _make_box(
            box_id=elem_id,
            kind="block",
            bfc_id=state.bfc_id,
            x=margins.left,
            y=start_y,
            width=w,
            height=h,
            margins=margins,
            clear_mode=clear_mode,
        )
        state.prev_border_bottom = start_y + h
        state.pending_margin = margins.bottom
        state.has_prev_block = True
        return [box], {}

    child_boxes: List[Dict[str, Any]] = []
    child_paras: Dict[str, Dict[str, Any]] = {}
    if raw_w is not None:
        w = max(0.0, float(raw_w))
        child_stats: Optional[Dict[str, int]] = None
        if children:
            child_boxes, child_paras, c_flow, c_flt, child_stats = _layout_bfc(
                elements=children,
                container_width=w,
                bfc_id=elem_id,
                default_line_height=state.default_line_height,
                default_ascent=state.default_ascent,
                default_char_w=state.default_char_w,
                glyph_widths=state.glyph_widths,
                collapse_margins=state.collapse_margins,
            )
            h = explicit_h if explicit_h is not None else max(c_flow, c_flt)
        else:
            h = explicit_h if explicit_h is not None else 0.0

        y, slot_left, _, steps, oversized = _find_band_placement(
            state=state,
            start_y=start_y,
            req_width=w,
            height=h,
            margin_left=margins.left,
            margin_right=margins.right,
        )
        _record_steps(stats, steps)
        if oversized:
            stats["oversized_count"] += 1
        if child_stats is not None:
            _merge_child_stats(stats, child_stats)
        x = slot_left
    else:
        y, x, w, h, child_boxes, child_paras, c_stats_auto, steps, oversized = _place_auto_width_bfc_block(
            elem_id=elem_id,
            state=state,
            start_y=start_y,
            explicit_h=explicit_h,
            min_w=min_w,
            margins=margins,
            children=children,
        )
        _record_steps(stats, steps)
        if oversized:
            stats["oversized_count"] += 1
        _merge_child_stats(stats, c_stats_auto)

    box = _make_box(
        box_id=elem_id,
        kind="bfc_block",
        bfc_id=state.bfc_id,
        x=x,
        y=y,
        width=w,
        height=h,
        margins=margins,
        clear_mode=clear_mode,
    )
    shifted_children = _translate_boxes(child_boxes, x, y) if child_boxes else []
    shifted_paras = _translate_paragraphs(child_paras, y) if child_paras else {}
    state.prev_border_bottom = y + h
    state.pending_margin = margins.bottom
    state.has_prev_block = True
    return [box] + shifted_children, shifted_paras


def _layout_bfc(
    elements: List[Dict[str, Any]],
    container_width: float,
    bfc_id: str,
    default_line_height: float,
    default_ascent: float,
    default_char_w: float,
    glyph_widths: Dict[str, float],
    collapse_margins: bool,
) -> Tuple[List[Dict[str, Any]], Dict[str, Dict[str, Any]], float, float, Dict[str, int]]:
    state = BfcState(
        container_width=container_width,
        bfc_id=bfc_id,
        default_line_height=default_line_height,
        default_ascent=default_ascent,
        default_char_w=default_char_w,
        glyph_widths=glyph_widths,
        collapse_margins=collapse_margins,
        left_floats=[],
        right_floats=[],
    )
    stats = _empty_stats()
    boxes: List[Dict[str, Any]] = []
    paragraphs: Dict[str, Dict[str, Any]] = {}

    for elem in elements:
        kind = str(elem.get("kind", "block")).lower().strip()
        if kind == "float":
            boxes.append(_place_float(elem, state, stats))
        elif kind == "paragraph":
            p_boxes, p_summary = _place_paragraph(elem, state, stats)
            boxes.extend(p_boxes)
            paragraphs[p_summary["id"]] = p_summary
        else:
            b_boxes, b_paras = _place_block(elem, state, stats)
            boxes.extend(b_boxes)
            paragraphs.update(b_paras)

    normal_flow_height = state.flow_y
    max_float_bottom = max((f.my1 for f in state.left_floats + state.right_floats), default=0.0)
    return boxes, paragraphs, normal_flow_height, max_float_bottom, stats


def run(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Run exact CSS 2.1 float/clear/wrapping/BFC layout on the given payload."""
    container_width = max(0.0, float(payload.get("container_width", 0.0)))
    establish_bfc = bool(payload.get("establish_bfc", True))
    default_line_height = max(0.0, float(payload.get("default_line_height", 20.0)))
    default_ascent = max(0.0, float(payload.get("default_ascent", 16.0)))
    default_char_w = max(0.0, float(payload.get("default_char_width", 10.0)))
    glyph_widths = {str(k): max(0.0, float(v)) for k, v in (payload.get("glyph_widths") or {}).items()}
    collapse_margins = bool(payload.get("collapse_margins", True))
    elements = list(payload.get("elements") or [])

    exp_bf, total_chars_in = _count_expected(elements)
    boxes, paragraphs, normal_flow_h, max_float_b, stats = _layout_bfc(
        elements=elements,
        container_width=container_width,
        bfc_id="root",
        default_line_height=default_line_height,
        default_ascent=default_ascent,
        default_char_w=default_char_w,
        glyph_widths=glyph_widths,
        collapse_margins=collapse_margins,
    )
    container_height = max(normal_flow_h, max_float_b) if establish_bfc else normal_flow_h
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
