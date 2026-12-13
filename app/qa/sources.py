"""What the model was shown that it may cite, and what may justify a number or a time.

Tools return passages, labels and general diet guidance. This keeps them by ID (D1, L1, G1, ...)
so the validators can
check that every cited ID was really retrieved and that a dose, time or name in the answer is
backed by something. It also remembers where each source came from, for the citation tags.
"""

import json
from typing import Any

PAPERS = "paper"
LABEL = "label"
# The patient's own schedule, built by code (ADR-0076): cited as "From your schedule".
SCHEDULE = "schedule"
SCHEDULE_SOURCE_ID = "S1"
GUIDANCE = "guidance"  # general diet guidance and this patient's diet cautions (ADR-0073)
WEB = "web"  # an official health page's own diet sentences for the patient's condition


class SourceBook:
    def __init__(self) -> None:
        self.texts: dict[str, str] = {}  # id -> the words, for validate_answer(retrieved=...)
        self.meta: dict[str, dict[str, Any]] = {}  # id -> where it came from, for the UI
        self.evidence: list[str] = []  # other text that may justify a time, such as the schedule
        self._label_ids: dict[str, str] = {}
        self._guidance_ids: dict[str, str] = {}  # item or caution key -> G#
        self._web_ids: dict[str, str] = {}  # official page URL -> W#
        self.paper_search_completed = False

    def _guidance_id(self, key: str) -> str:
        found = self._guidance_ids.get(key)
        if found is None:
            found = f"G{len(self._guidance_ids) + 1}"
            self._guidance_ids[key] = found
        return found

    def guidance_id(self, item_id: str) -> str | None:
        """The G# a guidance food item was given, if the agent read it."""
        return self._guidance_ids.get(f"item:{item_id}")

    def add_tool_result(self, name: str, result: dict[str, Any]) -> dict[str, Any]:
        """Record a tool's result and return what to hand back to the model.

        A drug label comes back without an ID, so it is given one here (L1, L2, ...).
        """
        if not result.get("ok"):
            return result
        data = result.get("data", {})

        if name in ("search_patient_document", "read_original_medicine_entries"):
            self.paper_search_completed = True
            for passage in data.get("passages", []):
                self.texts[passage["id"]] = passage["text"]
                self.meta[passage["id"]] = {
                    "kind": PAPERS,
                    "original_document": passage.get("original_document") is True,
                    "page": passage["page"],
                    "section": passage["section"],
                }
            return result

        if name == "search_fda_label":
            if not data.get("found"):
                return result
            key = data["medicine"].casefold()
            label_id = self._label_ids.get(key)
            if label_id is None:
                label_id = f"L{len(self._label_ids) + 1}"
                self._label_ids[key] = label_id
                parts = [data.get(k) for k in ("purpose", "warnings", "boxed_warning")]
                self.texts[label_id] = " ".join(part for part in parts if part)
                self.meta[label_id] = {"kind": LABEL, "page": None, "medicine": data["medicine"]}
            return {**result, "data": {**data, "id": label_id}}

        if name == "read_label_purposes":
            labels = []
            for item in data.get("labels", []):
                if not (item.get("found") and item.get("purpose") and item.get("medicine")):
                    labels.append(item)
                    continue
                key = item["medicine"].casefold()
                label_id = self._label_ids.get(key)
                if label_id is None:
                    label_id = f"L{len(self._label_ids) + 1}"
                    self._label_ids[key] = label_id
                    # The purpose alone: these answers say what a medicine is generally for.
                    self.texts[label_id] = item["purpose"]
                    self.meta[label_id] = {
                        "kind": LABEL,
                        "page": None,
                        "medicine": item["medicine"],
                    }
                labels.append({**item, "id": label_id})
            return {**result, "data": {**data, "labels": labels}}

        if name == "read_condition_diet":
            # Each official page is one source, cited as [W#], with its title and link.
            pages = []
            for page in data.get("pages", []):
                wid = self._web_ids.setdefault(page["url"], f"W{len(self._web_ids) + 1}")
                self.texts[wid] = page["text"]
                self.meta[wid] = {
                    "kind": WEB,
                    "page": None,
                    "title": page["title"],
                    "url": page["url"],
                }
                pages.append({**page, "id": wid})
            return {**result, "data": {**data, "pages": pages}}

        if name == "get_schedule" and data.get("summary"):
            # Code wrote every word, so the schedule is a source an answer may cite (ADR-0076).
            self.texts[SCHEDULE_SOURCE_ID] = data["summary"]
            self.meta[SCHEDULE_SOURCE_ID] = {"kind": SCHEDULE, "page": None}

        if name == "read_diet_guidance":
            # Every food item and every caution gets its own ID, so each line of the answer can
            # cite exactly what backs it, and code can check the cautions (ADR-0073).
            items = []
            for item in data.get("items", []):
                gid = self._guidance_id(f"item:{item['id']}")
                # Said as the advice itself, so "Include beans …" can be checked against it.
                food = item["text"][:1].lower() + item["text"][1:]
                self.texts[gid] = (
                    f"General healthy-eating advice for adults: include {food} {item['why']}"
                )
                self.meta[gid] = {
                    "kind": GUIDANCE,
                    "page": None,
                    "item": item["id"],
                    "source": item["source_name"],
                }
                items.append({**item, "id": gid})
            cautions = []
            for caution in data.get("cautions", []):
                gid = self._guidance_id(f"caution:{caution['id']}")
                self.texts[gid] = caution["text"]
                self.meta[gid] = {
                    "kind": GUIDANCE,
                    "page": None,
                    "caution": caution["kind"],
                    "foods": list(caution["foods"]),
                    "words": list(caution.get("words", [])),
                    "source": "Your confirmed papers and medicine list",
                }
                foods = [self._guidance_id(f"item:{food}") for food in caution["foods"]]
                cautions.append({**caution, "id": gid, "foods": foods})
            return {**result, "data": {"items": items, "cautions": cautions}}

        if name in ("get_schedule", "lookup_rxnorm"):
            self.evidence.append(json.dumps(data))
        return result
