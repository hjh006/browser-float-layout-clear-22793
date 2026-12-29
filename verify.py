#!/usr/bin/env python3
"""Self-contained offline verifier for browser-float-layout-clear-22793 (Order #22793 / Bid #93482)."""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Tuple

BENCH_ROOT = Path(__file__).resolve().parent
if str(BENCH_ROOT) not in sys.path:
    sys.path.insert(0, str(BENCH_ROOT))

from tests.runner import evaluate_candidate  # noqa: E402


def run_unittest(engine_dir: Path, test_file: Path) -> Tuple[bool, int, str]:
    with tempfile.TemporaryDirectory(prefix="v22793f_") as td:
        tmp = Path(td)
        shutil.copy2(engine_dir / "engine.py", tmp / "engine.py")
        shutil.copy2(BENCH_ROOT / "starter" / "sample.json", tmp / "sample.json")
        shutil.copy2(test_file, tmp / test_file.name)
        proc = subprocess.run(
            [sys.executable, "-m", "unittest", test_file.name, "-v"],
            cwd=str(tmp),
            capture_output=True,
            text=True,
        )
        return proc.returncode == 0, proc.returncode, proc.stdout + proc.stderr


def run_mutations() -> Dict[str, Any]:
    spec = json.loads((BENCH_ROOT / "tests" / "mutation.json").read_text(encoding="utf-8"))
    ref_src = (BENCH_ROOT / "solution" / "engine.py").read_text(encoding="utf-8")
    killed = 0
    results: List[Dict[str, Any]] = []
    for m in spec["mutants"]:
        mid = m["id"]
        assert m["find"] in ref_src, f"Mutant pattern missing: {mid}"
        mutated = ref_src.replace(m["find"], m["replace"], 1)
        with tempfile.TemporaryDirectory(prefix=f"mut_{mid}_") as td:
            tdp = Path(td)
            (tdp / "engine.py").write_text(mutated, encoding="utf-8")
            ev = evaluate_candidate(tdp)
            is_killed = not ev["passed"]
            if is_killed:
                killed += 1
            first_fail = (ev.get("failed_cases") or [{}])[0]
            results.append(
                {
                    "id": mid,
                    "description": m.get("description", ""),
                    "killed": is_killed,
                    "cases_passed": ev.get("cases_passed"),
                    "cases_total": ev.get("cases_total"),
                    "blocker_count": ev.get("blocker_count"),
                    "sample_failure_case": first_fail.get("id"),
                    "sample_first_conflict": first_fail.get("first_conflict_line"),
                    "sample_diffs": (first_fail.get("diffs") or [])[:2],
                }
            )
    total = len(spec["mutants"])
    return {"killed": killed, "total": total, "kill_rate": round(killed / total, 4), "mutants": results}


def write_sha256sums() -> int:
    entries: List[str] = []
    for p in sorted(BENCH_ROOT.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(BENCH_ROOT).as_posix()
        if rel == "SHA256SUMS" or "/__pycache__/" in f"/{rel}" or rel.startswith(".git/"):
            continue
        entries.append(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {rel}")
    (BENCH_ROOT / "SHA256SUMS").write_text("\n".join(entries) + "\n", encoding="utf-8")
    return len(entries)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--candidate", default="")
    ap.add_argument("--write-sums", action="store_true")
    ap.add_argument("--report-out", default="")
    args = ap.parse_args()

    if args.candidate:
        cand_dir = Path(args.candidate).resolve()
        base_ok, base_rc, _ = run_unittest(cand_dir, BENCH_ROOT / "starter" / "test_base.py")
        ev = evaluate_candidate(cand_dir)
        exit_code = 0 if (base_ok and ev["passed"]) else 1
        out = {
            "candidate": str(cand_dir),
            "exit_status": exit_code,
            "baseline_passed": base_ok,
            "baseline_exit_code": base_rc,
            "evaluation": ev,
        }
        print(json.dumps(out, indent=2, ensure_ascii=False))
        raise SystemExit(exit_code)

    if args.all or not args.write_sums:
        st_base_ok, st_base_rc, _ = run_unittest(BENCH_ROOT / "starter", BENCH_ROOT / "starter" / "test_base.py")
        st_ev = evaluate_candidate(BENCH_ROOT / "starter")

        ref_base_ok, ref_base_rc, _ = run_unittest(BENCH_ROOT / "solution", BENCH_ROOT / "starter" / "test_base.py")
        ref_self_ok, ref_self_rc, ref_self_log = run_unittest(BENCH_ROOT / "solution", BENCH_ROOT / "solution" / "test.py")
        ref_ev = evaluate_candidate(BENCH_ROOT / "solution")
        mut_res = run_mutations()

        overall = (
            st_base_ok
            and (not st_ev["passed"])
            and ref_base_ok
            and ref_self_ok
            and ref_ev["passed"]
            and (mut_res["killed"] == mut_res["total"])
        )
        exit_status = 0 if overall else 1
        first_starter_fail = (st_ev.get("failed_cases") or [{}])[0]

        report = {
            "task_id": "browser-float-layout-clear-22793",
            "order_id": 22793,
            "bid_id": 93482,
            "python_version": sys.version.split()[0],
            "exit_status": exit_status,
            "overall_passed": overall,
            "starter_control": {
                "baseline_8_passed": st_base_ok,
                "baseline_exit_code": st_base_rc,
                "hidden_passed": st_ev["passed"],
                "cases_passed": st_ev["cases_passed"],
                "cases_total": st_ev["cases_total"],
                "blocker_count": st_ev["blocker_count"],
                "rubric_100": st_ev["rubric"]["weighted_total_100"],
                "first_failure_case": first_starter_fail.get("id"),
                "first_failure_input": first_starter_fail.get("failing_input_summary"),
                "first_failure_conflict": first_starter_fail.get("first_conflict_line"),
                "first_failure_diffs": (first_starter_fail.get("diffs") or [])[:4],
                "first_failure_ascii_diagram": first_starter_fail.get("ascii_diagram", ""),
            },
            "reference_control": {
                "baseline_8_passed": ref_base_ok,
                "baseline_exit_code": ref_base_rc,
                "solution_self_tests_passed": ref_self_ok,
                "solution_self_tests_exit_code": ref_self_rc,
                "hidden_passed": ref_ev["passed"],
                "cases_passed": ref_ev["cases_passed"],
                "cases_total": ref_ev["cases_total"],
                "by_category": ref_ev["by_category"],
                "blocker_count": ref_ev["blocker_count"],
                "rubric": ref_ev["rubric"],
            },
            "mutation_testing": mut_res,
        }
        if args.report_out:
            Path(args.report_out).parent.mkdir(parents=True, exist_ok=True)
            Path(args.report_out).write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        print(json.dumps(report, indent=2, ensure_ascii=False))
        if not overall:
            if not ref_self_ok:
                print("SELF TEST FAILURE:\n", ref_self_log, file=sys.stderr)
            raise SystemExit(1)

    if args.write_sums:
        n = write_sha256sums()
        print(f"Wrote SHA256SUMS with {n} entries.")


if __name__ == "__main__":
    main()
