from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header, Query
from fastapi.responses import JSONResponse

from app.api.deps import (
    CorrelationIdDep,
    CurrentUserDep,
    DbSessionDep,
    PurchaseRepositoryDep,
    SettingsDep,
)
from app.application.use_cases import purchases as use_cases
from app.schemas.purchase import (
    Purchase,
    PurchaseCreate,
    PurchasePage,
    PurchasePageQuery,
)

router = APIRouter(tags=["Purchases"])


@router.get(
    "/v1/purchases", operation_id="listMyPurchases", response_model_exclude_unset=True
)
def list_my_purchases(
    query: Annotated[PurchasePageQuery, Query()],
    actor: CurrentUserDep,
    repo: PurchaseRepositoryDep,
) -> PurchasePage:
    return use_cases.list_my_purchases(actor, query, repo=repo)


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
