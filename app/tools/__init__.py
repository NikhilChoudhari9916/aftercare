from app.tools.diet_tools import READ_CONDITION_DIET, READ_DIET_GUIDANCE
from app.tools.label_tools import LOOKUP_RXNORM, READ_LABEL_PURPOSES, SEARCH_FDA_LABEL
from app.tools.paper_medicines import READ_ORIGINAL_MEDICINE_ENTRIES
from app.tools.profile_tools import GET_CONFIRMED_MEDICINES, GET_SCHEDULE, SEARCH_PATIENT_DOCUMENT
from app.tools.registry import ToolContext, ToolError, ToolRegistry

__all__ = ["ToolContext", "ToolError", "ToolRegistry", "default_registry"]


def default_registry() -> ToolRegistry:
    """Every tool there is. Each agent is given only the ones it needs, with `only`."""
    return ToolRegistry(
        [
            GET_CONFIRMED_MEDICINES,
            GET_SCHEDULE,
            SEARCH_PATIENT_DOCUMENT,
            READ_ORIGINAL_MEDICINE_ENTRIES,
            SEARCH_FDA_LABEL,
            READ_LABEL_PURPOSES,
            LOOKUP_RXNORM,
            READ_DIET_GUIDANCE,
            READ_CONDITION_DIET,
        ]
    )
