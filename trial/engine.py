#!/usr/bin/env python3
"""CSS 2.1 Float Exclusion, Line-by-Line Paragraph Wrapping, Clear & BFC Layout Engine.

ClawHunt Order #22793 (Bid #93482 · B6 Feature Implementation · Browser Engine · Expert · #13780).
Pure Python 3.12 standard library only.
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

EPS = 1e-9


@dataclass
class BoxMargins:
    top: float = 0.0
    right: float = 0.0
    bottom: float = 0.0
    left: float = 0.0


@dataclass(frozen=True, slots=True)
class FloatRect:
    box_id: str
    side: str  # "left" or "right"
    mx0: float
    my0: float
    mx1: float
    my1: float


@dataclass
class BFCState:
    bfc_id: str
    container_width: float
    left_floats: List[FloatRect] = field(default_factory=list)
    right_floats: List[FloatRect] = field(default_factory=list)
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
    def _m(key: str) -> float:
        val = raw.get(key)
        return 0.0 if val is None else max(0.0, float(val))

    return BoxMargins(
        top=_m("margin_top"),
        right=_m("margin_right"),
        bottom=_m("margin_bottom"),
        left=_m("margin_left"),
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
    if end - start == 1:
        return float(glyph_widths.get(text[start], default_char_w))
    if not glyph_widths:
        return float(default_char_w) * (end - start)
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
    round_values: bool = True,
) -> Dict[str, Any]:
    fmt = _round4 if round_values else float
    box: Dict[str, Any] = {
        "id": box_id,
        "kind": kind,
        "bfc_id": bfc_id,
        "clear": clear_mode,
        "x": fmt(x),
        "y": fmt(y),
        "width": fmt(width),
        "height": fmt(height),
        "margin_box": [
            fmt(x - margins.left),
            fmt(y - margins.top),
            fmt(x + width + margins.right),
            fmt(y + height + margins.bottom),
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
        box["baseline"] = fmt(baseline)
    if available_interval is not None:
        box["available_interval"] = [fmt(available_interval[0]), fmt(available_interval[1])]
    return box


def _float_intersects(f: FloatRect, y: float, height: float) -> bool:
    """Strict half-open vertical overlap of float margin box against [y, y + height)."""
    if f.my1 <= f.my0 + EPS:
        return False
    if height > EPS:
        return f.my0 < y + height - EPS and f.my1 > y + EPS
    return f.my0 <= y + EPS and f.my1 > y + EPS


def _band_query(state: BFCState, y: float, height: float) -> Tuple[float, float, List[FloatRect]]:
    """Return (left_edge, right_edge, active_floats) across vertical span [y, y + height)."""
    left_edge = 0.0
    right_edge = state.container_width
    active: List[FloatRect] = []
    for f in state.left_floats:
        if f.mx1 > -EPS and _float_intersects(f, y, height):
            active.append(f)
            if f.mx1 > left_edge:
                left_edge = f.mx1
    for f in state.right_floats:
        if f.mx0 < state.container_width + EPS and _float_intersects(f, y, height):
            active.append(f)
            if f.mx0 < right_edge:
                right_edge = f.mx0
    return left_edge, right_edge, active


def _find_band_placement(
    state: BFCState,
    start_y: float,
    req_width: float,
    height: float,
    ml: float = 0.0,
    mr: float = 0.0,
) -> Tuple[float, float, float, int, bool]:
    """Find earliest y >= start_y fitting req_width across [y, y + height) via nearest release boundaries.

    Returns (y, slot_left, slot_right, steps, oversized).
    """
    y = start_y
    steps = 0
    while True:
        left_edge, right_edge, active = _band_query(state, y, height)
        slot_left = max(left_edge, ml)
        slot_right = min(right_edge, state.container_width - mr)
        avail_w = slot_right - slot_left
        if req_width <= avail_w + EPS:
            return y, slot_left, slot_right, steps, False
        cands = [f.my1 for f in active if f.my1 > y + EPS]
        if not cands:
            return y, ml, max(ml, state.container_width - mr), steps, True
        y = min(cands)
        steps += 1


def _compute_clear_y(state: BFCState, clear_mode: str) -> float:
    """Compute clearance y-coordinate for clear: left | right | both | none."""
    if clear_mode == "left":
        return max(0.0, max((f.my1 for f in state.left_floats), default=0.0))
    if clear_mode == "right":
        return max(0.0, max((f.my1 for f in state.right_floats), default=0.0))
    if clear_mode == "both":
        left_max = max((f.my1 for f in state.left_floats), default=0.0)
        right_max = max((f.my1 for f in state.right_floats), default=0.0)
        return max(0.0, left_max, right_max)
    return 0.0


def _hypothetical_block_top(state: BFCState, margin_top: float, collapse_margins: bool) -> float:
    """Compute in-flow border-box top edge before clearance, preserving margin collapsing across floats."""
    if collapse_margins and state.has_prev_block:
        return state.prev_border_bottom + max(state.pending_margin, margin_top)
    return state.flow_y + margin_top


def _auto_bfc_fits(avail_w: float, min_w: float, max_auto_w: float) -> bool:
    """Check whether an auto-width BFC block can fit in avail_w without squashing illegally."""
    if min_w > EPS:
        return avail_w >= min_w - EPS
    if max_auto_w > EPS:
        return avail_w > EPS
    return avail_w >= -EPS


def _new_stats() -> Dict[str, int]:
    return {
        "release_boundary_steps": 0,
        "max_steps_per_item": 0,
        "left_float_count": 0,
        "right_float_count": 0,
        "cleared_count": 0,
        "oversized_count": 0,
    }


def _record_steps(stats: Dict[str, int], steps: int) -> None:
    if steps > 0:
        stats["release_boundary_steps"] += steps
        if steps > stats["max_steps_per_item"]:
            stats["max_steps_per_item"] = steps


def _merge_stats(dst: Dict[str, int], src: Dict[str, int]) -> None:
    for key in (
        "release_boundary_steps",
        "left_float_count",
        "right_float_count",
        "cleared_count",
        "oversized_count",
    ):
        dst[key] += src[key]
    if src["max_steps_per_item"] > dst["max_steps_per_item"]:
        dst["max_steps_per_item"] = src["max_steps_per_item"]


def _translate_subtree(
    child_boxes: List[Dict[str, Any]],
    child_paras: Dict[str, Dict[str, Any]],
    dx: float,
    dy: float,
) -> None:
    """Translate all unrounded child boxes and child paragraph y-bounds by (dx, dy)."""
    if abs(dx) <= EPS and abs(dy) <= EPS:
        return
    for box in child_boxes:
        box["x"] += dx
        box["y"] += dy
        mb = box["margin_box"]
        box["margin_box"] = [mb[0] + dx, mb[1] + dy, mb[2] + dx, mb[3] + dy]
        if "baseline" in box:
            box["baseline"] += dy
        if "available_interval" in box:
            ai = box["available_interval"]
            box["available_interval"] = [ai[0] + dx, ai[1] + dx]
    for para in child_paras.values():
        para["start_y"] += dy
        para["end_y"] += dy


def _finalize_rounding(boxes: List[Dict[str, Any]], paragraphs: Dict[str, Dict[str, Any]]) -> None:
    """Round all numeric output fields once to 4 decimal places (normalizing -0.0 to 0.0)."""
    for box in boxes:
        box["x"] = _round4(box["x"])
        box["y"] = _round4(box["y"])
        box["width"] = _round4(box["width"])
        box["height"] = _round4(box["height"])
        box["margin_box"] = [_round4(v) for v in box["margin_box"]]
        if "baseline" in box:
            box["baseline"] = _round4(box["baseline"])
        if "available_interval" in box:
            box["available_interval"] = [_round4(v) for v in box["available_interval"]]
    for para in paragraphs.values():
        para["start_y"] = _round4(para["start_y"])
        para["end_y"] = _round4(para["end_y"])


def _layout_bfc(
    elements: List[Dict[str, Any]],
    container_width: float,
    bfc_id: str,
    default_line_height: float,
    default_ascent: float,
    default_char_w: float,
    glyph_widths: Dict[str, float],
    collapse_margins: bool,
    initial_left_floats: Optional[List[FloatRect]] = None,
    initial_right_floats: Optional[List[FloatRect]] = None,
    initial_last_float_top: float = 0.0,
) -> Tuple[
    List[Dict[str, Any]],
    Dict[str, Dict[str, Any]],
    float,
    float,
    Dict[str, int],
    BFCState,
]:
    """Lay out elements inside a BFC (or shared-BFC child container) in local coordinates."""
    state = BFCState(
        bfc_id=bfc_id,
        container_width=container_width,
        left_floats=list(initial_left_floats) if initial_left_floats else [],
        right_floats=list(initial_right_floats) if initial_right_floats else [],
        last_float_top=initial_last_float_top,
    )
    boxes: List[Dict[str, Any]] = []
    paragraphs: Dict[str, Dict[str, Any]] = {}
    stats = _new_stats()
    zero_m = BoxMargins()

    for elem in elements:
        kind = str(elem.get("kind", "block")).lower().strip()
        elem_id = str(elem["id"])
        margins = _parse_margins(elem)
        clear_mode = str(elem.get("clear", "none")).lower().strip()

        if kind == "float":
            raw_side = str(elem.get("float", "left")).lower().strip()
            side = "right" if raw_side == "right" else "left"
            raw_w = elem.get("width")
            raw_h = elem.get("height")
            w = 0.0 if raw_w is None else max(0.0, float(raw_w))
            h = 0.0 if raw_h is None else max(0.0, float(raw_h))
            outer_w = margins.left + w + margins.right
            outer_h = margins.top + h + margins.bottom

            hyp_y = max(state.flow_y, state.last_float_top)
            clear_y = _compute_clear_y(state, clear_mode)
            if clear_y > hyp_y + EPS:
                stats["cleared_count"] += 1
            start_y = max(hyp_y, clear_y)

            my0, slot_left, slot_right, steps, oversized = _find_band_placement(
                state=state,
                start_y=start_y,
                req_width=outer_w,
                height=outer_h,
                ml=0.0,
                mr=0.0,
            )
            _record_steps(stats, steps)
            if oversized:
                stats["oversized_count"] += 1
                mx0 = 0.0
            elif side == "left":
                mx0 = slot_left
            else:
                mx0 = slot_right - outer_w

            rect = FloatRect(
                box_id=elem_id,
                side=side,
                mx0=mx0,
                my0=my0,
                mx1=mx0 + outer_w,
                my1=my0 + outer_h,
            )
            if side == "right":
                state.right_floats.append(rect)
                stats["right_float_count"] += 1
            else:
                state.left_floats.append(rect)
                stats["left_float_count"] += 1
            if my0 > state.last_float_top:
                state.last_float_top = my0

            boxes.append(
                _make_box(
                    box_id=elem_id,
                    kind="float",
                    bfc_id=bfc_id,
                    x=mx0 + margins.left,
                    y=my0 + margins.top,
                    width=w,
                    height=h,
                    margins=margins,
                    clear_mode=clear_mode,
                    float_side=side,
                    round_values=False,
                )
            )
            continue

        if kind == "paragraph":
            text = str(elem.get("text", ""))
            break_mode = str(elem.get("break_mode", "char")).lower().strip()
            raw_lh = elem.get("line_height")
            raw_asc = elem.get("ascent")
            raw_gap = elem.get("line_gap")
            line_h = default_line_height if raw_lh is None else max(0.0, float(raw_lh))
            ascent = default_ascent if raw_asc is None else max(0.0, float(raw_asc))
            line_gap = 0.0 if raw_gap is None else max(0.0, float(raw_gap))

            hyp_y = _hypothetical_block_top(state, margins.top, collapse_margins)
            clear_y = _compute_clear_y(state, clear_mode)
            if clear_y > hyp_y + EPS:
                stats["cleared_count"] += 1
            start_y = max(hyp_y, clear_y)

            tokens = _tokenize_paragraph(text, break_mode)
            if not tokens:
                paragraphs[elem_id] = {
                    "id": elem_id,
                    "bfc_id": bfc_id,
                    "text": text,
                    "line_count": 0,
                    "start_y": float(start_y),
                    "end_y": float(start_y),
                    "conserved": True,
                }
                state.prev_border_bottom = start_y
                state.pending_margin = margins.bottom
                state.has_prev_block = True
                continue

            line_y = start_y
            line_index = 0
            t_idx = 0
            first_line_y: Optional[float] = None
            last_line_bottom = start_y
            placed_text_parts: List[str] = []

            while t_idx < len(tokens):
                s0, e0 = tokens[t_idx]
                w0 = _span_width(text, s0, e0, glyph_widths, default_char_w)

                y, slot_left, slot_right, steps, oversized = _find_band_placement(
                    state=state,
                    start_y=line_y,
                    req_width=w0,
                    height=line_h,
                    ml=margins.left,
                    mr=margins.right,
                )
                _record_steps(stats, steps)
                if oversized:
                    stats["oversized_count"] += 1

                avail_w = slot_right - slot_left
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
                if first_line_y is None:
                    first_line_y = y

                boxes.append(
                    _make_box(
                        box_id=f"{elem_id}#L{line_index}",
                        kind="line",
                        bfc_id=bfc_id,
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
                        round_values=False,
                    )
                )
                last_line_bottom = y + line_h
                line_y = last_line_bottom + line_gap
                line_index += 1

            paragraphs[elem_id] = {
                "id": elem_id,
                "bfc_id": bfc_id,
                "text": text,
                "line_count": line_index,
                "start_y": float(first_line_y if first_line_y is not None else start_y),
                "end_y": float(last_line_bottom),
                "conserved": "".join(placed_text_parts) == text,
            }
            state.prev_border_bottom = last_line_bottom
            state.pending_margin = margins.bottom
            state.has_prev_block = True
            continue

        # Block or BFC block
        is_bfc = bool(elem.get("establish_bfc", False))
        raw_w = elem.get("width")
        raw_h = elem.get("height")
        raw_min_w = elem.get("min_width")
        min_w = 0.0 if raw_min_w is None else max(0.0, float(raw_min_w))
        children = elem.get("children") or []

        hyp_y = _hypothetical_block_top(state, margins.top, collapse_margins)
        clear_y = _compute_clear_y(state, clear_mode)
        if clear_y > hyp_y + EPS:
            stats["cleared_count"] += 1
        start_y = max(hyp_y, clear_y)

        if not is_bfc:
            # Normal block: does not shift horizontally around floats (CSS 2.1 §9.5)
            bx = margins.left
            by = start_y
            if raw_w is None:
                w = max(min_w, max(0.0, container_width - margins.left - margins.right))
            else:
                w = max(0.0, float(raw_w))

            child_boxes: List[Dict[str, Any]] = []
            if children:
                # Non-BFC block shares enclosing BFC float context
                n_left0 = len(state.left_floats)
                n_right0 = len(state.right_floats)
                shifted_left = [
                    FloatRect(f.box_id, f.side, f.mx0 - bx, f.my0 - by, f.mx1 - bx, f.my1 - by)
                    for f in state.left_floats
                ]
                shifted_right = [
                    FloatRect(f.box_id, f.side, f.mx0 - bx, f.my0 - by, f.mx1 - bx, f.my1 - by)
                    for f in state.right_floats
                ]
                init_lft = max(0.0, state.last_float_top - by) if (n_left0 or n_right0) else 0.0
                child_boxes, child_paras, inner_flow_h, _, child_stats, inner_state = _layout_bfc(
                    elements=children,
                    container_width=w,
                    bfc_id=bfc_id,
                    default_line_height=default_line_height,
                    default_ascent=default_ascent,
                    default_char_w=default_char_w,
                    glyph_widths=glyph_widths,
                    collapse_margins=collapse_margins,
                    initial_left_floats=shifted_left,
                    initial_right_floats=shifted_right,
                    initial_last_float_top=init_lft,
                )
                _translate_subtree(child_boxes, child_paras, bx, by)
                paragraphs.update(child_paras)
                _merge_stats(stats, child_stats)

                # Propagate newly placed child floats back into enclosing BFC
                new_left = inner_state.left_floats[n_left0:]
                new_right = inner_state.right_floats[n_right0:]
                for nf in new_left:
                    state.left_floats.append(
                        FloatRect(nf.box_id, nf.side, nf.mx0 + bx, nf.my0 + by, nf.mx1 + bx, nf.my1 + by)
                    )
                for nf in new_right:
                    state.right_floats.append(
                        FloatRect(nf.box_id, nf.side, nf.mx0 + bx, nf.my0 + by, nf.mx1 + bx, nf.my1 + by)
                    )
                if new_left or new_right:
                    new_top = by + inner_state.last_float_top
                    if new_top > state.last_float_top:
                        state.last_float_top = new_top

                h = max(0.0, float(raw_h)) if raw_h is not None else inner_flow_h
            else:
                h = max(0.0, float(raw_h)) if raw_h is not None else 0.0

            boxes.append(
                _make_box(
                    box_id=elem_id,
                    kind="block",
                    bfc_id=bfc_id,
                    x=bx,
                    y=by,
                    width=w,
                    height=h,
                    margins=margins,
                    clear_mode=clear_mode,
                    round_values=False,
                )
            )
            boxes.extend(child_boxes)
            state.prev_border_bottom = by + h
            state.pending_margin = margins.bottom
            state.has_prev_block = True
            continue

        # BFC block (establish_bfc: true): avoids outer floats & encloses its own inner floats
        raw_unfloated_w = container_width - margins.left - margins.right
        max_auto_w = max(0.0, raw_unfloated_w)
        intrinsically_oversized = raw_w is None and not _auto_bfc_fits(raw_unfloated_w, min_w, max_auto_w)

        child_boxes = []
        child_paras: Dict[str, Dict[str, Any]] = {}
        child_stats: Optional[Dict[str, int]] = None

        if raw_w is not None or intrinsically_oversized:
            w = max(0.0, float(raw_w)) if raw_w is not None else max(min_w, max_auto_w)
            if children:
                child_boxes, child_paras, inner_flow_h, inner_max_fb, child_stats, _ = _layout_bfc(
                    elements=children,
                    container_width=w,
                    bfc_id=elem_id,
                    default_line_height=default_line_height,
                    default_ascent=default_ascent,
                    default_char_w=default_char_w,
                    glyph_widths=glyph_widths,
                    collapse_margins=collapse_margins,
                )
                h = max(0.0, float(raw_h)) if raw_h is not None else max(inner_flow_h, inner_max_fb)
            else:
                h = max(0.0, float(raw_h)) if raw_h is not None else 0.0

            bfc_y, slot_left, _, steps, oversized = _find_band_placement(
                state=state,
                start_y=start_y,
                req_width=w,
                height=h,
                ml=margins.left,
                mr=margins.right,
            )
            bfc_x = slot_left
            _record_steps(stats, steps)
            if oversized:
                stats["oversized_count"] += 1
        elif raw_h is not None or not children:
            # Auto width, known height
            h = max(0.0, float(raw_h)) if raw_h is not None else 0.0
            y = start_y
            steps = 0
            oversized = False
            while True:
                left_edge, right_edge, active = _band_query(state, y, h)
                slot_left = max(left_edge, margins.left)
                slot_right = min(right_edge, container_width - margins.right)
                avail_w = slot_right - slot_left
                if _auto_bfc_fits(avail_w, min_w, max_auto_w):
                    bfc_y = y
                    bfc_x = slot_left
                    w = max(min_w, max(0.0, avail_w))
                    break
                cands = [f.my1 for f in active if f.my1 > y + EPS]
                if not cands:
                    bfc_y = y
                    bfc_x = margins.left
                    w = max(min_w, max_auto_w)
                    oversized = True
                    break
                y = min(cands)
                steps += 1

            _record_steps(stats, steps)
            if oversized:
                stats["oversized_count"] += 1
            if children:
                child_boxes, child_paras, _, _, child_stats, _ = _layout_bfc(
                    elements=children,
                    container_width=w,
                    bfc_id=elem_id,
                    default_line_height=default_line_height,
                    default_ascent=default_ascent,
                    default_char_w=default_char_w,
                    glyph_widths=glyph_widths,
                    collapse_margins=collapse_margins,
                )
        else:
            # Auto width AND auto height with children: monotonic narrowing / stepping convergence
            y = start_y
            steps = 0
            oversized = False
            while True:
                left_edge, right_edge, active = _band_query(state, y, 0.0)
                eff_left = max(left_edge, margins.left)
                eff_right = min(right_edge, container_width - margins.right)
                if not _auto_bfc_fits(eff_right - eff_left, min_w, max_auto_w):
                    cands = [f.my1 for f in active if f.my1 > y + EPS]
                    if not cands:
                        w = max(min_w, max_auto_w)
                        child_boxes, child_paras, inner_flow_h, inner_max_fb, child_stats, _ = _layout_bfc(
                            elements=children,
                            container_width=w,
                            bfc_id=elem_id,
                            default_line_height=default_line_height,
                            default_ascent=default_ascent,
                            default_char_w=default_char_w,
                            glyph_widths=glyph_widths,
                            collapse_margins=collapse_margins,
                        )
                        h = max(inner_flow_h, inner_max_fb)
                        bfc_y = y
                        bfc_x = margins.left
                        oversized = True
                        break
                    y = min(cands)
                    steps += 1
                    continue

                stepped = False
                while True:
                    cand_w = max(min_w, max(0.0, eff_right - eff_left))
                    c_boxes, c_paras, inner_flow_h, inner_max_fb, c_stats, _ = _layout_bfc(
                        elements=children,
                        container_width=cand_w,
                        bfc_id=elem_id,
                        default_line_height=default_line_height,
                        default_ascent=default_ascent,
                        default_char_w=default_char_w,
                        glyph_widths=glyph_widths,
                        collapse_margins=collapse_margins,
                    )
                    cand_h = max(inner_flow_h, inner_max_fb)
                    b_left, b_right, b_active = _band_query(state, y, cand_h)
                    slot_left = max(b_left, margins.left)
                    slot_right = min(b_right, container_width - margins.right)
                    new_left = max(eff_left, slot_left)
                    new_right = min(eff_right, slot_right)

                    if new_left <= eff_left + EPS and new_right >= eff_right - EPS:
                        bfc_y = y
                        bfc_x = eff_left
                        w = cand_w
                        h = cand_h
                        child_boxes = c_boxes
                        child_paras = c_paras
                        child_stats = c_stats
                        break

                    eff_left = new_left
                    eff_right = new_right
                    if not _auto_bfc_fits(eff_right - eff_left, min_w, max_auto_w):
                        cands = [f.my1 for f in b_active if f.my1 > y + EPS]
                        if not cands:
                            bfc_y = y
                            bfc_x = margins.left
                            w = max(min_w, max_auto_w)
                            h = cand_h
                            child_boxes = c_boxes
                            child_paras = c_paras
                            child_stats = c_stats
                            oversized = True
                            break
                        y = min(cands)
                        steps += 1
                        stepped = True
                        break

                if not stepped:
                    break

            _record_steps(stats, steps)
            if oversized:
                stats["oversized_count"] += 1

        if child_stats is not None:
            _merge_stats(stats, child_stats)
        if child_boxes or child_paras:
            _translate_subtree(child_boxes, child_paras, bfc_x, bfc_y)
            paragraphs.update(child_paras)

        boxes.append(
            _make_box(
                box_id=elem_id,
                kind="bfc_block",
                bfc_id=bfc_id,
                x=bfc_x,
                y=bfc_y,
                width=w,
                height=h,
                margins=margins,
                clear_mode=clear_mode,
                round_values=False,
            )
        )
        boxes.extend(child_boxes)
        state.prev_border_bottom = bfc_y + h
        state.pending_margin = margins.bottom
        state.has_prev_block = True

    normal_flow_height = state.flow_y
    all_floats = state.left_floats + state.right_floats
    max_float_bottom = max((f.my1 for f in all_floats), default=0.0)
    return boxes, paragraphs, normal_flow_height, max_float_bottom, stats, state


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
    boxes, paragraphs, normal_flow_h, max_float_b, stats, _ = _layout_bfc(
        elements=elements,
        container_width=container_width,
        bfc_id="root",
        default_line_height=default_line_height,
        default_ascent=default_ascent,
        default_char_w=default_char_w,
        glyph_widths=glyph_widths,
        collapse_margins=collapse_margins,
    )
    _finalize_rounding(boxes, paragraphs)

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
