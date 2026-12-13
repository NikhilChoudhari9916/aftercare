"""General healthy-eating guidance and the cautions that apply to one patient (ADR-0073).

The diet agent reads this through its read_diet_guidance tool, together with the patient's own
papers and the drug labels, and decides what to suggest. Code only supplies facts here:
- the sourced guidance list (data/diet_guidance.yaml), general advice for adults, never the
  patient's own instruction;
- the cautions that apply to this patient, worked out by code from their confirmed papers: a food
  or drink limit, a listed allergy, a special diet, or a confirmed medicine that some foods affect
  (potassium with lisinopril or potassium pills, vitamin K with warfarin, dairy with some
  antibiotics or thyroid medicine). Each caution names the foods it concerns and quotes the
  papers' own words; it never says what condition the patient has.

`diet_list_reply` is the code-written list, shown only when the diet agent's answer fails its
checks.
"""

import re
from functools import cache
from pathlib import Path

import yaml
from pydantic import BaseModel

from app.config import PROJECT_ROOT
from app.summary.profile import ConfirmedProfile

GUIDANCE_FILE = PROJECT_ROOT / "data" / "diet_guidance.yaml"

# Added by code under every diet answer: the guidance is general, and the papers come first.
DIET_NOTE = (
    "This is general healthy-eating guidance for adults, not from your papers. Your papers and "
    "your care team come first: ask them or a dietitian before changing what you eat."
)
PAPER_LIMITS_LEAD = "Your papers' own food and drink limits come first:"
# When the answer cites official pages for the condition in the papers (ADR-0079).
WEB_NOTE = (
    "The food advice comes from official health pages (linked) for the condition your papers "
    "list, not from your papers. Your papers and your care team come first: ask them or a "
    "dietitian before changing what you eat."
)
# The question the Recommendations page's "Dietary choices" asks for the patient (ADR-0073).
DIET_TOPIC_QUESTION = "What foods should I include in my diet?"
FALLBACK_LEAD = "Here is general healthy-eating guidance. It is not from your papers."
FALLBACK_INCLUDE = "Foods to include:"
FALLBACK_ASK_FIRST = "Ask your care team first:"

# How a caution's foods relate to it, said in its own passage: by caution ID ("<tag>_<kind>")
# first, else by kind.
FOOD_LEADS = {
    "potassium_medicine": "Foods high in potassium include:",
    "vitamin_k_medicine": "Foods with vitamin K include:",
    "dairy_medicine": "Dairy foods include:",
    "medicine": "Foods this concerns include:",
    "allergy": "Foods that may contain it include:",
    "paper_limit": "Foods this limit may affect include:",
    "special_diet": "It covers every food, including:",
}
# Allergy, paper-limit and special-diet cautions are hard rules: a food they concern is never
# suggested on its own. A medicine caution must be mentioned; the agent decides how.
HARD_CAUTIONS = frozenset({"allergy", "paper_limit", "special_diet"})


class GuidanceItem(BaseModel):
    id: str
    name: str
    text: str
    why: str
    source_name: str
    source_url: str


class Caution(BaseModel):
    id: str
    kind: str  # allergy, paper_limit, special_diet or medicine
    foods: list[str]  # the GuidanceItem ids it concerns
    text: str  # written by code; quotes the papers or names the confirmed medicines
    words: list[str] = []  # food or drink words it is about (allergy and paper limits)


class DietGuidance(BaseModel):
    """What read_diet_guidance returns: the general items and this patient's cautions."""

    items: list[GuidanceItem]
    cautions: list[Caution]


@cache
def _catalogue(path: Path = GUIDANCE_FILE) -> dict:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    sources = data["sources"]
    for item in data["items"]:
        if item["source"] not in sources:
            raise ValueError(f"diet item {item['id']} names an unknown source")
    return data


def _matches(words: list[str], text: str) -> bool:
    return any(re.search(rf"\b{word}", text, re.IGNORECASE) for word in words)


def _medicine_names(profile: ConfirmedProfile, words: list[str]) -> list[str]:
    """The patient's confirmed medicines (their own names) that any of these words names."""
    found = []
    for medicine in profile.medicines:
        names = " ".join([medicine.name_as_written, *medicine.other_names])
        if _matches([re.escape(word) for word in words], names):
            found.append(medicine.name_as_written)
    return found


def _special_diet(profile: ConfirmedProfile, data: dict) -> str | None:
    """The papers' own words for a special diet that covers every food, if there is one."""
    words = [re.escape(word) for word in data["special_diet"]]
    return next((limit.text for limit in profile.diet_limits if _matches(words, limit.text)), None)


def _rule_cautions(rule: dict, profile: ConfirmedProfile) -> list[tuple[str, str, list[str]]]:
    """(kind, text, words) for each way one rule applies to this patient. `words` name the
    foods or drinks it is about, so a line from another source that names them can be checked
    too (an official page's "eat fish twice a week" against a fish allergy)."""
    found: list[tuple[str, str, list[str]]] = []
    if rule.get("diet"):
        for limit in profile.diet_limits:
            if _matches(rule["diet"], limit.text):
                found.append(
                    (
                        "paper_limit",
                        f"Your papers include a food or drink limit: “{limit.text}” Ask your "
                        "care team or a dietitian whether these foods fit it.",
                        list(rule.get("food_words", [])),
                    )
                )
    if rule.get("allergy"):
        for allergy in profile.allergies:
            if _matches(rule["allergy"], allergy.text):
                found.append(
                    (
                        "allergy",
                        f"Your papers list an allergy: “{allergy.text}” Some of these foods may "
                        "contain it, so check with your care team first.",
                        list(rule["allergy"]),
                    )
                )
    if rule.get("medicines"):
        names = _medicine_names(profile, rule["medicines"])
        if names:
            reason = rule["medicine_reason"].format(names=" and ".join(names))
            found.append(("medicine", reason, []))
    return found


def build_guidance(profile: ConfirmedProfile, path: Path = GUIDANCE_FILE) -> DietGuidance:
    """The general items, and each caution that applies to this patient with the foods it
    concerns. Two rules that give the same caution (a kidney diet limits phosphorus and protein)
    become one caution covering both rules' foods."""
    data = _catalogue(path)
    sources = data["sources"]
    items = [
        GuidanceItem(
            id=item["id"],
            name=item["name"],
            text=item["text"],
            why=item["why"],
            source_name=sources[item["source"]]["name"],
            source_url=sources[item["source"]]["url"],
        )
        for item in data["items"]
    ]
    by_text: dict[str, Caution] = {}
    special = _special_diet(profile, data)
    if special:
        text = (
            f"Your papers give a special diet: “{special}” Follow it, and ask your care team "
            "before adding any food."
        )
        by_text[text] = Caution(
            id="special_diet", kind="special_diet", foods=[i.id for i in items], text=text
        )
    for rule in data["rules"]:
        foods = [item["id"] for item in data["items"] if rule["tag"] in item["tags"]]
        if not foods:
            continue
        for kind, text, words in _rule_cautions(rule, profile):
            caution = by_text.get(text)
            if caution is None:
                by_text[text] = Caution(
                    id=f"{rule['tag']}_{kind}", kind=kind, foods=foods, text=text, words=words
                )
            else:
                caution.foods.extend(food for food in foods if food not in caution.foods)
                caution.words.extend(word for word in words if word not in caution.words)
    cautions = list(by_text.values())
    names = {item.id: item.name for item in items}
    for caution in cautions:
        # The caution's own passage names its foods and how they relate to it, so a line about
        # them ("foods high in potassium, such as beans") can be checked against it alone.
        lead = FOOD_LEADS.get(caution.id, FOOD_LEADS[caution.kind])
        caution.text = f"{caution.text} {lead} {'; '.join(names[f] for f in caution.foods)}."
    return DietGuidance(items=items, cautions=cautions)


def diet_list_reply(profile: ConfirmedProfile) -> str:
    """The code-written list, shown only when the diet agent's answer failed its checks. A food
    any caution concerns goes under "Ask your care team first": one line per caution, naming its
    foods once, so one reason is never repeated food after food."""
    guidance = build_guidance(profile)
    concerned = {food for caution in guidance.cautions for food in caution.foods}
    names = {item.id: item.name for item in guidance.items}
    include = [f"- {item.text}" for item in guidance.items if item.id not in concerned]
    ask_first = []
    for caution in guidance.cautions:
        foods = [names[food] for food in caution.foods]
        listed = ", ".join(foods[:-1]) + f" and {foods[-1]}" if len(foods) > 1 else foods[0]
        reason = caution.text.split(FOOD_LEADS.get(caution.id, FOOD_LEADS[caution.kind]))[0].strip()
        ask_first.append(f"- {listed[0].upper()}{listed[1:]}. {reason}")
    parts = [FALLBACK_LEAD]
    if include:
        parts.append("\n".join([FALLBACK_INCLUDE, *include]))
    if ask_first:
        parts.append("\n".join([FALLBACK_ASK_FIRST, *ask_first]))
    return "\n\n".join(parts)


# A weighing instruction sits with the diet lines in the papers but is not food (ADR-0072).
WEIGHING = re.compile(r"\bweigh\b|\bdaily weights?\b", re.IGNORECASE)


def food_limits(profile: ConfirmedProfile) -> list[str]:
    """The papers' own food and drink limits, word for word, without weighing instructions."""
    return [limit.text for limit in profile.diet_limits if not WEIGHING.search(limit.text)]


def diet_footer(profile: ConfirmedProfile, *, official_pages: bool = False) -> str:
    """What code adds under every diet answer: the papers' own limits, word for word, then the
    note that says where the rest came from."""
    note = WEB_NOTE if official_pages else DIET_NOTE
    limits = " ".join(f"“{text}”" for text in food_limits(profile))
    if not limits:
        return note
    return f"{PAPER_LIMITS_LEAD} {limits}\n\n{note}"
