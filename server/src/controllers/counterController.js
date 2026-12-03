import { pool } from '../config/db.js';
import { queueEngine } from '../services/queueEngine.js';
import { notificationService } from '../services/notificationService.js';
import { emitTicketCalled } from '../services/socketService.js';

export async function listCounters(_req, res, next) {
  try {
    const result = await pool.query('SELECT * FROM counters ORDER BY counter_number');
    return res.json({ counters: result.rows });
  } catch (err) {
    return next(err);
  }
}

export async function callNextForCounter(req, res, next) {
  try {
    const counterId = Number(req.params.counterId);
    if (!Number.isInteger(counterId) || counterId <= 0) {
      return res.status(400).json({ error: 'Invalid counterId' });
    }

    const result = await queueEngine.callNext(counterId, req.staff?.sub);
    if (!result) {
      return res.status(200).json({ ticket: null, message: 'No waiting tickets in queue' });
    }

    const { ticket, counter, category } = result;
    const smsLog = await notificationService.notifyTicketCalled(ticket, counter, category);
    await notificationService.logSocketPopup(ticket.id, ticket.queue_number, counter.label);

    const monitorSnapshot = await queueEngine.getMonitorSnapshot();
    emitTicketCalled({
      ticket,
      counter,
      staffName: req.staff?.fullName,
      message: `It is your turn! Please proceed to ${counter.label}.`,
      monitorSnapshot,
    });

    return res.json({ ticket, counter, notification: smsLog });
  } catch (err) {
    return next(err);
  }
}
