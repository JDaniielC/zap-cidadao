"""Twilio WhatsApp webhook endpoint."""

import logging

from fastapi import APIRouter, Depends, Form, Response
from twilio.rest import Client
from twilio.twiml.messaging_response import MessagingResponse

from src.config import settings
from src.db import get_db
from src.whatsapp.handler import handle_message

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/whatsapp", tags=["WhatsApp"])

_twilio_client = None


def _get_twilio() -> Client | None:
    global _twilio_client
    if _twilio_client is None and settings.twilio_account_sid:
        _twilio_client = Client(settings.twilio_account_sid, settings.twilio_auth_token)
    return _twilio_client


@router.post("/webhook")
def webhook(
    Body: str = Form(""),
    From: str = Form(""),
    To: str = Form(""),
    db=Depends(get_db),
):
    """Receive incoming WhatsApp messages from Twilio and respond."""
    logger.info(f"WhatsApp message from {From}: {Body[:100]}")

    reply_text = handle_message(Body, db)

    # TwiML response (Twilio reads this directly)
    twiml = MessagingResponse()
    twiml.message(reply_text)

    return Response(content=str(twiml), media_type="application/xml")
