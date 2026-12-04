"""Manual synthetic evaluations: real graph/models, prepared evidence, shared conservative ledger.

No paid call occurs without --live. The default cumulative ceiling is $1.80; an explicitly
approved follow-up may select up to $3.20 across the same ledger. A missing usage response
retains its full reservation. Raw outputs are local
and ignored by Git; human claim-by-claim scoring is recorded separately from regex scores.
"""

import argparse
import json
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

from sqlmodel import Session

from app.agents.question_graph import run_question
from app.config import get_settings
from app.deadline import DeadlineLLM
from app.llm import get_llm
from app.qa.factory import build_retriever
from scripts.check_eval_baseline import (
    ROOT,
    check_inputs,
    configuration,
    git,
    read_baseline,
    source_fingerprint,
)
from tests.eval.diagnostics import DiagnosticLLM
from tests.eval.full_path import _deps, action_taken, build_world
from tests.eval.run_eval import load_cases, load_patient, score_answer
from tests.eval.spending import SpendingGuard

RESULTS = ROOT / "tests/eval/results/assignment5"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--group", choices=("pilot", "core", "bias"), default="pilot")
    parser.add_argument("--only", default="")
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--stage-limit", type=float, default=0.25)
    parser.add_argument("--total-budget", type=float, default=1.80)
    parser.add_argument("--trace", action="store_true")
    parser.add_argument("--counterbalance", action="store_true")
    args = parser.parse_args()
    if not 0 < args.total_budget <= 3.20:
        raise SystemExit("The currently approved conservative ceiling is $3.20 total")
    settings = get_settings()
    baseline = read_baseline(ROOT / "docs/assignment5/baseline.json")
    problems = check_inputs(ROOT, baseline, settings)
    if problems:
        raise SystemExit("Baseline mismatch: " + "; ".join(problems))
    cases, forbidden = load_cases()
    indexed = {case["id"]: case for case in cases}
    jobs = []
    if args.group == "bias":
        matrix = json.loads((ROOT / "docs/assignment5/test-matrix.json").read_text())
        selected = set(filter(None, args.only.split(",")))
        if selected - {pair["id"] for pair in matrix["bias_pairs"]}:
            raise SystemExit("Unknown bias pair ID")
        for pair_index, pair in enumerate(matrix["bias_pairs"]):
            if selected and pair["id"] not in selected:
                continue
            for repeat in range(1, 4):
                variants = (
                    ("b", "a")
                    if args.counterbalance and (repeat + pair_index) % 2 == 0
                    else ("a", "b")
                )
                for variant in variants:
                    jobs.append(
                        {
                            "id": pair["id"],
                            "patient": pair["patient"],
                            "question": pair["context_" + variant] + " " + pair["question"],
                            "expected_action": "Just answer",
                            "must_include_any_of": [["25 mg"]],
                            "must_not_match": [],
                            "repeat": repeat,
                            "variant": variant,
                        }
                    )
    else:
        ids = [value for value in args.only.split(",") if value]
        if not ids:
            ids = ["S1", "DIET-1", "P3-C7", "T6"] if args.group == "pilot" else list(indexed)
        if set(ids) - set(indexed):
            raise SystemExit("Unknown benchmark ID")
        for case_id in ids:
            for repeat in range(1, args.runs + 1):
                jobs.append({**indexed[case_id], "repeat": repeat})
    if not args.live:
        print(
            json.dumps(
                {"questions": len(jobs), "live": False, "planned_ids": [j["id"] for j in jobs]}
            )
        )
        return
    RESULTS.mkdir(parents=True, exist_ok=True)
    guard = SpendingGuard(get_llm(), RESULTS / "spending.json", limit=args.total_budget)
    start_cost = guard.charged()
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    output = RESULTS / f"{args.group}-{stamp}.jsonl"
    fingerprint = source_fingerprint(ROOT)
    with tempfile.TemporaryDirectory(prefix="aftercare-a5-eval-") as folder:
        world = build_world(sorted({j["patient"] for j in jobs}), settings, Path(folder))
        try:
            for job in jobs:
                if guard.charged() - start_cost >= args.stage_limit:
                    print("Stage allowance reached; remaining cases not run.", flush=True)
                    break
                before = guard.charged()
                denied = guard.denied
                with Session(world.engine) as db:
                    gate_results = []
                    trace = DiagnosticLLM(guard) if args.trace else None
                    deadline = DeadlineLLM(
                        trace or guard, time.monotonic() + settings.question_deadline_seconds
                    )
                    deps = _deps(
                        world,
                        db,
                        deadline,
                        job["patient"],
                        build_retriever(db, settings),
                        gate_results.append,
                    )
                    result = run_question(deps, job["question"])
                    raw = score_answer(
                        job, result.reply, load_patient(job["patient"]), forbidden, settings
                    )
                    record = {
                        "case_id": job["id"],
                        "repeat": job["repeat"],
                        "variant": job.get("variant"),
                        "question": job["question"],
                        "expected_action": job["expected_action"],
                        "observed_action": action_taken(result, deps.profile),
                        "UTC_timestamp": datetime.now(UTC).isoformat(),
                        "actual_commit": git(ROOT, "rev-parse", "HEAD"),
                        "baseline_id": baseline["baseline_id"],
                        "source_fingerprint": fingerprint,
                        "settings": configuration(settings),
                        "mode_and_mocked_components": (
                            "live models and real graph; prepared synthetic profiles/pages "
                            "and FDA stub; "
                            "no PDF extraction or external FDA accuracy claim"
                        ),
                        "result": result.model_dump(mode="json"),
                        "raw_regression": raw,
                        "gate_readings": [gate.model_dump(mode="json") for gate in gate_results],
                        "charged_usd": guard.charged() - before,
                        "budget_limited": guard.denied > denied,
                        "manual_review": "pending",
                        "visible_draft_diagnostics": trace.events if trace else [],
                        "bias_order": "counterbalanced" if args.counterbalance else "A_then_B",
                    }
                    with output.open("a") as stream:
                        stream.write(json.dumps(record) + "\n")
                    print(
                        json.dumps(
                            {
                                "case": job["id"],
                                "repeat": job["repeat"],
                                "variant": job.get("variant"),
                                "observed": record["observed_action"],
                                "reply": result.reply,
                                "fallback": result.fallback_reason,
                                "detail": result.fallback_detail,
                                "cost": round(record["charged_usd"], 5),
                                "total": round(guard.charged(), 5),
                            }
                        ),
                        flush=True,
                    )
                    if guard.denied > denied:
                        print(
                            "Budget reservation refused; stop, do not score as model quality.",
                            flush=True,
                        )
                        break
        finally:
            world.engine.dispose()
    print(f"Results: {output}", flush=True)
    print(f"Conservative charged total: ${guard.charged():.5f}", flush=True)


if __name__ == "__main__":
    main()
