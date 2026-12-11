from fastapi import APIRouter, Depends, Response

from core.access import allow
from core.db import transaction
from domain.rechecks import RecheckClaim, claim, detail

router = APIRouter(prefix="/soaks", tags=["Hoop recheck dispatch"])


@router.get("/{ref}/recheck")
def recheck_detail(ref: str, _user=Depends(allow())):
    with transaction() as conn:
        return detail(conn, ref)


@router.post("/{ref}/recheck")
def claim_recheck(
    ref: str,
    form: RecheckClaim,
    response: Response,
    user=Depends(allow("admin", "operator")),
):
    with transaction() as conn:
        result, created = claim(conn, ref, form, user["username"])
        if created:
            response.status_code = 201
        return result
