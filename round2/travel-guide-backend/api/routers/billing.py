import json

from django.conf import settings
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from starlette.concurrency import run_in_threadpool

from api.db import close_db
from api.deps import get_current_user
from api.schemas import CheckoutOut, CheckoutRequest, PlanOut, SubscriptionOut
from apps.users.models import User
from services import payments

router = APIRouter(tags=["Billing"])


@router.post("/subscription/checkout", response_model=CheckoutOut, status_code=201)
@close_db
def checkout(body: CheckoutRequest, user: User = Depends(get_current_user)):
    """Start a subscription purchase. With the mock provider, finish it by sending the signed payment webhook."""
    try:
        payment = payments.create_checkout(user, body.plan)
    except payments.BillingError as exc:
        raise HTTPException(exc.status_code, str(exc))
    return CheckoutOut(
        subscription_id=payment.subscription_id, payment_id=payment.id, provider_ref=payment.provider_ref,
        plan=body.plan, amount=payment.amount, currency=payment.currency, status=payment.status,
        note="Mock provider: send a signed payment.succeeded webhook with this provider_ref to activate.",
    )


@router.get("/subscription", response_model=SubscriptionOut)
@close_db
def my_subscription(user: User = Depends(get_current_user)):
    sub = user.active_subscription()
    return SubscriptionOut(
        is_active=sub is not None,
        plan=sub.plan if sub else None,
        expires_at=sub.expires_at if sub else None,
        available_plans=[PlanOut(id=k, **v) for k, v in settings.PLANS.items()],
    )


@close_db
def _process_event(event: dict) -> dict:
    try:
        return {"status": payments.handle_event(event)}
    except payments.BillingError as exc:
        raise HTTPException(exc.status_code, str(exc))


@router.post("/webhooks/payment", include_in_schema=True)
async def payment_webhook(request: Request, x_signature: str | None = Header(None)):
    """Called by the payment provider. Requires an HMAC-SHA256 hex signature of the raw body in X-Signature."""
    raw = await request.body()
    if not payments.verify_signature(raw, x_signature):
        raise HTTPException(401, "Invalid signature.")
    try:
        event = json.loads(raw)
    except ValueError:
        raise HTTPException(400, "Body must be JSON.")
    return await run_in_threadpool(_process_event, event)
