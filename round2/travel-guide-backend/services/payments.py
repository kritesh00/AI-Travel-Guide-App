"""Mock payment provider with a Stripe-shaped flow: checkout -> signed webhook -> activation."""
import hashlib
import hmac
import uuid
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.billing.models import Payment, Subscription


class BillingError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


def create_checkout(user, plan: str) -> Payment:
    if plan not in settings.PLANS:
        raise BillingError(f"Unknown plan. Choose one of: {', '.join(settings.PLANS)}.", 422)
    info = settings.PLANS[plan]
    with transaction.atomic():
        sub = Subscription.objects.create(user=user, plan=plan, status=Subscription.Status.PENDING)
        return Payment.objects.create(
            subscription=sub,
            amount=info["amount"],
            currency=info["currency"],
            provider_ref=f"mock_pay_{uuid.uuid4().hex[:16]}",
        )


def sign(raw_body: bytes) -> str:
    return hmac.new(settings.PAYMENT_WEBHOOK_SECRET.encode(), raw_body, hashlib.sha256).hexdigest()


def verify_signature(raw_body: bytes, header: str | None) -> bool:
    if not header:
        return False
    return hmac.compare_digest(sign(raw_body), header.removeprefix("sha256=").strip())


def handle_event(event: dict) -> str:
    """Process a provider webhook. Idempotent: repeated events do nothing."""
    event_type, ref = event.get("type"), event.get("provider_ref")
    with transaction.atomic():
        payment = (
            Payment.objects.select_for_update().select_related("subscription__user").filter(provider_ref=ref).first()
        )
        if payment is None:
            raise BillingError("Unknown payment.", 404)
        if payment.status != Payment.Status.PENDING:
            return "already_processed"

        sub, user = payment.subscription, payment.subscription.user
        if event_type == "payment.succeeded":
            now = timezone.now()
            payment.status = Payment.Status.SUCCEEDED
            sub.status = Subscription.Status.ACTIVE
            sub.started_at = now
            sub.expires_at = now + timedelta(days=settings.PLANS[sub.plan]["days"])
            user.subscription_status = "active"
            user.save(update_fields=["subscription_status"])
        elif event_type == "payment.failed":
            payment.status = Payment.Status.FAILED
            sub.status = Subscription.Status.CANCELLED
        else:
            raise BillingError("Unsupported event type.", 422)
        payment.save(update_fields=["status"])
        sub.save()
        return "processed"
