"""Notification adapters (Phase 7).

Default MESSAGE_PROVIDER=test: the send is SIMULATED — recorded with
simulated=true and a SIMULATED- provider reference, never claimed as real
delivery. Email/WhatsApp adapters are env-gated: without provider
credentials they fail clearly instead of faking a sent message.
"""
import logging
import uuid
from dataclasses import dataclass

from app.core.config import settings

log = logging.getLogger("hisabai.notifications")


@dataclass
class SendResult:
    ok: bool
    provider: str
    provider_message_id: str | None = None
    simulated: bool = False
    error: str | None = None


class TestAdapter:
    """Clearly-labelled simulated sender for local/dev/hackathon demo."""

    provider = "test"

    def send(self, *, channel: str, recipient: str | None,
             message_text: str, payload: dict) -> SendResult:
        ref = f"SIMULATED-{uuid.uuid4().hex[:16]}"
        log.info("SIMULATED notification channel=%s recipient=%s ref=%s",
                 channel, recipient, ref)
        return SendResult(ok=True, provider="test",
                          provider_message_id=ref, simulated=True)


class EmailAdapter:
    provider = "email"

    def send(self, *, channel: str, recipient: str | None,
             message_text: str, payload: dict) -> SendResult:
        if not settings.email_provider:
            return SendResult(
                ok=False, provider="email",
                error="Email provider is not configured "
                      "(set EMAIL_PROVIDER and its credentials). "
                      "Nothing was sent.")
        # A real SMTP/provider implementation plugs in here; until one is
        # wired and verified we refuse rather than claim delivery.
        return SendResult(
            ok=False, provider="email",
            error=f"Email provider '{settings.email_provider}' is named but "
                  "no verified sender is wired yet. Nothing was sent.")


class WhatsAppAdapter:
    provider = "whatsapp"

    def send(self, *, channel: str, recipient: str | None,
             message_text: str, payload: dict) -> SendResult:
        if not (settings.whatsapp_provider and settings.whatsapp_api_key
                and settings.whatsapp_phone_number_id):
            return SendResult(
                ok=False, provider="whatsapp",
                error="WhatsApp provider is not configured (set "
                      "WHATSAPP_PROVIDER, WHATSAPP_API_KEY and "
                      "WHATSAPP_PHONE_NUMBER_ID). Nothing was sent.")
        return SendResult(
            ok=False, provider="whatsapp",
            error="WhatsApp credentials are set but no verified sender is "
                  "wired yet. Nothing was sent.")


def get_adapter(channel: str):
    """Channel decides the adapter; MESSAGE_PROVIDER=test forces simulation
    for every channel so a demo can never accidentally claim real delivery."""
    if (settings.message_provider or "test").lower() == "test":
        return TestAdapter()
    if channel == "email":
        return EmailAdapter()
    if channel == "whatsapp":
        return WhatsAppAdapter()
    return TestAdapter()
