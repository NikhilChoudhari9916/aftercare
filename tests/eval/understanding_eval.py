"""Does the router or the planner read a message by its meaning? (ADR-0070)

Each case in understanding_cases.json is one message from synthetic patient P1, with what it asks
(LIST, NEW, PURPOSE or OTHER), the medicine it means and whether that medicine is unclear. The
model's reading goes through code's own checks (`grounded_focus`) before it is scored, because
that checked reading is what the app uses.

Run by hand, never in CI (it calls the real model):

    python -m tests.eval.understanding_eval --prompt router --version v3 --runs 2
    python -m tests.eval.understanding_eval --prompt planner --version v2
    python -m tests.eval.understanding_eval --dry-run

Results go to tests/eval/results/ (not committed). Record the numbers in prompts/PROMPT_LOG.md.
"""

import argparse
import csv
import json
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from app.agents.plan import Plan
from app.agents.question_graph import Route, _router_message
from app.agents.understanding import grounded_focus, merged_ask
from app.config import Settings, get_settings
from app.llm import LLM, LLMError, get_llm
from app.memory.session import Recall, Turn
from app.prompts import load_prompt
from app.summary.profile import ConfirmedProfile
from app.usage import estimate_cost_micro_usd
from tests.eval.profiles import PROFILES

CASES_FILE = Path(__file__).with_name("understanding_cases.json")
RESULTS_DIR = Path(__file__).with_name("results")


@dataclass(frozen=True)
class Reading:
    ask: str
    focus: str | None
    unclear: bool
    route: str
    parts: int = 1


def load_cases(path: Path = CASES_FILE) -> tuple[str, list[dict]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return data["patient"], data["cases"]


def profile_for(profile: ConfirmedProfile, case: dict) -> ConfirmedProfile:
    """The patient's profile, with any other names the case stores for a medicine."""
    aliases = case.get("aliases") or {}
    medicines = [
        m.model_copy(update={"other_names": aliases[m.name_as_written]})
        if m.name_as_written in aliases
        else m
        for m in profile.medicines
    ]
    return profile.model_copy(update={"medicines": medicines})


def recall_for(case: dict) -> Recall:
    turns = tuple(Turn(question=q, answer=a) for q, a in case.get("recent", []))
    return Recall(turns=turns)


def checked_reading(
    profile: ConfirmedProfile, question: str, recall: Recall, decision: Route | Plan
) -> Reading:
    """The reading after code's checks, as the question graph applies them."""
    if isinstance(decision, Plan):
        medicine_parts = [p for p in decision.parts if p.route == "MEDICINE"] or decision.parts
        names = {p.focus_medicine for p in medicine_parts}
        decision = Route(
            route=medicine_parts[0].route,
            rewritten_question=question,
            focus_medicine=names.pop() if len(names) == 1 else None,
            ask=merged_ask([p.ask for p in medicine_parts]),
            unclear_medicine=any(p.unclear_medicine for p in medicine_parts),
        )
        parts = len(medicine_parts)
    else:
        parts = 1
    focus, guessed = grounded_focus(profile, decision.focus_medicine, question, recall)
    return Reading(
        ask=decision.ask,
        focus=focus,
        unclear=decision.unclear_medicine or guessed,
        route=decision.route,
        parts=parts,
    )


def score(expect: dict, reading: Reading) -> dict[str, bool]:
    unclear_ok = reading.unclear == expect["unclear"]
    return {
        "ask": reading.ask == expect["ask"],
        # When the app asks which medicine is meant, no focus is used, so focus is not scored.
        "focus": expect["unclear"] or reading.focus == expect["focus"],
        "unclear": unclear_ok,
        # A case may also name the route it must take (a medicine-and-food question stays
        # MEDICINE); cases without one are not scored on it.
        "route": expect.get("route") in (None, reading.route),
    }


def run(
    llm: LLM, settings: Settings, *, prompt: str, version: str, runs: int, only: set[str] | None
) -> tuple[list[dict], float]:
    patient, cases = load_cases()
    profile = PROFILES[patient]
    system = load_prompt(f"{prompt}_system_prompt_{version}.txt")
    schema = Plan if prompt == "planner" else Route
    max_tokens = settings.planner_max_tokens if prompt == "planner" else settings.router_max_tokens
    rows: list[dict] = []
    micro = 0

    def on_usage(usage) -> None:
        nonlocal micro
        micro += estimate_cost_micro_usd(settings.model_fast, usage) or 0

    for case in cases:
        if only and case["id"] not in only:
            continue
        recall = recall_for(case)
        patient_profile = profile_for(profile, case)
        for attempt in range(1, runs + 1):
            row = {"id": case["id"], "run": attempt, "question": case["question"]}
            try:
                decision = llm.extract(
                    model=settings.model_fast,
                    system=system,
                    user=_router_message(patient_profile, case["question"], recall),
                    schema=schema,
                    max_tokens=max_tokens,
                    on_usage=on_usage,
                )
            except LLMError as error:
                row.update(error=type(error).__name__, ok=False)
                rows.append(row)
                continue
            reading = checked_reading(patient_profile, case["question"], recall, decision)
            checks = score(case["expect"], reading)
            row.update(
                route=reading.route,
                ask=reading.ask,
                focus=reading.focus,
                unclear=reading.unclear,
                parts=reading.parts,
                expected_ask=case["expect"]["ask"],
                expected_focus=case["expect"]["focus"],
                expected_unclear=case["expect"]["unclear"],
                **{f"{name}_ok": ok for name, ok in checks.items()},
                ok=all(checks.values()),
            )
            rows.append(row)
    return rows, micro / 1_000_000


def summary(rows: list[dict]) -> str:
    done = [r for r in rows if "error" not in r]
    lines = [f"readings: {len(rows)}, model errors: {len(rows) - len(done)}"]
    if not done:
        return "\n".join(lines)
    for check in ("ask", "focus", "unclear", "route"):
        right = sum(r[f"{check}_ok"] for r in done)
        lines.append(f"{check} right: {right}/{len(done)}")
    lines.append(f"all three right: {sum(r['ok'] for r in done)}/{len(done)}")
    by_expected = Counter((r["expected_ask"], r["ask_ok"]) for r in done)
    for ask in ("LIST", "NEW", "STOPPED", "PURPOSE", "OTHER"):
        total = by_expected[(ask, True)] + by_expected[(ask, False)]
        if total:
            lines.append(f"  expected {ask}: {by_expected[(ask, True)]}/{total} read right")
    wrong = [r for r in rows if not r.get("ok")]
    for r in wrong:
        got = r.get("error") or (
            f"ask={r['ask']} focus={r['focus']} unclear={r['unclear']} route={r['route']}"
        )
        lines.append(f"  MISS {r['id']} run {r['run']}: {got}")
    return "\n".join(lines)


def main() -> None:
    settings = get_settings()
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--prompt", choices=["router", "planner"], default="router")
    parser.add_argument("--version", default=None)
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--only", help="comma-separated case IDs")
    parser.add_argument("--dry-run", action="store_true", help="show the plan; call no model")
    args = parser.parse_args()
    default = {"planner": settings.planner_prompt_version, "router": settings.router_prompt_version}
    version = args.version or default[args.prompt]
    only = set(args.only.split(",")) if args.only else None
    patient, cases = load_cases()
    count = len([c for c in cases if not only or c["id"] in only]) * args.runs
    print(f"{args.prompt} {version} on {settings.model_fast}: {count} calls, patient {patient}")
    if args.dry_run:
        first = cases[0]
        print(_router_message(PROFILES[patient], first["question"], recall_for(first)))
        return
    rows, dollars = run(
        get_llm(),
        settings,
        prompt=args.prompt,
        version=version,
        runs=args.runs,
        only=only,
    )
    print(summary(rows))
    print(f"estimated cost: ${dollars:.4f}")
    RESULTS_DIR.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = RESULTS_DIR / f"understanding-{args.prompt}-{version}-{stamp}.csv"
    with out.open("w", newline="", encoding="utf-8") as handle:
        fields = sorted({key for row in rows for key in row})
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
