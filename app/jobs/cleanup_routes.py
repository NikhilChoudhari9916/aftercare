"""`DELETE /patients/{id}`: the patient's own "delete my data" (ADR-0031 rule 4, ADR-0062)."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from app.auth.dependencies import AppSettings, DbSession, require_access
from app.jobs.cleanup import DeletionResult, delete_patient_data
from app.models import PatientAccess, Role
from app.tracing import get_trace

router = APIRouter()

OwnerOnly = Annotated[PatientAccess, Depends(require_access(Role.OWNER))]


@router.delete("/patients/{patient_id}", response_model=DeletionResult)
def delete_my_data(
    patient_id: str,
    _access: OwnerOnly,
    db: DbSession,
    settings: AppSettings,
    confirm: str | None = None,
) -> DeletionResult:
    """Delete the patient's papers, answers, logs and search index. This cannot be undone.

    The role check runs first, so an aide gets 403 and a stranger 404 whatever `confirm` says.
    An aide's access ends with the patient's data: their next request is a 404.
    """
    if confirm != "true":
        raise HTTPException(
            status_code=400,
            detail=(
                "This permanently deletes all of this patient's papers and records and cannot "
                "be undone. To go ahead, repeat the request with ?confirm=true."
            ),
        )
    result = delete_patient_data(db, settings, patient_id)
    trace = get_trace()
    if trace is not None:
        trace.forget_patient = True  # this request's own trace must not be tied to them again
    return result
