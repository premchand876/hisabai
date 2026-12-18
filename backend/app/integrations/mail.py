"""Mail adapter. NO real email provider is configured yet.

Development/test adapter: logs the token and (only in development) the API
returns it so the flow can be tested end to end. In production the token is
never returned in a response and nothing is claimed to have been emailed —
wire a real provider here before launch.
"""
import logging
from app.core.config import settings

log = logging.getLogger("hisabai.mail")

def send_token_email(*, to: str, purpose: str, token: str) -> str | None:
    """Returns the token ONLY in development; None otherwise."""
    if settings.is_development:
        log.info("DEV MAIL (simulated) to=%s purpose=%s token=%s", to, purpose, token)
        return token
    log.warning("Mail provider not configured; %s email to %s NOT sent", purpose, to)
    return None
