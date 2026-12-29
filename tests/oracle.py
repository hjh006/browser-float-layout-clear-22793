#!/usr/bin/env python3
"""Independent Integer-Grid Occupancy Oracle, Invariant Auditor & ASCII Layout Comparator.

ClawHunt Order #22793 (Bid #93482 · B6 Feature Implementation · Browser Engine · Expert · #13780).
Pure Python 3.12 standard library only.
"""
from __future__ import annotations

import copy
import importlib.util
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

_REF_PATH = Path(__file__).resolve().parent.parent / "solution" / "engine.py"
_SPEC = importlib.util.spec_from_file_location("_ref_float_22793", _REF_PATH)
assert _SPEC and _SPEC.loader
_REF_MOD = importlib.util.module_from_spec(_SPEC)
sys.modules["_ref_float_22793"] = _REF_MOD
_SPEC.loader.exec_module(_REF_MOD)

EPS = 1e-6


def _close(a: Any, b: Any, tol: float = 0.01) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(float(a) - float(b)) <= tol
    return a == b


def _is_int_like(val: float) -> bool:
    return abs(val - round(val)) <= 1e-6


def _collect_expected_specs(
    elements: List[Dict[str, Any]],
    bfc_id: str,
    default_ascent: float,
    bf_ids: List[Tuple[str, str, str]],
    para_specs: Dict[str, Dict[str, Any]],
) -> None:
    """Recursively collect expected block/float IDs and paragraph specs from payload."""
    for elem in elements:
        kind = str(elem.get("kind", "block")).lower().strip()
        eid = str(elem["id"])
        clear_mode = str(elem.get("clear", "none")).lower().strip()
        if kind == "paragraph":
            para_specs[eid] = {
                "id": eid,
                "bfc_id": bfc_id,
                "text": str(elem.get("text", "")),
                "clear": clear_mode,
                "ascent": max(0.0, float(elem.get("ascent", default_ascent))),
            }
        else:
            bf_ids.append((eid, kind, bfc_id))
            children = elem.get("children") or []
            if children:
                _collect_expected_specs(children, eid, default_ascent, bf_ids, para_specs)


def _check_schema(out: Any) -> List[str]:
    if not isinstance(out, dict):
        return ["B1_SCHEMA:output_not_dict"]
    req = (
        "status", "container_width", "container_height",
        "normal_flow_height", "max_float_bottom", "establish_bfc",
        "boxes", "lines", "by_id", "paragraphs", "diagnostics",
    )
    miss = [k for k in req if k not in out]
    if miss:
        return [f"B1_SCHEMA:missing_keys={miss}"]
    if out["status"] != "ok":
        return [f"B1_SCHEMA:status={out['status']}"]
    if not isinstance(out["boxes"], list) or not isinstance(out["lines"], list) or not isinstance(out["by_id"], dict):
        return ["B1_SCHEMA:invalid_collection_types"]
    if not isinstance(out["paragraphs"], dict) or not isinstance(out["diagnostics"], dict):
        return ["B1_SCHEMA:invalid_meta_types"]

    diag_req = (
        "placed_count", "expected_block_and_float_count", "line_count",
        "total_chars_input", "total_chars_placed", "dropped_chars", "dropped_boxes",
        "release_boundary_steps", "max_steps_per_item",
        "left_float_count", "right_float_count", "cleared_count", "oversized_count",
    )
    dmiss = [k for k in diag_req if k not in out["diagnostics"]]
    if dmiss:
        return [f"B1_SCHEMA:missing_diagnostics={dmiss}"]

    box_req = ("id", "kind", "bfc_id", "clear", "x", "y", "width", "height", "margin_box")
    line_req = ("paragraph_id", "line_index", "start", "end", "text", "baseline", "available_interval")
    for b in out["boxes"]:
        if not isinstance(b, dict):
            return ["B1_SCHEMA:box_not_dict"]
        for k in box_req:
            if k not in b:
                return [f"B1_SCHEMA:box_missing_{k}"]
        if not isinstance(b["margin_box"], list) or len(b["margin_box"]) != 4:
            return [f"B1_SCHEMA:invalid_margin_box:{b.get('id')}"]
        if b["kind"] == "line":
            for k in line_req:
                if k not in b:
                    return [f"B1_SCHEMA:line_missing_{k}:{b.get('id')}"]
            iv = b["available_interval"]
            if not isinstance(iv, list) or len(iv) != 2:
                return [f"B1_SCHEMA:invalid_available_interval:{b.get('id')}"]
    if len(out["by_id"]) != len(out["boxes"]):
        return ["B1_SCHEMA:by_id_count_mismatch"]
    if len(out["lines"]) != sum(1 for b in out["boxes"] if b["kind"] == "line"):
        return ["B1_SCHEMA:lines_list_mismatch"]
    return []


def _rect_for_collision(box: Dict[str, Any]) -> Tuple[float, float, float, float]:
    """Float exclusions use margin_box; lines and BFC blocks use border box."""
    if box["kind"] == "float":
        mb = box["margin_box"]
        return float(mb[0]), float(mb[1]), float(mb[2]), float(mb[3])
    x = float(box["x"])
    y = float(box["y"])
    return x, y, x + float(box["width"]), y + float(box["height"])


def _check_integer_grid_occupancy(
    boxes_in_bfc: List[Dict[str, Any]],
    bfc_id: str,
) -> Tuple[List[str], Optional[Dict[str, Any]], List[Tuple[float, float, float, float]]]:
    """Independent integer-grid occupancy verifier (1x1 unit pixel grid + coordinate-compressed exact grid).

    Boundary touching (a.x1 == b.x0 or a.y1 == b.y0) occupies disjoint half-open cells [x0, x1) x [y0, y1)
    and therefore reports ZERO false overlaps.
    """
    blockers: List[str] = []
    first_conflict: Optional[Dict[str, Any]] = None
    conflict_rects: List[Tuple[float, float, float, float]] = []

    participating = [b for b in boxes_in_bfc if b["kind"] in ("float", "line", "bfc_block")]
    rects: List[Tuple[Dict[str, Any], float, float, float, float]] = []
    for b in participating:
        x0, y0, x1, y1 = _rect_for_collision(b)
        if x1 > x0 + 0.01 and y1 > y0 + 0.01:
            rects.append((b, x0, y0, x1, y1))

    if len(rects) < 2:
        return blockers, first_conflict, conflict_rects

    # Mode 1: Direct 1x1 unit integer pixel occupancy grid when integer-aligned and bounded
    all_int = all(
        _is_int_like(x0) and _is_int_like(y0) and _is_int_like(x1) and _is_int_like(y1)
        for _, x0, y0, x1, y1 in rects
    )
    max_x = max(x1 for _, _, _, x1, _ in rects)
    max_y = max(y1 for _, _, _, _, y1 in rects)
    min_x = min(x0 for _, x0, _, _, _ in rects)
    min_y = min(y0 for _, _, y0, _, _ in rects)

    if all_int and min_x >= 0 and min_y >= 0 and max_x <= 600 and max_y <= 600:
        w_cells = int(round(max_x))
        h_cells = int(round(max_y))
        # Store occupying float box per cell; also track non-float owners for float-vs-line/bfc conflicts
        float_grid: List[List[Optional[Dict[str, Any]]]] = [[None] * w_cells for _ in range(h_cells)]
        seen_pairs = set()

        for b, x0, y0, x1, y1 in rects:
            ix0, iy0, ix1, iy1 = int(round(x0)), int(round(y0)), int(round(x1)), int(round(y1))
            if b["kind"] == "float":
                for cy in range(iy0, iy1):
                    row = float_grid[cy]
                    for cx in range(ix0, ix1):
                        prev = row[cx]
                        if prev is not None and prev["id"] != b["id"]:
                            pair = tuple(sorted((prev["id"], b["id"])))
                            if pair not in seen_pairs:
                                seen_pairs.add(pair)
                                blockers.append(f"B3_NO_OVERLAP:grid_float_float:{bfc_id}:{pair[0]}x{pair[1]}@({cx},{cy})")
                                conflict_rects.append((float(cx), float(cy), float(cx + 1), float(cy + 1)))
                                if first_conflict is None:
                                    first_conflict = {
                                        "kind": "float_float_overlap",
                                        "bfc_id": bfc_id,
                                        "box_a": prev["id"],
                                        "box_b": b["id"],
                                        "cell": [cx, cy],
                                    }
                        else:
                            row[cx] = b

        for b, x0, y0, x1, y1 in rects:
            if b["kind"] == "float":
                continue
            ix0, iy0, ix1, iy1 = int(round(x0)), int(round(y0)), int(round(x1)), int(round(y1))
            for cy in range(iy0, iy1):
                row = float_grid[cy]
                for cx in range(ix0, ix1):
                    flt = row[cx]
                    if flt is not None:
                        pair = (flt["id"], b["id"])
                        if pair not in seen_pairs:
                            seen_pairs.add(pair)
                            blockers.append(f"B3_NO_OVERLAP:grid_float_{b['kind']}:{bfc_id}:{flt['id']}x{b['id']}@({cx},{cy})")
                            conflict_rects.append((float(cx), float(cy), float(cx + 1), float(cy + 1)))
                            if first_conflict is None:
                                first_conflict = {
                                    "kind": f"float_{b['kind']}_overlap",
                                    "bfc_id": bfc_id,
                                    "float_id": flt["id"],
                                    "box_id": b["id"],
                                    "line_index": b.get("line_index"),
                                    "paragraph_id": b.get("paragraph_id"),
                                    "cell": [cx, cy],
                                }
        return blockers, first_conflict, conflict_rects

    # Mode 2: Exact coordinate-compressed 2D integer grid (handles fractional & huge coordinates exactly)
    xs = sorted({round(v, 4) for _, x0, _, x1, _ in rects for v in (x0, x1)})
    ys = sorted({round(v, 4) for _, _, y0, _, y1 in rects for v in (y0, y1)})
    x_idx = {v: i for i, v in enumerate(xs)}
    y_idx = {v: i for i, v in enumerate(ys)}
    nx = max(0, len(xs) - 1)
    ny = max(0, len(ys) - 1)
    if nx == 0 or ny == 0:
        return blockers, first_conflict, conflict_rects

    cgrid: List[List[Optional[Dict[str, Any]]]] = [[None] * nx for _ in range(ny)]
    seen_pairs = set()

    for b, x0, y0, x1, y1 in rects:
        if b["kind"] != "float":
            continue
        ix0, ix1 = x_idx[round(x0, 4)], x_idx[round(x1, 4)]
        iy0, iy1 = y_idx[round(y0, 4)], y_idx[round(y1, 4)]
        for cy in range(iy0, iy1):
            if ys[cy + 1] - ys[cy] <= 0.01:
                continue
            row = cgrid[cy]
            for cx in range(ix0, ix1):
                if xs[cx + 1] - xs[cx] <= 0.01:
                    continue
                prev = row[cx]
                if prev is not None and prev["id"] != b["id"]:
                    pair = tuple(sorted((prev["id"], b["id"])))
                    if pair not in seen_pairs:
                        seen_pairs.add(pair)
                        blockers.append(
                            f"B3_NO_OVERLAP:cgrid_float_float:{bfc_id}:{pair[0]}x{pair[1]}@({xs[cx]},{ys[cy]})"
                        )
                        conflict_rects.append((xs[cx], ys[cy], xs[cx + 1], ys[cy + 1]))
                        if first_conflict is None:
                            first_conflict = {
                                "kind": "float_float_overlap",
                                "bfc_id": bfc_id,
                                "box_a": prev["id"],
                                "box_b": b["id"],
                                "cell_bounds": [xs[cx], ys[cy], xs[cx + 1], ys[cy + 1]],
                            }
                else:
                    row[cx] = b

    for b, x0, y0, x1, y1 in rects:
        if b["kind"] == "float":
            continue
        ix0, ix1 = x_idx[round(x0, 4)], x_idx[round(x1, 4)]
        iy0, iy1 = y_idx[round(y0, 4)], y_idx[round(y1, 4)]
        for cy in range(iy0, iy1):
            if ys[cy + 1] - ys[cy] <= 0.01:
                continue
            row = cgrid[cy]
            for cx in range(ix0, ix1):
                if xs[cx + 1] - xs[cx] <= 0.01:
                    continue
                flt = row[cx]
                if flt is not None:
                    pair = (flt["id"], b["id"])
                    if pair not in seen_pairs:
                        seen_pairs.add(pair)
                        blockers.append(
                            f"B3_NO_OVERLAP:cgrid_float_{b['kind']}:{bfc_id}:{flt['id']}x{b['id']}@({xs[cx]},{ys[cy]})"
                        )
                        conflict_rects.append((xs[cx], ys[cy], xs[cx + 1], ys[cy + 1]))
                        if first_conflict is None:
                            first_conflict = {
                                "kind": f"float_{b['kind']}_overlap",
                                "bfc_id": bfc_id,
                                "float_id": flt["id"],
                                "box_id": b["id"],
                                "line_index": b.get("line_index"),
                                "paragraph_id": b.get("paragraph_id"),
                                "cell_bounds": [xs[cx], ys[cy], xs[cx + 1], ys[cy + 1]],
                            }

    return blockers, first_conflict, conflict_rects


def render_ascii_diagram(
    out: Dict[str, Any],
    title: str = "LAYOUT",
    cols: int = 60,
    rows: int = 16,
    conflict_rects: Optional[List[Tuple[float, float, float, float]]] = None,
) -> str:
    """Render a compact human-readable ASCII geometric layout diagram of the root BFC."""
    root_boxes = [b for b in (out.get("boxes") or []) if b.get("bfc_id") == "root"]
    max_x = max([float(out.get("container_width", 1.0))] + [float(b["margin_box"][2]) for b in root_boxes] + [1.0])
    max_y = max([float(out.get("container_height", 1.0))] + [float(b["margin_box"][3]) for b in root_boxes] + [1.0])

    # Pre-extract geometric rectangles for exact center-point sampling
    float_rects: List[Tuple[float, float, float, float, str]] = []
    other_rects: List[Tuple[float, float, float, float, str]] = []
    for b in root_boxes:
        kind = b["kind"]
        x0, y0, x1, y1 = _rect_for_collision(b)
        if x1 <= x0 + EPS or y1 <= y0 + EPS:
            continue
        if kind == "float":
            float_rects.append((x0, y0, x1, y1, "L" if b.get("float") == "left" else "R"))
        elif kind == "bfc_block":
            other_rects.append((x0, y0, x1, y1, "B"))
        elif kind == "line":
            other_rects.append((x0, y0, x1, y1, "="))

    c_rects = list(conflict_rects or [])
    canvas: List[List[str]] = []
    for r in range(rows):
        cy = (r + 0.5) * max_y / rows
        row_chars: List[str] = []
        for c in range(cols):
            cx = (c + 0.5) * max_x / cols
            f_hits = [ch for x0, y0, x1, y1, ch in float_rects if x0 <= cx < x1 and y0 <= cy < y1]
            o_hits = [ch for x0, y0, x1, y1, ch in other_rects if x0 <= cx < x1 and y0 <= cy < y1]
            if len(f_hits) >= 2 or (f_hits and o_hits):
                row_chars.append("X")
            elif f_hits:
                row_chars.append(f_hits[0])
            elif o_hits:
                row_chars.append(o_hits[0])
            else:
                row_chars.append(".")
        canvas.append(row_chars)

    # Ensure even sub-cell conflict witnesses are visibly marked
    for x0, y0, x1, y1 in c_rects:
        cc = max(0, min(cols - 1, int(((x0 + x1) * 0.5) / max_x * cols)))
        rr = max(0, min(rows - 1, int(((y0 + y1) * 0.5) / max_y * rows)))
        canvas[rr][cc] = "X"

    header = f"[{title}] W={max_x:.1f} H={max_y:.1f} (L=left R=right ==line B=bfc X=conflict)"
    border = "+" + "-" * cols + "+"
    lines = [header, border]
    for r in range(rows):
        lines.append("|" + "".join(canvas[r]) + "|")
    lines.append(border)
    return "\n".join(lines)


def _check_invariants(
    out: Dict[str, Any],
    wl: Dict[str, Any],
) -> Tuple[List[str], Optional[Dict[str, Any]], List[Tuple[float, float, float, float]]]:
    blockers: List[str] = []
    first_conflict: Optional[Dict[str, Any]] = None
    all_conflict_rects: List[Tuple[float, float, float, float]] = []

    default_ascent = max(0.0, float(wl.get("default_ascent", 16.0)))
    exp_bf_list: List[Tuple[str, str, str]] = []
    para_specs: Dict[str, Dict[str, Any]] = {}
    _collect_expected_specs(list(wl.get("elements") or []), "root", default_ascent, exp_bf_list, para_specs)

    boxes = out["boxes"]
    lines = out["lines"]
    diag = out["diagnostics"]

    # 1. Zero dropped blocks/floats and strict character conservation
    exp_bf_ids = {eid for eid, _, _ in exp_bf_list}
    got_bf_ids = {b["id"] for b in boxes if b["kind"] != "line"}
    if exp_bf_ids != got_bf_ids:
        missing = sorted(exp_bf_ids - got_bf_ids)
        extra = sorted(got_bf_ids - exp_bf_ids)
        blockers.append(f"B2_NO_DROPPED_ITEMS:bf_ids_mismatch:missing={missing[:5]},extra={extra[:5]}")
        if first_conflict is None:
            first_conflict = {"kind": "dropped_or_extra_box", "missing": missing[:5], "extra": extra[:5]}

    total_chars_in = sum(len(p["text"]) for p in para_specs.values())
    total_chars_placed = sum(len(ln["text"]) for ln in lines)
    if total_chars_placed != total_chars_in or diag["dropped_chars"] != 0 or diag["dropped_boxes"] != 0:
        blockers.append(
            f"B2_NO_DROPPED_ITEMS:char_conservation_failed:in={total_chars_in},placed={total_chars_placed}"
        )
        if first_conflict is None:
            first_conflict = {
                "kind": "character_conservation_failure",
                "chars_input": total_chars_in,
                "chars_placed": total_chars_placed,
            }

    # Check per-paragraph contiguous span, baseline, and character conservation
    lines_by_para: Dict[str, List[Dict[str, Any]]] = {pid: [] for pid in para_specs}
    for ln in lines:
        pid = ln["paragraph_id"]
        if pid in lines_by_para:
            lines_by_para[pid].append(ln)
        else:
            blockers.append(f"B1_SCHEMA:unknown_paragraph_id:{pid}")

    for pid, pspec in para_specs.items():
        text = pspec["text"]
        p_lines = lines_by_para[pid]
        if pid not in out["paragraphs"]:
            blockers.append(f"B1_SCHEMA:missing_paragraph_summary:{pid}")
        if not text:
            if len(p_lines) != 0:
                blockers.append(f"B2_NO_DROPPED_ITEMS:empty_paragraph_emitted_lines:{pid}")
            continue
        rebuilt = []
        exp_start = 0
        for idx, ln in enumerate(p_lines):
            if ln["line_index"] != idx:
                blockers.append(f"B1_SCHEMA:non_contiguous_line_index:{pid}:{ln['line_index']}!={idx}")
            if ln["start"] != exp_start or ln["end"] <= ln["start"] or ln["end"] > len(text):
                blockers.append(f"B2_NO_DROPPED_ITEMS:bad_span:{pid}#L{idx}:[{ln['start']},{ln['end']})")
                if first_conflict is None:
                    first_conflict = {"kind": "span_discontinuity", "line_id": ln["id"], "line_index": idx}
            elif ln["text"] != text[ln["start"]:ln["end"]]:
                blockers.append(f"B2_NO_DROPPED_ITEMS:text_slice_mismatch:{pid}#L{idx}")
                if first_conflict is None:
                    first_conflict = {"kind": "text_mismatch", "line_id": ln["id"], "line_index": idx}
            exp_start = ln["end"]
            rebuilt.append(ln["text"])
            exp_base = round(float(ln["y"]) + pspec["ascent"], 4)
            if not _close(ln["baseline"], exp_base):
                blockers.append(f"B1_SCHEMA:baseline_mismatch:{ln['id']}:{ln['baseline']}!={exp_base}")
                if first_conflict is None:
                    first_conflict = {"kind": "baseline_mismatch", "line_id": ln["id"], "line_index": idx}
            iv = ln["available_interval"]
            if float(ln["x"]) < float(iv[0]) - 0.01:
                blockers.append(f"B4_FLOAT_MONOTONIC_AND_BAND:line_left_of_band:{ln['id']}")
                if first_conflict is None:
                    first_conflict = {"kind": "line_left_of_band", "line_id": ln["id"], "line_index": idx}

        if "".join(rebuilt) != text or exp_start != len(text):
            blockers.append(f"B2_NO_DROPPED_ITEMS:paragraph_text_not_conserved:{pid}")
            if first_conflict is None:
                first_conflict = {"kind": "paragraph_text_loss", "paragraph_id": pid}

    # 2. Non-negative geometry check
    for b in boxes:
        mb = b["margin_box"]
        if (
            float(b["x"]) < -0.01
            or float(b["y"]) < -0.01
            or float(b["width"]) < -0.01
            or float(b["height"]) < -0.01
            or float(mb[0]) < -0.01
            or float(mb[1]) < -0.01
        ):
            blockers.append(f"B3_NO_OVERLAP:negative_geometry:{b['id']}")

    # 3. Per-BFC checks: independent integer-grid occupancy, monotonic float tops, clear compliance
    boxes_by_bfc: Dict[str, List[Dict[str, Any]]] = {}
    for b in boxes:
        boxes_by_bfc.setdefault(b["bfc_id"], []).append(b)

    total_floats = 0
    max_floats_in_bfc = 0
    for bfc_id, b_list in boxes_by_bfc.items():
        occ_blockers, occ_conflict, c_rects = _check_integer_grid_occupancy(b_list, bfc_id)
        blockers.extend(occ_blockers)
        if first_conflict is None and occ_conflict is not None:
            first_conflict = occ_conflict
        if bfc_id == "root":
            all_conflict_rects.extend(c_rects)

        # Monotonic float top ordering & clear compliance in document order
        prev_flt_my0: Optional[float] = None
        max_left_my1 = 0.0
        max_right_my1 = 0.0
        bfc_float_count = 0
        for b in b_list:
            clear_mode = str(b.get("clear", "none"))
            req_clear = 0.0
            if clear_mode == "left":
                req_clear = max_left_my1
            elif clear_mode == "right":
                req_clear = max_right_my1
            elif clear_mode == "both":
                req_clear = max(max_left_my1, max_right_my1)

            if req_clear > 0.0:
                check_y = float(b["margin_box"][1]) if b["kind"] == "float" else float(b["y"])
                if check_y < req_clear - 0.01:
                    blockers.append(f"B5_CLEAR_AND_BFC_ENCLOSURE:clear_violated:{b['id']}:{check_y}<{req_clear}")
                    if first_conflict is None:
                        first_conflict = {
                            "kind": "clear_violation",
                            "box_id": b["id"],
                            "clear": clear_mode,
                            "got_y": check_y,
                            "min_required_y": req_clear,
                        }

            if b["kind"] == "float":
                bfc_float_count += 1
                my0 = float(b["margin_box"][1])
                my1 = float(b["margin_box"][3])
                if prev_flt_my0 is not None and my0 < prev_flt_my0 - 0.01:
                    blockers.append(f"B4_FLOAT_MONOTONIC_AND_BAND:non_monotonic_top:{b['id']}:{my0}<{prev_flt_my0}")
                    if first_conflict is None:
                        first_conflict = {
                            "kind": "monotonic_float_top_violation",
                            "float_id": b["id"],
                            "my0": my0,
                            "prev_my0": prev_flt_my0,
                        }
                prev_flt_my0 = my0 if prev_flt_my0 is None else max(prev_flt_my0, my0)
                if b.get("float") == "right":
                    max_right_my1 = max(max_right_my1, my1)
                else:
                    max_left_my1 = max(max_left_my1, my1)

        total_floats += bfc_float_count
        max_floats_in_bfc = max(max_floats_in_bfc, bfc_float_count)

    # 4. Parent BFC height enclosure
    est_bfc = bool(wl.get("establish_bfc", True))
    root_floats = [b for b in boxes_by_bfc.get("root", []) if b["kind"] == "float"]
    exp_max_flt = max((float(f["margin_box"][3]) for f in root_floats), default=0.0)
    if not _close(out["max_float_bottom"], exp_max_flt):
        blockers.append(f"B5_CLEAR_AND_BFC_ENCLOSURE:max_float_bottom:{out['max_float_bottom']}!={exp_max_flt}")
    exp_root_h = max(float(out["normal_flow_height"]), exp_max_flt) if est_bfc else float(out["normal_flow_height"])
    if not _close(out["container_height"], exp_root_h):
        blockers.append(f"B5_CLEAR_AND_BFC_ENCLOSURE:root_height:{out['container_height']}!={exp_root_h}")

    # Verify every nested auto-height BFC block encloses its descendant floats
    by_id = out["by_id"]
    for bfc_id, inner_boxes in boxes_by_bfc.items():
        if bfc_id == "root" or bfc_id not in by_id:
            continue
        parent_box = by_id[bfc_id]
        inner_floats = [b for b in inner_boxes if b["kind"] == "float"]
        if inner_floats:
            max_inner_y1 = max(float(f["margin_box"][3]) for f in inner_floats)
            parent_y1 = float(parent_box["y"]) + float(parent_box["height"])
            if parent_y1 < max_inner_y1 - 0.01:
                blockers.append(
                    f"B5_CLEAR_AND_BFC_ENCLOSURE:nested_bfc_not_enclosing:{bfc_id}:{parent_y1}<{max_inner_y1}"
                )

    # 5. Bounded release-boundary step budget (anti-1px-stepping / anti-loop)
    max_steps = int(diag["max_steps_per_item"])
    total_steps = int(diag["release_boundary_steps"])
    if max_steps < 0 or max_steps > max_floats_in_bfc:
        blockers.append(f"B6_LOOP_OR_STEP_BUDGET:max_steps_per_item={max_steps}>max_floats={max_floats_in_bfc}")
    step_cap = max(1, len(boxes)) * max(1, max_floats_in_bfc)
    if total_steps < 0 or total_steps > step_cap:
        blockers.append(f"B6_LOOP_OR_STEP_BUDGET:total_steps={total_steps}>cap={step_cap}")

    return blockers, first_conflict, all_conflict_rects


def verify_case(case_spec: Dict[str, Any], candidate_output: Any) -> Tuple[bool, List[str], List[str], Dict[str, Any]]:
    """Verify candidate output against independent invariants + exact reference coordinates.

    Returns (passed, blockers, diffs, diagnostics_bundle).
    """
    blockers = _check_schema(candidate_output)
    if blockers:
        return False, blockers, blockers, {"first_conflict_line": {"kind": "schema_error"}, "ascii_diagram": ""}

    wl = case_spec["workload"]
    inv_blockers, first_conflict, conflict_rects = _check_invariants(candidate_output, wl)
    blockers.extend(inv_blockers)

    expected = _REF_MOD.run(copy.deepcopy(wl))
    diffs: List[str] = []
    bug_cls = case_spec.get("bug_class", "general")

    def _tag(detail: str) -> None:
        if bug_cls in ("wrap_band", "release_boundary", "monotonic_top", "right_align", "boundary_touch", "float_margin"):
            blockers.append(f"B4_FLOAT_MONOTONIC_AND_BAND:{detail}")
        elif bug_cls in ("clear_rule", "bfc_enclosure"):
            blockers.append(f"B5_CLEAR_AND_BFC_ENCLOSURE:{detail}")
        elif bug_cls in ("vertical_span", "bfc_avoidance"):
            blockers.append(f"B3_NO_OVERLAP:{detail}")
        elif bug_cls in ("oversized_no_drop",):
            blockers.append(f"B2_NO_DROPPED_ITEMS:{detail}")
        elif bug_cls in ("zero_width_stall",):
            blockers.append(f"B6_LOOP_OR_STEP_BUDGET:{detail}")

    for key in ("container_height", "normal_flow_height", "max_float_bottom"):
        if not _close(candidate_output[key], expected[key]):
            diffs.append(f"{key}: got={candidate_output[key]} exp={expected[key]}")
            _tag(key)

    c_by_id = candidate_output["by_id"]
    e_by_id = expected["by_id"]
    if set(c_by_id.keys()) != set(e_by_id.keys()):
        missing = sorted(set(e_by_id.keys()) - set(c_by_id.keys()))
        extra = sorted(set(c_by_id.keys()) - set(e_by_id.keys()))
        diffs.append(f"box_id_set_mismatch: missing={missing[:4]} extra={extra[:4]}")
        _tag("box_id_set_mismatch")
        if first_conflict is None:
            first_conflict = {"kind": "box_id_mismatch", "missing": missing[:4], "extra": extra[:4]}
    else:
        for bid, eb in e_by_id.items():
            cb = c_by_id[bid]
            for fld in ("kind", "bfc_id", "x", "y", "width", "height"):
                if not _close(cb.get(fld), eb.get(fld)):
                    diffs.append(f"box[{bid}].{fld}: got={cb.get(fld)} exp={eb.get(fld)}")
                    _tag(f"box_{bid}_{fld}")
                    if first_conflict is None:
                        first_conflict = {
                            "kind": "coordinate_mismatch",
                            "box_id": bid,
                            "field": fld,
                            "got": cb.get(fld),
                            "expected": eb.get(fld),
                            "line_index": eb.get("line_index"),
                            "paragraph_id": eb.get("paragraph_id"),
                        }
            for idx_m in range(4):
                if not _close(cb["margin_box"][idx_m], eb["margin_box"][idx_m]):
                    diffs.append(f"box[{bid}].margin_box[{idx_m}]: got={cb['margin_box'][idx_m]} exp={eb['margin_box'][idx_m]}")
                    _tag(f"box_{bid}_margin_box")
                    break
            if eb["kind"] == "line":
                for fld in ("line_index", "start", "end", "text", "baseline"):
                    if not _close(cb.get(fld), eb.get(fld)):
                        diffs.append(f"line[{bid}].{fld}: got={cb.get(fld)} exp={eb.get(fld)}")
                        _tag(f"line_{bid}_{fld}")
                        if first_conflict is None:
                            first_conflict = {
                                "kind": "line_mismatch",
                                "line_id": bid,
                                "field": fld,
                                "got": cb.get(fld),
                                "expected": eb.get(fld),
                            }
                for iv_i in range(2):
                    if not _close(cb["available_interval"][iv_i], eb["available_interval"][iv_i]):
                        diffs.append(
                            f"line[{bid}].available_interval: got={cb['available_interval']} exp={eb['available_interval']}"
                        )
                        _tag(f"line_{bid}_interval")
                        if first_conflict is None:
                            first_conflict = {
                                "kind": "available_interval_mismatch",
                                "line_id": bid,
                                "got": cb["available_interval"],
                                "expected": eb["available_interval"],
                            }
                        break

    for pid, ep in expected["paragraphs"].items():
        cp = candidate_output["paragraphs"].get(pid)
        if cp is None:
            diffs.append(f"missing_paragraph[{pid}]")
            _tag(f"para_{pid}")
            continue
        for fld in ("line_count", "start_y", "end_y", "conserved"):
            if not _close(cp.get(fld), ep.get(fld)):
                diffs.append(f"paragraph[{pid}].{fld}: got={cp.get(fld)} exp={ep.get(fld)}")
                _tag(f"para_{pid}_{fld}")

    uniq = list(dict.fromkeys(blockers))
    passed = len(diffs) == 0 and len(uniq) == 0
    diagram = ""
    if not passed:
        act_diag = render_ascii_diagram(candidate_output, title=f"ACTUAL {case_spec['id']}", conflict_rects=conflict_rects)
        exp_diag = render_ascii_diagram(expected, title=f"EXPECTED {case_spec['id']}")
        diagram = act_diag + "\n" + exp_diag

    return passed, uniq, diffs, {
        "first_conflict_line": first_conflict,
        "ascii_diagram": diagram,
    }
