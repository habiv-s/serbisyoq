"""
Provider-agnostic SNS (SMS) & Email Notification Service (100% Python stdlib).

Automatically sends predefined text & email templates containing ticket info and
Carmona PESO Citizen's Charter documentary requirements:
  1) When a ticket is generated (TICKET_CREATED)
  2) When a ticket is called (TICKET_CALLED)
"""

from __future__ import annotations

import json
import smtplib
import urllib.request
import uuid
from email.message import EmailMessage

from app.config import settings
from app.db import get_conn
from app.utils import display_queue_number, normalize_ph_phone, now_str


def _parse_docs(raw_docs) -> list[str]:
    if isinstance(raw_docs, list):
        return [str(x) for x in raw_docs]
    if isinstance(raw_docs, str) and raw_docs.strip():
        try:
            parsed = json.loads(raw_docs)
            if isinstance(parsed, list):
                return [str(x) for x in parsed]
        except json.JSONDecodeError:
            pass
    return []


class NotificationService:
    def _already_sent(self, ticket_id: str, event_type: str, channel: str) -> bool:
        with get_conn() as conn:
            row = conn.execute(
                """SELECT id FROM notification_logs
                   WHERE ticket_id = ? AND event_type = ? AND channel = ?
                   LIMIT 1""",
                (ticket_id, event_type, channel),
            ).fetchone()
            return row is not None

    def _log(
        self,
        *,
        ticket_id: str,
        channel: str,
        event_type: str,
        recipient: str,
        message_body: str,
        provider_message_id: str,
        delivery_status: str,
    ) -> dict:
        sent_at = now_str()
        with get_conn() as conn:
            cur = conn.execute(
                """INSERT INTO notification_logs
                       (ticket_id, channel, event_type, recipient, message_body,
                        provider_message_id, delivery_status, sent_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    ticket_id,
                    channel,
                    event_type,
                    recipient,
                    message_body,
                    provider_message_id,
                    delivery_status,
                    sent_at,
                ),
            )
            row = conn.execute(
                "SELECT * FROM notification_logs WHERE id = ?", (cur.lastrowid,)
            ).fetchone()
            return dict(row) if row else {}

    def _dispatch_sms(self, *, ticket_id: str, event_type: str, phone_number: str, message_body: str) -> dict | None:
        if self._already_sent(ticket_id, event_type, "SMS_NOTIFICATION"):
            return None

        normalized = normalize_ph_phone(phone_number)
        provider_id = f"sms-sim-{uuid.uuid4()}"
        status = "SIMULATED"

        if settings.sms_provider == "webhook" and settings.sms_webhook_url:
            try:
                payload = json.dumps(
                    {
                        "to": normalized,
                        "message": message_body,
                        "eventType": event_type,
                        "ticketId": ticket_id,
                    }
                ).encode("utf-8")
                req = urllib.request.Request(
                    settings.sms_webhook_url,
                    data=payload,
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=10) as resp:  # noqa: S310
                    if 200 <= resp.status < 300:
                        status = "SENT"
            except Exception as exc:  # noqa: BLE001
                status = "FAILED"
                print(f"[NotificationService] SMS webhook error: {exc}")
        else:
            print(f"[SNS/SMS SIMULATED] -> {normalized} ({event_type}):\n{message_body}")

        return self._log(
            ticket_id=ticket_id,
            channel="SMS_NOTIFICATION",
            event_type=event_type,
            recipient=normalized,
            message_body=message_body,
            provider_message_id=provider_id,
            delivery_status=status,
        )

    def _dispatch_email(
        self, *, ticket_id: str, event_type: str, email: str, subject: str, message_body: str
    ) -> dict | None:
        if not email:
            return None
        if self._already_sent(ticket_id, event_type, "EMAIL_NOTIFICATION"):
            return None

        provider_id = f"email-sim-{uuid.uuid4()}"
        status = "SIMULATED"

        if settings.smtp_host:
            try:
                msg = EmailMessage()
                msg["From"] = settings.smtp_from
                msg["To"] = email
                msg["Subject"] = subject
                msg.set_content(message_body)

                if settings.smtp_port == 465:
                    with smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
                        if settings.smtp_user:
                            smtp.login(settings.smtp_user, settings.smtp_pass)
                        smtp.send_message(msg)
                else:
                    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
                        smtp.ehlo()
                        smtp.starttls()
                        if settings.smtp_user:
                            smtp.login(settings.smtp_user, settings.smtp_pass)
                        smtp.send_message(msg)
                status = "SENT"
            except Exception as exc:  # noqa: BLE001
                status = "FAILED"
                print(f"[NotificationService] Email SMTP error: {exc}")
        else:
            print(f"[EMAIL SIMULATED] -> {email} ({event_type}) [{subject}]:\n{message_body}")

        return self._log(
            ticket_id=ticket_id,
            channel="EMAIL_NOTIFICATION",
            event_type=event_type,
            recipient=email,
            message_body=message_body,
            provider_message_id=provider_id,
            delivery_status=status,
        )

    def build_created_templates(self, ticket: dict, category: dict) -> tuple[str, str, str]:
        formatted_num = display_queue_number(ticket["queue_number"])
        service_name = category.get("name") or "PESO Service"
        proc_label = category.get("processing_time_label") or "30 minutes"
        docs = _parse_docs(category.get("required_docs"))
        docs_inline = "; ".join(docs[:4]) if docs else "Valid Government-Issued ID"
        docs_bulleted = (
            "\n".join(f"  {idx + 1}. {doc}" for idx, doc in enumerate(docs))
            if docs
            else "  1. Any valid government-issued ID"
        )

        sms_text = (
            f"[SerbisyoQ PESO Carmona] Good day {ticket['applicant_name']}! "
            f"Your Queue Ticket is {formatted_num} for \"{service_name}\" "
            f"(Est. time: {proc_label}). "
            f"Required Documents: {docs_inline}. "
            f"We will alert you once your ticket is called."
        )

        email_subject = f"SerbisyoQ Ticket Confirmation: {formatted_num} ({service_name})"
        purpose_line = (
            f"Specified Details: {ticket['purpose_notes']}\n"
            if ticket.get("purpose_notes")
            else ""
        )
        email_text = (
            f"Good day {ticket['applicant_name']},\n\n"
            f"Thank you for registering with SerbisyoQ (City PESO Carmona, Cavite).\n\n"
            f"Ticket Number: {formatted_num}\n"
            f"Purpose / Category: [{category.get('code', '')}] {service_name}\n"
            f"{purpose_line}"
            f"Estimated Processing Time: {proc_label}\n\n"
            f"CITIZEN'S CHARTER DOCUMENTARY REQUIREMENTS:\n{docs_bulleted}\n\n"
            f"Please keep these documents ready before approaching your assigned counter.\n\n"
            f"— Office of the City Public Employment Service Manager (PESO) Carmona"
        )
        return sms_text, email_subject, email_text

    def notify_ticket_created(self, ticket: dict, category: dict) -> list[dict]:
        sms_text, email_subject, email_text = self.build_created_templates(ticket, category)
        sms_log = self._dispatch_sms(
            ticket_id=ticket["id"],
            event_type="TICKET_CREATED",
            phone_number=ticket["phone_number"],
            message_body=sms_text,
        )
        email_log = self._dispatch_email(
            ticket_id=ticket["id"],
            event_type="TICKET_CREATED",
            email=ticket.get("email", ""),
            subject=email_subject,
            message_body=email_text,
        )
        return [x for x in (sms_log, email_log) if x]

    def notify_ticket_called(self, ticket: dict, counter: dict, category: dict) -> list[dict]:
        formatted_num = display_queue_number(ticket["queue_number"])
        docs = _parse_docs(category.get("required_docs"))
        docs_inline = "; ".join(docs[:3]) if docs else "Valid Government ID"
        docs_bulleted = (
            "\n".join(f"  {idx + 1}. {doc}" for idx, doc in enumerate(docs))
            if docs
            else "  1. Any valid government-issued ID"
        )

        sms_text = (
            f"[SerbisyoQ PESO Carmona] IT IS YOUR TURN! Ticket {formatted_num} "
            f"is now being called at {counter['label']}. Please proceed immediately "
            f"and bring: {docs_inline}."
        )
        email_subject = f"SerbisyoQ Turn Alert: {formatted_num} — Proceed to {counter['label']}"
        email_text = (
            f"Good day {ticket['applicant_name']},\n\n"
            f"Your ticket {formatted_num} ({category.get('name', 'PESO Service')}) is NOW BEING CALLED!\n"
            f"Assigned Counter: {counter['label']}\n\n"
            f"Please proceed immediately to {counter['label']} with your required documents:\n"
            f"{docs_bulleted}\n\n"
            f"— Office of the City Public Employment Service Manager (PESO) Carmona"
        )

        sms_log = self._dispatch_sms(
            ticket_id=ticket["id"],
            event_type="TICKET_CALLED",
            phone_number=ticket["phone_number"],
            message_body=sms_text,
        )
        email_log = self._dispatch_email(
            ticket_id=ticket["id"],
            event_type="TICKET_CALLED",
            email=ticket.get("email", ""),
            subject=email_subject,
            message_body=email_text,
        )
        return [x for x in (sms_log, email_log) if x]

    def log_popup(self, ticket_id: str, queue_number: str, counter_label: str) -> None:
        self._log(
            ticket_id=ticket_id,
            channel="SOCKET_POPUP",
            event_type="TICKET_CALLED",
            recipient=f"ticket:{queue_number}",
            message_body=f"It is your turn! Please proceed to {counter_label}.",
            provider_message_id=f"ws-{uuid.uuid4()}",
            delivery_status="SENT",
        )


notification_service = NotificationService()
