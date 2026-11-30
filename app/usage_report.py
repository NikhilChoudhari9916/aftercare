"""Prints what the model calls used and cost, from the usage table (ADR-0055).

    python -m app.usage_report

Counts and estimated dollars by day, purpose and model, plus a total. The dollar figures are
estimates from the price table in app/config.py; the token counts are the record.
"""

import sys

from sqlmodel import Session, select

from app.db import get_engine
from app.models import LLMUsage


def summarize(rows: list[LLMUsage]) -> dict[str, dict[str, dict]]:
    """Totals by 'day', 'purpose' and 'model': {key: {calls, input, output, micro_usd}}."""
    groups: dict[str, dict[str, dict]] = {"day": {}, "purpose": {}, "model": {}}
    for row in rows:
        keys = {
            "day": row.created_at.date().isoformat(),
            "purpose": row.purpose,
            "model": row.model,
        }
        for name, key in keys.items():
            total = groups[name].setdefault(
                key, {"calls": 0, "input": 0, "output": 0, "micro_usd": 0, "unpriced": 0}
            )
            total["calls"] += 1
            total["input"] += row.input_tokens
            total["output"] += row.output_tokens
            if row.cost_micro_usd is None:
                total["unpriced"] += 1
            else:
                total["micro_usd"] += row.cost_micro_usd
    return groups


def dollars(micro_usd: int) -> str:
    return f"${micro_usd / 1_000_000:,.4f}"


def render(rows: list[LLMUsage]) -> str:
    if not rows:
        return "No model calls recorded yet."
    lines = []
    for name, totals in summarize(rows).items():
        lines.append(f"By {name}:")
        for key in sorted(totals):
            t = totals[key]
            note = f"  ({t['unpriced']} call(s) with no listed price)" if t["unpriced"] else ""
            lines.append(
                f"  {key:<22} {t['calls']:>5} calls  {t['input']:>9} in  "
                f"{t['output']:>8} out  {dollars(t['micro_usd']):>10}{note}"
            )
    total = sum(r.cost_micro_usd or 0 for r in rows)
    lines.append(f"Total: {len(rows)} calls, estimated {dollars(total)}")
    return "\n".join(lines)


def main() -> None:
    with Session(get_engine()) as db:
        sys.stdout.write(render(list(db.exec(select(LLMUsage)).all())) + "\n")


if __name__ == "__main__":
    main()
