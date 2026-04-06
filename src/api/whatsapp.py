"""Twilio WhatsApp webhook endpoint."""

import logging

from fastapi import APIRouter, Depends, Form, Response
from twilio.twiml.messaging_response import MessagingResponse

from src.db import get_db
from src.whatsapp.handler import handle_message
from src.whatsapp.session import get_redis

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/whatsapp", tags=["WhatsApp"])


@router.post("/webhook")
def webhook(
    Body: str = Form(""),
    From: str = Form(""),
    To: str = Form(""),
    db=Depends(get_db),
):
    """Receive incoming WhatsApp messages from Twilio and respond."""
    logger.info(f"WhatsApp message from {From}: {Body[:100]}")

    r = get_redis()
    reply_text = handle_message(Body, From, db, r)

    twiml = MessagingResponse()
    twiml.message(reply_text)

    return Response(content=str(twiml), media_type="application/xml")
