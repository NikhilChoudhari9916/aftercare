"""read_diet_guidance: the diet agent's general guidance and this patient's cautions (ADR-0073).

Read-only. The patient is fixed by the server; the cautions come from their confirmed papers only.
"""

from app.diet.guidance import DietGuidance, build_guidance
from app.tools.profile_tools import confirmed_profile
from app.tools.registry import NoInput, Tool, ToolContext


def _read_diet_guidance(context: ToolContext, _arguments: NoInput) -> DietGuidance:
    return build_guidance(confirmed_profile(context))


READ_DIET_GUIDANCE = Tool(
    name="read_diet_guidance",
    description=(
        "General healthy-eating guidance for adults from public sources (Dietary Guidelines for "
        "Americans, MyPlate, MedlinePlus), each food item with an ID to cite as [G#], and the "
        "cautions that apply to this patient, each with its own [G#]: a food or drink limit or "
        "an allergy in their papers, a special diet, or a confirmed medicine that some foods "
        "affect. Each caution lists the food items it concerns. None of this is from the "
        "patient's papers, except the words a caution quotes."
    ),
    input_model=NoInput,
    handler=_read_diet_guidance,
)
