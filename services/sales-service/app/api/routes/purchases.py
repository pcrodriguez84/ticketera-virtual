from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header, Query, Request
from fastapi.responses import JSONResponse

from app.api.deps import (
    CorrelationIdDep,
    CurrentUserDep,
    DbSessionDep,
    PurchaseRepositoryDep,
    SettingsDep,
)
from app.application.use_cases import purchases as use_cases
from app.core.errors import AppError
from app.schemas.purchase import Purchase, PurchaseCreate, PurchasePage

router = APIRouter(tags=["Purchases"])


@router.get(
    "/v1/purchases", response_model=PurchasePage, response_model_exclude_none=True
)
def list_purchases(
    request: Request,
    actor: CurrentUserDep,
    repo: PurchaseRepositoryDep,
    cursor: Annotated[str | None, Query(min_length=1, max_length=1024)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> JSONResponse:
    if set(request.query_params) - {"cursor", "limit"}:
        raise AppError(
            status_code=422, code="VALIDATION_ERROR", message="Unknown parameter"
        )
    page = use_cases.list_my_purchases(actor, repo=repo, cursor=cursor, limit=limit)
    return JSONResponse(
        content={
            "items": [
                p.model_dump(mode="json", by_alias=True, exclude_none=True)
                for p in page.items
            ],
            "nextCursor": page.next_cursor,
        }
    )


@router.post(
    "/v1/purchases",
    response_model=Purchase,
    response_model_exclude_none=True,
    status_code=201,
)
def create_purchase(
    payload: PurchaseCreate,
    idempotency_key: Annotated[
        str,
        Header(
            alias="Idempotency-Key",
            min_length=8,
            max_length=128,
        ),
    ],
    correlation_id: CorrelationIdDep,
    actor: CurrentUserDep,
    repo: PurchaseRepositoryDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> Purchase | JSONResponse:
    result = use_cases.create_purchase(
        payload,
        actor,
        idempotency_key=idempotency_key,
        correlation_id=correlation_id,
        payment_approved=settings.payment_simulation_approve,
        repo=repo,
        session=session,
    )
    if result.status_code == 201:
        return Purchase.model_validate(result.body)
    return JSONResponse(status_code=result.status_code, content=result.body)


@router.get(
    "/v1/purchases/{id}",
    response_model=Purchase,
    response_model_exclude_none=True,
)
def get_purchase(
    id: UUID,
    actor: CurrentUserDep,
    repo: PurchaseRepositoryDep,
) -> Purchase:
    return use_cases.get_purchase(id, actor, repo=repo)
