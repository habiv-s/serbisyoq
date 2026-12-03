import crypto from 'node:crypto';
import nodemailer from 'nodemailer';
import { pool } from '../config/db.js';

/**
 * Provider-agnostic SMS & Email (Gmail) Notification Service.
 * Automatically dispatches preset text and email messages when:
 *  1) A ticket is successfully created (TICKET_CREATED)
 *  2) A ticket is called to a counter (TICKET_CALLED)
 */
class NotificationService {
  constructor() {
    this.smsProvider = process.env.SMS_PROVIDER || 'simulated';
    this.smsWebhookUrl = process.env.SMS_WEBHOOK_URL || '';
    this.smtpHost = process.env.SMTP_HOST || '';
    this.smtpPort = Number(process.env.SMTP_PORT || 587);
    this.smtpUser = process.env.SMTP_USER || '';
    this.smtpPass = process.env.SMTP_PASS || '';
    this.smtpFrom = process.env.SMTP_FROM || 'SerbisyoQ PESO <noreply@serbisyoq.local>';
    this.transporter = this.smtpHost
      ? nodemailer.createTransport({
          host: this.smtpHost,
          port: this.smtpPort,
          secure: this.smtpPort === 465,
          auth: this.smtpUser ? { user: this.smtpUser, pass: this.smtpPass } : undefined,
        })
      : null;
  }

  normalizePhone(phone) {
    const digits = String(phone || '').replace(/[^\d+]/g, '');
    if (digits.startsWith('+639') && digits.length === 13) return digits;
    if (digits.startsWith('639') && digits.length === 12) return `+${digits}`;
    if (digits.startsWith('09') && digits.length === 11) return `+63${digits.slice(1)}`;
    return digits;
  }

  async _hasAlreadySent(ticketId, eventType, channel) {
    const res = await pool.query(
      `SELECT id FROM notification_logs
       WHERE ticket_id = $1 AND event_type = $2 AND channel = $3
       LIMIT 1`,
      [ticketId, eventType, channel]
    );
    return res.rowCount > 0;
  }

  async _dispatchSms({ ticketId, eventType, phoneNumber, messageBody }) {
    if (await this._hasAlreadySent(ticketId, eventType, 'SMS_NOTIFICATION')) return null;

    const normalizedPhone = this.normalizePhone(phoneNumber);
    let providerMessageId = `sms-sim-${crypto.randomUUID()}`;
    let deliveryStatus = 'SIMULATED';

    if (this.smsProvider === 'webhook' && this.smsWebhookUrl) {
      try {
        const resp = await fetch(this.smsWebhookUrl, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ to: normalizedPhone, message: messageBody, eventType, ticketId }),
        });
        if (!resp.ok) throw new Error(`SMS webhook responded with ${resp.status}`);
        const data = await resp.json().catch(() => ({}));
        providerMessageId = data.messageId || data.id || providerMessageId;
        deliveryStatus = 'SENT';
      } catch (err) {
        deliveryStatus = 'FAILED';
        console.error('[NotificationService] SMS webhook failed:', err.message);
      }
    } else {
      console.log(`[SMS SIMULATED] -> ${normalizedPhone} (${eventType}): ${messageBody}`);
    }

    const logRes = await pool.query(
      `INSERT INTO notification_logs
         (ticket_id, channel, event_type, recipient, message_body, provider_message_id, delivery_status)
       VALUES ($1, 'SMS_NOTIFICATION', $2, $3, $4, $5, $6)
       RETURNING *`,
      [ticketId, eventType, normalizedPhone, messageBody, providerMessageId, deliveryStatus]
    );
    return logRes.rows[0];
  }

  async _dispatchEmail({ ticketId, eventType, email, subject, messageBody }) {
    if (!email) return null;
    if (await this._hasAlreadySent(ticketId, eventType, 'EMAIL_NOTIFICATION')) return null;

    let providerMessageId = `email-sim-${crypto.randomUUID()}`;
    let deliveryStatus = 'SIMULATED';

    if (this.transporter) {
      try {
        const info = await this.transporter.sendMail({
          from: this.smtpFrom,
          to: email,
          subject,
          text: messageBody,
        });
        providerMessageId = info.messageId || providerMessageId;
        deliveryStatus = 'SENT';
      } catch (err) {
        deliveryStatus = 'FAILED';
        console.error('[NotificationService] Email SMTP failed:', err.message);
      }
    } else {
      console.log(`[EMAIL SIMULATED] -> ${email} (${eventType}) [${subject}]: ${messageBody}`);
    }

    const logRes = await pool.query(
      `INSERT INTO notification_logs
         (ticket_id, channel, event_type, recipient, message_body, provider_message_id, delivery_status)
       VALUES ($1, 'EMAIL_NOTIFICATION', $2, $3, $4, $5, $6)
       RETURNING *`,
      [ticketId, eventType, email, `${subject} — ${messageBody}`, providerMessageId, deliveryStatus]
    );
    return logRes.rows[0];
  }

  async notifyTicketCreated(ticket, category) {
    const formattedNum = String(ticket.queue_number).replace('-', ' ');
    const processingLabel = category?.processing_time_label || 'standard processing time';
    const docs = Array.isArray(category?.required_docs)
      ? category.required_docs.slice(0, 4).join(', ')
      : '';

    const messageBody =
      `SerbisyoQ PESO: Hello ${ticket.applicant_name}, your queue ticket ${formattedNum} ` +
      `for ${category?.name || 'PESO Service'} (Est. processing: ${processingLabel}) is confirmed.` +
      (docs ? ` Please prepare: ${docs}.` : '');

    const [smsLog, emailLog] = await Promise.all([
      this._dispatchSms({
        ticketId: ticket.id,
        eventType: 'TICKET_CREATED',
        phoneNumber: ticket.phone_number,
        messageBody,
      }),
      this._dispatchEmail({
        ticketId: ticket.id,
        eventType: 'TICKET_CREATED',
        email: ticket.email,
        subject: `SerbisyoQ Ticket Confirmation: ${formattedNum}`,
        messageBody,
      }),
    ]);

    return [smsLog, emailLog].filter(Boolean);
  }

  async notifyTicketCalled(ticket, counter, category) {
    const formattedNum = String(ticket.queue_number).replace('-', ' ');
    const docs = Array.isArray(category?.required_docs)
      ? category.required_docs.slice(0, 4).join(', ')
      : '';

    const messageBody =
      `SerbisyoQ PESO: Queue ${formattedNum} is NOW CALLED! ` +
      `Please proceed immediately to ${counter.label}.` +
      (docs ? ` Bring: ${docs}.` : '');

    const [smsLog, emailLog] = await Promise.all([
      this._dispatchSms({
        ticketId: ticket.id,
        eventType: 'TICKET_CALLED',
        phoneNumber: ticket.phone_number,
        messageBody,
      }),
      this._dispatchEmail({
        ticketId: ticket.id,
        eventType: 'TICKET_CALLED',
        email: ticket.email,
        subject: `SerbisyoQ Turn Alert: ${formattedNum} — Proceed to ${counter.label}`,
        messageBody,
      }),
    ]);

    return [smsLog, emailLog].filter(Boolean);
  }

  async logSocketPopup(ticketId, queueNumber, counterLabel) {
    await pool.query(
      `INSERT INTO notification_logs
         (ticket_id, channel, event_type, recipient, message_body, delivery_status)
       VALUES ($1, 'SOCKET_POPUP', 'TICKET_CALLED', $2, $3, 'SENT')`,
      [
        ticketId,
        `ticket:${queueNumber}`,
        `It is your turn! Please proceed to ${counterLabel}.`,
      ]
    );
  }
}

export const notificationService = new NotificationService();
