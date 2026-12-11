import time

from pydantic import BaseModel, ConfigDict, Field

from app.enrichment.cache import ExternalError
from app.enrichment.openfda import LabelText
from app.enrichment.rxnorm import RxNormResult
from app.tools.profile_tools import confirmed_profile
from app.tools.registry import Tool, ToolContext, ToolError


class MedicineInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    medicine: str = Field(
        min_length=1,
        max_length=80,
        description="A medicine's name, brand or generic, as the patient's papers write it",
    )


# --- search_fda_label ---


def _search_fda_label(context: ToolContext, arguments: MedicineInput) -> LabelText:
    if context.openfda is None:
        raise ToolError("The drug label service is not available.")
    asked = arguments.medicine.strip().casefold()
    for medicine in confirmed_profile(context).medicines:
        names = [medicine.name_as_written, *medicine.other_names]
        if asked in (name.casefold() for name in names):
            try:
                return context.openfda.get_label(names)
            except ExternalError as error:
                raise ToolError(str(error)) from error
    # Only the patient's confirmed medicines get a label lookup (CLAUDE.md section 2).
    raise ToolError("That is not one of the patient's confirmed medicines.")


SEARCH_FDA_LABEL = Tool(
    name="search_fda_label",
    description=(
        "What the official FDA drug label says a confirmed medicine is for and its warnings "
        "(including any boxed warning). It never returns dosage: doses come only from the "
        "patient's papers. Say 'The label says...'. Use it only to explain, never to add to or "
        "override the papers."
    ),
    input_model=MedicineInput,
    handler=_search_fda_label,
)


# --- read_label_purposes (ADR-0070) ---

MAX_LABEL_MEDICINES = 12


class MedicinesInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    medicines: list[str] = Field(
        min_length=1,
        max_length=MAX_LABEL_MEDICINES,
        description="The confirmed medicines to look up, each as the patient's papers write it",
    )


class LabelPurpose(BaseModel):
    medicine: str  # the profile's own name, never the model's words
    found: bool
    purpose: str | None = None  # the label's "indications and usage" text, never dosage
    note: str | None = None  # why there is no purpose, in plain words


class LabelPurposes(BaseModel):
    labels: list[LabelPurpose]


def _read_label_purposes(context: ToolContext, arguments: MedicinesInput) -> LabelPurposes:
    if context.openfda is None:
        raise ToolError("The drug label service is not available.")
    confirmed = confirmed_profile(context).medicines
    stop_at = time.monotonic() + context.label_lookup_seconds
    results: list[LabelPurpose] = []
    seen: set[str] = set()
    for number, asked in enumerate(arguments.medicines, start=1):
        wanted = asked.strip().casefold()
        medicine = next(
            (
                m
                for m in confirmed
                if wanted in (n.casefold() for n in (m.name_as_written, *m.other_names))
            ),
            None,
        )
        if medicine is None:
            # Only the patient's confirmed medicines get a label lookup (CLAUDE.md section 2).
            # The model's words are not repeated back: they could hold patient text.
            results.append(
                LabelPurpose(
                    medicine="",
                    found=False,
                    note=f"Item {number} is not one of the patient's confirmed medicines.",
                )
            )
            continue
        name = medicine.name_as_written
        if name in seen:
            continue
        seen.add(name)
        if time.monotonic() >= stop_at:  # a slow label service never holds the question
            results.append(
                LabelPurpose(medicine=name, found=False, note="Not looked up: no time was left.")
            )
            continue
        try:
            label = context.openfda.get_label([name, *medicine.other_names])
        except ExternalError:
            results.append(
                LabelPurpose(medicine=name, found=False, note="The label service did not answer.")
            )
            continue
        if label.found and label.purpose:
            results.append(LabelPurpose(medicine=name, found=True, purpose=label.purpose))
        else:
            results.append(
                LabelPurpose(medicine=name, found=False, note="No label purpose was found.")
            )
    return LabelPurposes(labels=results)


READ_LABEL_PURPOSES = Tool(
    name="read_label_purposes",
    description=(
        "What each confirmed medicine's official FDA drug label says it is generally used for "
        "(its 'indications and usage' part only; never dosage or warnings). One call can look up "
        "several medicines. Use it only when the patient asks what a medicine is for and their "
        "papers do not say. It is general information about the medicine, never the patient's "
        "own reason. Cite each label as [L#]."
    ),
    input_model=MedicinesInput,
    handler=_read_label_purposes,
)


# --- lookup_rxnorm ---


class NameInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=80, description="A brand or generic medicine name")


def _lookup_rxnorm(context: ToolContext, arguments: NameInput) -> RxNormResult:
    if context.rxnorm is None:
        raise ToolError("The medicine name service is not available.")
    # The model picks `name`, so without this check an injected instruction could send any text
    # to an outside service (security review F7). Only names from the confirmed papers go out.
    asked = arguments.name.strip().casefold()
    confirmed_names = {
        name.casefold()
        for medicine in confirmed_profile(context).medicines
        for name in (medicine.name_as_written, *medicine.other_names)
    }
    if asked not in confirmed_names:
        raise ToolError("That is not one of the patient's confirmed medicines.")
    try:
        return context.rxnorm.lookup(arguments.name)
    except ExternalError as error:
        raise ToolError(str(error)) from error


LOOKUP_RXNORM = Tool(
    name="lookup_rxnorm",
    description=(
        "Find the generic name and the brand names for one of the patient's confirmed medicines "
        "(for example Lasix and furosemide), using a name as the papers write it. Any other name "
        "is refused. It never suggests a product to buy."
    ),
    input_model=NameInput,
    handler=_lookup_rxnorm,
)
