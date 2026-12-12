"""What the model was shown that it may cite, and what may justify a number or a time.

Tools return passages and labels. This keeps them by ID (D1, L1, ...) so the validators can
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


class SourceBook:
    def __init__(self) -> None:
        self.texts: dict[str, str] = {}  # id -> the words, for validate_answer(retrieved=...)
        self.meta: dict[str, dict[str, Any]] = {}  # id -> where it came from, for the UI
        self.evidence: list[str] = []  # other text that may justify a time, such as the schedule
        self._label_ids: dict[str, str] = {}
        self.paper_search_completed = False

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

        if name == "get_schedule" and data.get("summary"):
            # Code wrote every word, so the schedule is a source an answer may cite (ADR-0076).
            self.texts[SCHEDULE_SOURCE_ID] = data["summary"]
            self.meta[SCHEDULE_SOURCE_ID] = {"kind": SCHEDULE, "page": None}
        if name in ("get_schedule", "lookup_rxnorm"):
            self.evidence.append(json.dumps(data))
        return result
