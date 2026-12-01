import hmac
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import PlainTextResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import Company, ConsentRecord, SearchJob, SuppressionEntry
from app.db.session import get_db

router = APIRouter(prefix="/webhooks", tags=["webhooks"])


@router.post("/telegram")
async def telegram_bot_webhook(
    request: Request,
    x_telegram_bot_api_secret_token: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> dict:
    """Official Telegram Bot API webhook for application status & task notifications."""
    settings = get_settings()
    if settings.telegram_webhook_secret:
        if not x_telegram_bot_api_secret_token or not hmac.compare_digest(
            x_telegram_bot_api_secret_token, settings.telegram_webhook_secret
        ):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid Telegram secret token")

    update = await request.json()
    message = update.get("message") or {}
    text = str(message.get("text") or "").strip()

    if text.startswith("/status"):
        companies = db.scalar(select(func.count()).select_from(Company).where(Company.merged_into_id.is_(None))) or 0
        running_jobs = db.scalar(select(func.count()).select_from(SearchJob).where(SearchJob.status == "running")) or 0
        return {
            "method": "sendMessage",
            "chat_id": (message.get("chat") or {}).get("id"),
            "text": f"LeadForge Status: {companies} unique companies, {running_jobs} active scan jobs.",
        }
    return {"ok": True}


@router.get("/whatsapp")
def whatsapp_verify(
    hub_mode: str | None = Query(default=None, alias="hub.mode"),
    hub_verify_token: str | None = Query(default=None, alias="hub.verify_token"),
    hub_challenge: str | None = Query(default=None, alias="hub.challenge"),
):
    """Official WhatsApp Business Cloud API webhook verification handshake."""
    settings = get_settings()
    expected = settings.whatsapp_verify_token
    if hub_mode == "subscribe" and expected and hub_verify_token and hmac.compare_digest(hub_verify_token, expected):
        return PlainTextResponse(content=hub_challenge or "")
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Verification failed")


@router.post("/whatsapp")
async def whatsapp_webhook(request: Request, db: Session = Depends(get_db)) -> dict:
    """Official WhatsApp Cloud API incoming event handler enforcing opt-in / opt-out consent."""
    body = await request.json()
    for entry in body.get("entry") or []:
        for change in entry.get("changes") or []:
            value = change.get("value") or {}
            for msg in value.get("messages") or []:
                sender = str(msg.get("from") or "").strip()
                text_body = ((msg.get("text") or {}).get("body") or "").strip().lower()
                if not sender:
                    continue
                if text_body in {"stop", "unsubscribe", "optout", "opt-out"}:
                    db.add(
                        ConsentRecord(
                            channel="whatsapp",
                            identifier=sender,
                            consent_status="opted_out",
                            source="whatsapp_webhook",
                        )
                    )
                    exists = db.scalar(
                        select(SuppressionEntry).where(
                            SuppressionEntry.channel == "whatsapp",
                            SuppressionEntry.value_normalized == sender,
                        )
                    )
                    if not exists:
                        db.add(
                            SuppressionEntry(
                                channel="whatsapp",
                                value_normalized=sender,
                                reason="User opted out via WhatsApp message",
                            )
                        )
                elif text_body in {"start", "subscribe", "optin"}:
                    db.add(
                        ConsentRecord(
                            channel="whatsapp",
                            identifier=sender,
                            consent_status="opted_in",
                            source="whatsapp_webhook",
                        )
                    )
    db.commit()
    return {"status": "received"}


@router.post("/viber")
async def viber_webhook(request: Request, db: Session = Depends(get_db)) -> dict:
    """Official Viber Bot API webhook tracking explicit user subscribe/unsubscribe consent."""
    body = await request.json()
    event = body.get("event")
    user_id = str((body.get("user") or {}).get("id") or body.get("user_id") or "").strip()
    if user_id and event in {"subscribed", "unsubscribed"}:
        consent = "opted_in" if event == "subscribed" else "opted_out"
        db.add(ConsentRecord(channel="viber", identifier=user_id, consent_status=consent, source="viber_webhook"))
        if event == "unsubscribed":
            exists = db.scalar(
                select(SuppressionEntry).where(
                    SuppressionEntry.channel == "viber",
                    SuppressionEntry.value_normalized == user_id,
                )
            )
            if not exists:
                db.add(
                    SuppressionEntry(
                        channel="viber",
                        value_normalized=user_id,
                        reason="Unsubscribed via Viber Bot API",
                    )
                )
        db.commit()
    return {"status": "ok"}
