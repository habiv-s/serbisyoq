import { z } from 'zod';
import { pool } from '../config/db.js';
import { queueEngine } from '../services/queueEngine.js';
import { notificationService } from '../services/notificationService.js';
import {
  emitQueueCreated,
  emitTicketCalled,
  emitTicketStatusChanged,
} from '../services/socketService.js';

const createTicketSchema = z.object({
  categoryCode: z.string().min(1).max(5),
  applicantName: z.string().trim().min(2, 'Please enter your full name').max(150),
  applicantType: z.enum(['JOBSEEKER', 'EMPLOYER', 'STUDENT']).optional().default('JOBSEEKER'),
  phoneNumber: z
    .string()
    .regex(/^(\+639|639|09)\d{9}$/, 'Enter a valid Philippine mobile number (09xx or +639xx)'),
  email: z
    .string()
    .trim()
    .email('Enter a valid Gmail address')
    .refine((val) => val.toLowerCase().endsWith('@gmail.com'), {
      message: 'Please enter a valid @gmail.com address',
    }),
});

export async function listCategories(_req, res, next) {
  try {
    const result = await pool.query(
      `SELECT id, code, name, description, processing_minutes, processing_time_label,
              required_docs, show_on_monitor
       FROM service_categories
       WHERE is_active = TRUE
       ORDER BY id`
    );
    return res.json({ categories: result.rows });
  } catch (err) {
    return next(err);
  }
}

export async function createTicket(req, res, next) {
  try {
    const parsed = createTicketSchema.safeParse(req.body);
    if (!parsed.success) {
      return res.status(400).json({
        error: parsed.error.issues[0]?.message || 'Invalid intake payload',
      });
    }

    const normalizedPhone = notificationService.normalizePhone(parsed.data.phoneNumber);
    const { ticket, category } = await queueEngine.createTicket({
      ...parsed.data,
      phoneNumber: normalizedPhone,
    });

    const notifications = await notificationService.notifyTicketCreated(ticket, category);
    const monitorSnapshot = await queueEngine.getMonitorSnapshot();
    emitQueueCreated(ticket, monitorSnapshot);

    return res.status(201).json({
      ticket,
      category,
      notifications,
    });
  } catch (err) {
    return next(err);
  }
}

export async function getTicketStatus(req, res, next) {
  try {
    const queueNumber = req.params.queueNumber.trim().toUpperCase().replace(/\s+/g, '-');
    const resDb = await pool.query(
      `SELECT qt.*, sc.code AS category_code, sc.name AS category_name,
              sc.processing_minutes, sc.processing_time_label, sc.required_docs,
              c.counter_number, c.label AS counter_label
       FROM queue_tickets qt
       JOIN service_categories sc ON sc.id = qt.category_id
       LEFT JOIN counters c ON c.id = qt.counter_id
       WHERE qt.queue_number = $1 AND qt.queue_date = CURRENT_DATE`,
      [queueNumber]
    );

    if (resDb.rowCount === 0) {
      return res.status(404).json({ error: `Ticket ${queueNumber} not found` });
    }

    const ticket = resDb.rows[0];
    const [aheadRes, orderRes, notifRes] = await Promise.all([
      pool.query(
        `SELECT COUNT(*)::int AS ahead
         FROM queue_tickets
         WHERE queue_date = CURRENT_DATE
           AND category_id = $1
           AND status = 'WAITING'
           AND created_at < $2`,
        [ticket.category_id, ticket.created_at]
      ),
      pool.query(
        `SELECT queue_number, status
         FROM queue_tickets
         WHERE queue_date = CURRENT_DATE
           AND category_id = $1
           AND status IN ('CALLED', 'SERVING', 'WAITING')
         ORDER BY
           CASE WHEN status IN ('CALLED', 'SERVING') THEN 0 ELSE 1 END ASC,
           created_at ASC
         LIMIT 8`,
        [ticket.category_id]
      ),
      pool.query(
        `SELECT id, channel, event_type, recipient, message_body, delivery_status, sent_at
         FROM notification_logs
         WHERE ticket_id = $1
         ORDER BY sent_at DESC`,
        [ticket.id]
      ),
    ]);

    return res.json({
      ticket,
      aheadCount: ticket.status === 'WAITING' ? aheadRes.rows[0].ahead : 0,
      liveOrder: orderRes.rows,
      notifications: notifRes.rows,
    });
  } catch (err) {
    return next(err);
  }
}

export async function searchTickets(req, res, next) {
  try {
    const q = String(req.query.q || '').trim();
    const categoryCode = String(req.query.category || '').trim().toUpperCase();
    let tickets;

    if (!q) {
      const snapshot = await queueEngine.getMonitorSnapshot();
      tickets = [...snapshot.nowServing, ...snapshot.upcoming];
    } else {
      tickets = queueEngine.searchTickets(q);
    }

    if (categoryCode && categoryCode !== 'ALL') {
      tickets = tickets.filter((t) => t.category_code === categoryCode);
    }
    return res.json({ tickets });
  } catch (err) {
    return next(err);
  }
}

export async function getMonitorState(_req, res, next) {
  try {
    const snapshot = await queueEngine.getMonitorSnapshot();
    return res.json(snapshot);
  } catch (err) {
    return next(err);
  }
}

export async function recallTicket(req, res, next) {
  try {
    const { ticket, counter } = await queueEngine.updateTicketStatus(
      req.params.queueNumber,
      'CALLED',
      { staffId: req.staff?.sub }
    );
    await notificationService.logSocketPopup(
      ticket.id,
      ticket.queue_number,
      counter.label || 'Assigned Counter'
    );
    const monitorSnapshot = await queueEngine.getMonitorSnapshot();
    emitTicketCalled({
      ticket,
      counter: { label: counter.label || 'Counter', counter_number: counter.counter_number },
      staffName: req.staff?.fullName,
      message: `Recall: ${ticket.queue_number}, please proceed to ${counter.label}.`,
      monitorSnapshot,
    });
    return res.json({ ticket });
  } catch (err) {
    return next(err);
  }
}

export async function skipTicket(req, res, next) {
  try {
    const { ticket } = await queueEngine.updateTicketStatus(
      req.params.queueNumber,
      'SKIPPED',
      { staffId: req.staff?.sub }
    );
    const monitorSnapshot = await queueEngine.getMonitorSnapshot();
    emitTicketStatusChanged(ticket, monitorSnapshot);
    return res.json({ ticket });
  } catch (err) {
    return next(err);
  }
}

export async function completeTicket(req, res, next) {
  try {
    const { ticket } = await queueEngine.updateTicketStatus(
      req.params.queueNumber,
      'COMPLETED',
      { staffId: req.staff?.sub }
    );
    const monitorSnapshot = await queueEngine.getMonitorSnapshot();
    emitTicketStatusChanged(ticket, monitorSnapshot);
    return res.json({ ticket });
  } catch (err) {
    return next(err);
  }
}

export async function transferTicket(req, res, next) {
  try {
    const counterId = Number(req.body?.counterId);
    if (!Number.isInteger(counterId) || counterId <= 0) {
      return res.status(400).json({ error: 'Valid counterId is required' });
    }
    const { ticket, counter } = await queueEngine.updateTicketStatus(
      req.params.queueNumber,
      'CALLED',
      { counterId, staffId: req.staff?.sub }
    );
    const monitorSnapshot = await queueEngine.getMonitorSnapshot();
    emitTicketCalled({
      ticket,
      counter,
      staffName: req.staff?.fullName,
      message: `Transferred: ${ticket.queue_number}, please proceed to ${counter.label}.`,
      monitorSnapshot,
    });
    return res.json({ ticket });
  } catch (err) {
    return next(err);
  }
}

export async function undoLastAdminAction(_req, res, next) {
  try {
    const undone = await queueEngine.undoLastAction();
    if (!undone) {
      return res.status(404).json({ error: 'No recent action to undo' });
    }
    const monitorSnapshot = await queueEngine.getMonitorSnapshot();
    return res.json({ undone, monitorSnapshot });
  } catch (err) {
    return next(err);
  }
}
