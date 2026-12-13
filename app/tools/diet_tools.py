"""read_diet_guidance: the diet agent's general guidance and this patient's cautions (ADR-0073).

Read-only. The patient is fixed by the server; the cautions come from their confirmed papers only.
"""

from pydantic import BaseModel, ConfigDict, Field

from app.diet.condition_sources import ConditionDiet, read_condition_diet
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


class ConditionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    condition: str = Field(
        min_length=2,
        max_length=120,
        description="The condition exactly as the patient's papers write it, such as "
        "'COPD exacerbation'. Only these words are sent to the official health sites.",
    )


def _read_condition_diet(_context: ToolContext, arguments: ConditionInput) -> ConditionDiet:
    return read_condition_diet(arguments.condition)


READ_CONDITION_DIET = Tool(
    name="read_condition_diet",
    description=(
        "Official diet advice for one condition the patient's papers name (NIH's NHLBI and "
        "NIDDK pages, or MedlinePlus): each page's own sentences about food and drink, with its "
        "title and link, to cite as [W#]. Pass the condition in the papers' own words. Only "
        "those words leave the app."
    ),
    input_model=ConditionInput,
    handler=_read_condition_diet,
)
