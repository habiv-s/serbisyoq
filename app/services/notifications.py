"""
Provider-agnostic SNS (SMS) & Email Notification Service (100% Python stdlib).

Automatically sends predefined text & email templates containing ticket info and
Carmona PESO Citizen's Charter documentary requirements:
  1) When a ticket is generated (TICKET_CREATED)
  2) When a ticket is called (TICKET_CALLED)
"""

from __future__ import annotations

import html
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


def _render_email_html(
    *,
    badge_text: str,
    badge_bg: str,
    badge_color: str,
    headline: str,
    greeting_name: str,
    intro_text: str,
    queue_number: str,
    highlight_label: str,
    highlight_value: str,
    details_rows: list[tuple[str, str]],
    docs: list[str],
    closing_note: str,
) -> str:
    """Render a mobile-friendly, inline-styled HTML email matching SerbisyoQ branding."""
    safe_name = html.escape(greeting_name)
    safe_headline = html.escape(headline)
    safe_intro = html.escape(intro_text)
    safe_queue = html.escape(queue_number)
    safe_hl_label = html.escape(highlight_label)
    safe_hl_value = html.escape(highlight_value)
    safe_badge = html.escape(badge_text)
    safe_closing = html.escape(closing_note)

    rows_html = "".join(
        f"""
        <tr>
          <td style="padding:8px 0;color:#64748b;font-size:13px;width:40%;vertical-align:top;border-bottom:1px solid #f1ece0;">
            {html.escape(label)}
          </td>
          <td style="padding:8px 0;color:#1e293b;font-size:14px;font-weight:600;vertical-align:top;border-bottom:1px solid #f1ece0;">
            {html.escape(value)}
          </td>
        </tr>
        """
        for label, value in details_rows
    )

    doc_items = docs or ["Any valid government-issued ID"]
    docs_html = "".join(
        f"""
        <tr>
          <td style="padding:6px 10px 6px 0;vertical-align:top;width:24px;">
            <span style="display:inline-block;width:20px;height:20px;line-height:20px;text-align:center;border-radius:999px;background:#761522;color:#ffffff;font-size:11px;font-weight:700;">
              {idx + 1}
            </span>
          </td>
          <td style="padding:6px 0;color:#1e293b;font-size:14px;line-height:1.45;">
            {html.escape(doc)}
          </td>
        </tr>
        """
        for idx, doc in enumerate(doc_items)
    )

    return f"""<!doctype html>
<html lang="en">
  <body style="margin:0;padding:0;background-color:#f4f1ea;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#1e293b;">
    <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color:#f4f1ea;padding:24px 12px;">
      <tr>
        <td align="center">
          <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:580px;background-color:#ffffff;border-radius:14px;overflow:hidden;border:1px solid #dfc98a;">
            <!-- Header -->
            <tr>
              <td style="background-color:#761522;padding:20px 24px;border-bottom:4px solid #c49a28;">
                <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
                  <tr>
                    <td style="width:44px;vertical-align:middle;">
                      <div style="width:38px;height:38px;line-height:38px;text-align:center;border-radius:10px;background-color:#c49a28;color:#5e101b;font-weight:800;font-size:16px;letter-spacing:0.5px;">
                        SQ
                      </div>
                    </td>
                    <td style="padding-left:12px;vertical-align:middle;">
                      <div style="color:#ffffff;font-size:18px;font-weight:700;line-height:1.2;">SerbisyoQ</div>
                      <div style="color:#f5c16c;font-size:12px;letter-spacing:0.3px;">Public Employment Service Office</div>
                    </td>
                  </tr>
                </table>
              </td>
            </tr>

            <!-- Body -->
            <tr>
              <td style="padding:26px 24px 20px 24px;">
                <div style="display:inline-block;padding:5px 12px;border-radius:999px;background-color:{badge_bg};color:{badge_color};font-size:12px;font-weight:700;letter-spacing:0.4px;text-transform:uppercase;">
                  {safe_badge}
                </div>
                <h1 style="margin:12px 0 8px 0;font-size:21px;line-height:1.3;color:#5e161e;">
                  {safe_headline}
                </h1>
                <p style="margin:0 0 18px 0;font-size:14px;line-height:1.6;color:#475569;">
                  Good day <strong>{safe_name}</strong>,<br />
                  {safe_intro}
                </p>

                <!-- Ticket Card -->
                <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color:#fdf6dc;border:1px solid #dfc98a;border-radius:12px;margin-bottom:20px;">
                  <tr>
                    <td style="padding:18px 20px;text-align:center;border-bottom:1px dashed #d8b96b;">
                      <div style="font-size:11px;font-weight:700;letter-spacing:1px;text-transform:uppercase;color:#755a55;">
                        Your Queue Ticket
                      </div>
                      <div style="font-size:34px;font-weight:800;letter-spacing:2px;color:#761522;margin:4px 0;">
                        {safe_queue}
                      </div>
                      <div style="font-size:13px;font-weight:600;color:#0d4a27;">
                        {safe_hl_label}: {safe_hl_value}
                      </div>
                    </td>
                  </tr>
                  <tr>
                    <td style="padding:12px 20px;">
                      <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
                        {rows_html}
                      </table>
                    </td>
                  </tr>
                </table>

                <!-- Required Documents -->
                <div style="background-color:#f8fafc;border:1px solid #e2e8f0;border-left:4px solid #0d4a27;border-radius:8px;padding:16px 18px;margin-bottom:18px;">
                  <div style="font-size:13px;font-weight:700;text-transform:uppercase;letter-spacing:0.5px;color:#0d4a27;margin-bottom:8px;">
                    Citizen's Charter Documentary Requirements
                  </div>
                  <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
                    {docs_html}
                  </table>
                </div>

                <p style="margin:0;font-size:13px;line-height:1.6;color:#475569;">
                  {safe_closing}
                </p>
              </td>
            </tr>

            <!-- Footer -->
            <tr>
              <td style="background-color:#fbf0c9;padding:16px 24px;border-top:1px solid #dfc98a;text-align:center;">
                <div style="font-size:12px;font-weight:700;color:#5e161e;">
                  Public Employment Service Office (PESO)
                </div>
                <div style="font-size:11px;color:#755a55;margin-top:3px;">
                  Automated SerbisyoQ Notification
                </div>
              </td>
            </tr>
          </table>
        </td>
      </tr>
    </table>
  </body>
</html>"""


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
        self,
        *,
        ticket_id: str,
        event_type: str,
        email: str,
        subject: str,
        message_body: str,
        html_body: str | None = None,
    ) -> dict | None:
        if not email:
            return None
        if self._already_sent(ticket_id, event_type, "EMAIL_NOTIFICATION"):
            return None

        provider_id = f"email-sim-{uuid.uuid4()}"
        status = "SIMULATED"

        if settings.email_webhook_url:
            try:
                payload = json.dumps(
                    {
                        "to": email,
                        "subject": subject,
                        "text": message_body,
                        "html": html_body or "",
                        "from_name": "SerbisyoQ PESO",
                        "secret": settings.email_webhook_secret,
                    }
                ).encode("utf-8")
                req = urllib.request.Request(
                    settings.email_webhook_url,
                    data=payload,
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=15) as resp:  # noqa: S310
                    if 200 <= resp.status < 300:
                        status = "SENT"
                        provider_id = f"email-hook-{uuid.uuid4()}"
                    else:
                        status = "FAILED"
                        print(f"[NotificationService] Email webhook HTTP {resp.status}")
            except Exception as exc:  # noqa: BLE001
                status = "FAILED"
                print(f"[NotificationService] Email webhook error: {exc}")
        elif settings.smtp_host:
            try:
                msg = EmailMessage()
                msg["From"] = settings.smtp_from
                msg["To"] = email
                msg["Subject"] = subject
                msg.set_content(message_body)
                if html_body:
                    msg.add_alternative(html_body, subtype="html")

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
            f"[SerbisyoQ PESO] Good day {ticket['applicant_name']}! "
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
            f"Thank you for registering with SerbisyoQ (Public Employment Service Office).\n\n"
            f"Ticket Number: {formatted_num}\n"
            f"Purpose / Service: {service_name}\n"
            f"{purpose_line}"
            f"Estimated Processing Time: {proc_label}\n\n"
            f"CITIZEN'S CHARTER DOCUMENTARY REQUIREMENTS:\n{docs_bulleted}\n\n"
            f"Please keep these documents ready before approaching your assigned counter.\n\n"
            f"— Public Employment Service Office (PESO)"
        )
        return sms_text, email_subject, email_text

    def build_created_email_html(self, ticket: dict, category: dict) -> str:
        formatted_num = display_queue_number(ticket["queue_number"])
        service_name = category.get("name") or "PESO Service"
        proc_label = category.get("processing_time_label") or "30 minutes"
        docs = _parse_docs(category.get("required_docs"))

        details_rows = [
            ("Service Acquired", service_name),
            ("Estimated Processing", proc_label),
        ]
        if ticket.get("purpose_notes"):
            details_rows.append(("Specified Details", str(ticket["purpose_notes"])))

        return _render_email_html(
            badge_text="Queue Ticket Confirmed",
            badge_bg="#e8f1ec",
            badge_color="#0d4a27",
            headline="Your Queue Ticket is Ready",
            greeting_name=ticket["applicant_name"],
            intro_text="Thank you for registering with SerbisyoQ. Here is the confirmation of the PESO service you acquired:",
            queue_number=formatted_num,
            highlight_label="Service",
            highlight_value=service_name,
            details_rows=details_rows,
            docs=docs,
            closing_note="Please keep these documents ready and wait for your queue number to be called on the monitor or via alert.",
        )

    def build_called_email_html(self, ticket: dict, counter: dict, category: dict) -> str:
        formatted_num = display_queue_number(ticket["queue_number"])
        service_name = category.get("name") or "PESO Service"
        docs = _parse_docs(category.get("required_docs"))

        return _render_email_html(
            badge_text="Now Calling",
            badge_bg="#761522",
            badge_color="#ffffff",
            headline="It Is Your Turn!",
            greeting_name=ticket["applicant_name"],
            intro_text="Your queue ticket is now being called. Please proceed immediately to your assigned counter.",
            queue_number=formatted_num,
            highlight_label="Proceed To",
            highlight_value=counter["label"],
            details_rows=[
                ("Assigned Counter", counter["label"]),
                ("Service", service_name),
            ],
            docs=docs,
            closing_note="Please bring the required documents listed above when approaching the counter.",
        )

    def notify_ticket_created(self, ticket: dict, category: dict) -> list[dict]:
        _sms_text, email_subject, email_text = self.build_created_templates(ticket, category)
        email_html = self.build_created_email_html(ticket, category)
        email_log = self._dispatch_email(
            ticket_id=ticket["id"],
            event_type="TICKET_CREATED",
            email=ticket.get("email", ""),
            subject=email_subject,
            message_body=email_text,
            html_body=email_html,
        )
        return [email_log] if email_log else []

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
            f"[SerbisyoQ PESO] IT IS YOUR TURN! Ticket {formatted_num} "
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
            f"— Public Employment Service Office (PESO)"
        )
        email_html = self.build_called_email_html(ticket, counter, category)

        email_log = self._dispatch_email(
            ticket_id=ticket["id"],
            event_type="TICKET_CALLED",
            email=ticket.get("email", ""),
            subject=email_subject,
            message_body=email_text,
            html_body=email_html,
        )
        return [email_log] if email_log else []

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
