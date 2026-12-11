"""Pictures for the final notebook, drawn as plain SVG so no charting package is needed.

`show` displays one in Jupyter or Colab. Without IPython (the test run) it prints one line
instead, so the notebook still runs everywhere.
"""

from html import escape

SURFACE = "#ffffff"
INK = "#191919"
INK_SOFT = "#666666"
LINE = "#d6d6d6"
FILL = "#f4f4f4"
# Categorical slots 1-3 of the reference palette, in fixed order (blue, orange, aqua).
BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
SAFETY = "#ec4647"  # used only for the fixed safety steps, always with a label


def show(svg: str, title: str) -> None:
    try:
        from IPython.display import SVG, display
    except ImportError:
        print(f"[picture: {title}]")  # noqa: T201  (a notebook line without IPython)
        return
    display(SVG(svg))


def _svg(width: int, height: int, body: str, title: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" font-family="Helvetica, Arial, sans-serif" '
        f'role="img" aria-label="{escape(title)}">'
        f"<title>{escape(title)}</title>"
        f'<rect width="{width}" height="{height}" fill="{SURFACE}"/>{body}</svg>'
    )


def _text(x, y, words, *, size=13, color=INK, weight="normal", anchor="start") -> str:
    return (
        f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" font-weight="{weight}" '
        f'text-anchor="{anchor}">{escape(str(words))}</text>'
    )


def _box(x, y, w, h, label, note="", *, edge=LINE, fill=FILL, bold=True) -> str:
    parts = [
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" fill="{fill}" '
        f'stroke="{edge}" stroke-width="2"/>',
        _text(
            x + w / 2,
            y + (h / 2 if not note else h / 2 - 4),
            label,
            size=13,
            weight="bold" if bold else "normal",
            anchor="middle",
        ),
    ]
    if note:
        parts.append(
            _text(x + w / 2, y + h / 2 + 13, note, size=11, color=INK_SOFT, anchor="middle")
        )
    return "".join(parts)


def _arrow(x1, y1, x2, y2) -> str:
    return (
        f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{INK_SOFT}" stroke-width="2" '
        f'marker-end="url(#arrow)"/>'
    )


_ARROW_DEF = (
    '<defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" '
    f'markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" '
    f'fill="{INK_SOFT}"/></marker></defs>'
)

AGENT_COLORS = {"MEDICINE": BLUE, "SUMMARY": ORANGE, "SCHEDULE": AQUA}
AGENT_NAMES = {
    "MEDICINE": "Medication agent",
    "SUMMARY": "Summary agent",
    "SCHEDULE": "Schedule agent",
}


def question_flow(agent_tools: dict[str, tuple[str, ...]]) -> str:
    """Every question's path: fixed safety code around the agents, which only read."""
    title = "How one question flows through AfterCare"
    body = [_ARROW_DEF, _text(20, 30, title, size=17, weight="bold")]
    body.append(
        _text(
            20,
            50,
            "Red edge = fixed code the agents cannot call, skip or change. "
            "Coloured = an agent (read-only tools).",
            size=12,
            color=INK_SOFT,
        )
    )
    steps = [
        ("Safety gate", "rules + 3 classifier runs", SAFETY),
        ("Load context", "confirmed profile only", LINE),
        ("Router", "picks the agent", LINE),
    ]
    x = 20
    for label, note, edge in steps:
        body.append(_box(x, 80, 150, 56, label, note, edge=edge))
        if label != "Router":
            body.append(_arrow(x + 150, 108, x + 172, 108))
        x += 175
    # The three agents, stacked, each with its own tools.
    agent_x, top = x + 10, 66
    for index, (route, tools) in enumerate(agent_tools.items()):
        y = top + index * 92
        color = AGENT_COLORS.get(route, BLUE)
        body.append(_box(agent_x, y, 190, 34, AGENT_NAMES.get(route, route), edge=color))
        for line, tool in enumerate(tools):
            body.append(
                _text(agent_x + 8, y + 50 + line * 14, f"• {tool}", size=11, color=INK_SOFT)
            )
    for index in range(len(agent_tools)):
        body.append(_arrow(agent_x - 25, 108, agent_x, top + index * 92 + 17))
    # Fixed code after the agent, then the answer.
    after_x = agent_x + 250
    body.append(_box(after_x, 80, 150, 56, "Validators", "citations, doses, words", edge=SAFETY))
    for index in range(len(agent_tools)):
        body.append(_arrow(agent_x + 190, top + index * 92 + 17, after_x, 108))
    body.append(_box(after_x, 170, 150, 56, "Answer", "cited, or a safe reply"))
    body.append(_arrow(after_x + 75, 136, after_x + 75, 170))
    body.append(_text(after_x, 250, "Fails once: retry with", size=11, color=INK_SOFT))
    body.append(_text(after_x, 264, "the reason. Twice: the", size=11, color=INK_SOFT))
    body.append(_text(after_x, 278, "safe fallback reply.", size=11, color=INK_SOFT))
    body.append(_text(20, 170, "Possible emergency?", size=12, weight="bold", color=SAFETY))
    body.append(_text(20, 186, "The gate returns the fixed 911", size=12, color=INK_SOFT))
    body.append(_text(20, 201, "words at once: no agent, no", size=12, color=INK_SOFT))
    body.append(_text(20, 216, "model-written text.", size=12, color=INK_SOFT))
    body.append(_arrow(95, 136, 95, 156))
    return _svg(after_x + 170, 340, "".join(body), title)


def orchestrator() -> str:
    """How a message with several questions is split, checked, run and merged."""
    title = "The orchestrator: split, check, run each part, merge (switch off by default)"
    body = [_ARROW_DEF, _text(20, 30, title, size=17, weight="bold")]
    body.append(_box(20, 70, 170, 64, "One message", "two or three questions"))
    body.append(_arrow(190, 102, 215, 102))
    body.append(_box(215, 70, 170, 64, "Planner", "splits into 1-3 parts"))
    body.append(_arrow(385, 102, 410, 102))
    body.append(
        _box(410, 70, 190, 64, "Code checks the plan", "or falls back to the router", edge=SAFETY)
    )
    checks = [
        "no medicine added or lost",
        "no part of the question dropped",
        "an urgent question is never split",
    ]
    for line, check in enumerate(checks):
        body.append(_text(414, 156 + line * 15, f"✓ {check}", size=11, color=INK_SOFT))
    parts = [
        ("Part 1", BLUE, "medication agent"),
        ("Part 2", ORANGE, "schedule agent"),
        ("Part 3", AQUA, "summary agent"),
    ]
    for index, (label, color, note) in enumerate(parts):
        y = 40 + index * 64
        body.append(_box(650, y, 170, 50, label, note, edge=color))
        body.append(_arrow(600, 102, 650, y + 25))
        body.append(_arrow(820, y + 25, 860, 102))
    body.append(_text(650, 245, "Run at the same time, each through", size=11, color=INK_SOFT))
    body.append(_text(650, 259, "its own validators and fallback", size=11, color=INK_SOFT))
    body.append(_box(860, 70, 160, 64, "Code merges", "one reply", edge=SAFETY))
    rules = ["care-team line once, first", "911 in any part = only 911", "word limit per part"]
    for line, rule in enumerate(rules):
        body.append(_text(864, 156 + line * 15, f"• {rule}", size=11, color=INK_SOFT))
    return _svg(1040, 280, "".join(body), title)


def _lane(step: str) -> int:
    if step.startswith("part1:"):
        return 1
    if step.startswith("part2:"):
        return 2
    if step.startswith(("model:", "tool:")):
        return 3
    return 0


LANES = [
    ("Whole question", INK_SOFT),
    ("Part 1", BLUE),
    ("Part 2", ORANGE),
    ("Model and tool calls", AQUA),
]


def trace_lanes(steps: list[tuple[int, str, str, int]]) -> str:
    """One row per recorded step, in the order it started; its column says who ran it."""
    title = "What happened for the two-part question, step by step (from its trace)"
    row, top, lane_w, left = 19, 92, 175, 70
    height = top + row * len(steps) + 20
    body = [
        _text(20, 30, title, size=17, weight="bold"),
        _text(
            20,
            50,
            "Rows are trace steps in the order they started; " "the parts ran at the same time.",
            size=12,
            color=INK_SOFT,
        ),
    ]
    for index, (name, color) in enumerate(LANES):
        x = left + index * lane_w
        body.append(
            f'<rect x="{x}" y="{top - 22}" width="{lane_w - 8}" height="{row * len(steps) + 26}" '
            f'rx="8" fill="{FILL}"/>'
        )
        body.append(_text(x + 8, top - 6, name, size=12, weight="bold", color=color))
    for index, (seq, step, status, ms) in enumerate(steps):
        y = top + 12 + index * row
        lane = _lane(step)
        color = LANES[lane][1]
        x = left + lane * lane_w
        body.append(_text(left - 12, y + 4, seq, size=11, color=INK_SOFT, anchor="end"))
        label = step.split(":", 1)[1] if lane in (1, 2) else step
        body.append(
            f'<g><title>{escape(f"{seq}. {step}: {status}, {ms} ms")}</title>'
            f'<circle cx="{x + 12}" cy="{y}" r="5" fill="{color}" stroke="{SURFACE}" '
            f'stroke-width="2"/>{_text(x + 22, y + 4, label, size=11)}</g>'
        )
    return _svg(left + lane_w * len(LANES) + 20, height, "".join(body), title)


def result_bars(rows: list[tuple[str, int, int]]) -> str:
    """Share of cases with the right action, one bar per recorded run."""
    title = "Right action in the recorded live runs (real model)"
    left, top, bar_h, gap, width = 300, 70, 26, 18, 360
    body = [
        _text(20, 30, title, size=17, weight="bold"),
        _text(
            20,
            50,
            "Each case run once, so a one-case difference is not a measured gain. "
            "Read from docs/; not re-run here.",
            size=12,
            color=INK_SOFT,
        ),
    ]
    for index, (label, right, total) in enumerate(rows):
        y = top + index * (bar_h + gap)
        length = width * right / total
        body.append(_text(left - 12, y + 18, label, size=12, anchor="end"))
        body.append(
            f'<g><title>{escape(f"{label}: {right}/{total}")}</title>'
            f'<path d="M{left},{y} h{length - 4} a4,4 0 0 1 4,4 v{bar_h - 8} a4,4 0 0 1 -4,4 '
            f'h-{length - 4} z" fill="{BLUE}"/></g>'
        )
        body.append(
            _text(
                left + length + 8,
                y + 18,
                f"{right}/{total} ({right / total:.0%})",
                size=12,
                weight="bold",
            )
        )
    height = top + len(rows) * (bar_h + gap) + 10
    return _svg(left + width + 130, height, "".join(body), title)
