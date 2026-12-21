"""The webhook HTTP app Telegram posts updates to."""
import hmac
import logging
from typing import Optional

from fastapi import Body, FastAPI, Header, Response

from .handlers import handle_update

log = logging.getLogger(__name__)


def create_api(tg, state, start_job, secret, job_active=None):
    api = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @api.get("/")
    def health():
        return {"ok": True}

    @api.post("/")
    def receive(update: dict = Body(...), x_telegram_bot_api_secret_token: Optional[str] = Header(default=None)):
        if not x_telegram_bot_api_secret_token or not hmac.compare_digest(x_telegram_bot_api_secret_token, secret):
            return Response(status_code=403)
        try:
            handle_update(update, state, tg, start_job=start_job, job_active=job_active)
        except Exception:  # never 500: Telegram would re-send the same update again and again
            log.exception("update %s failed", update.get("update_id"))
        return {"ok": True}

    return api
