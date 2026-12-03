import { z } from 'zod';
import { pool } from '../config/db.js';
import { queueEngine } from '../services/queueEngine.js';
import { emitMonitorUpdate } from '../services/socketService.js';

const createCategorySchema = z.object({
  code: z
    .string()
    .trim()
    .min(1)
    .max(5)
    .regex(/^[A-Za-z0-9]+$/, 'Category letter/code must be alphanumeric'),
  name: z.string().trim().min(2).max(150),
  description: z.string().trim().max(500).optional().default(''),
  processingMinutes: z.coerce.number().int().min(1).max(1440).default(30),
  processingTimeLabel: z.string().trim().min(1).max(60).optional(),
  requiredDocs: z.array(z.string().trim().min(1)).optional().default([]),
  showOnMonitor: z.boolean().optional().default(true),
});

const updateCategorySchema = z.object({
  name: z.string().trim().min(2).max(150).optional(),
  description: z.string().trim().max(500).optional(),
  processingMinutes: z.coerce.number().int().min(1).max(1440).optional(),
  processingTimeLabel: z.string().trim().min(1).max(60).optional(),
  requiredDocs: z.array(z.string().trim().min(1)).optional(),
  showOnMonitor: z.boolean().optional(),
  isActive: z.boolean().optional(),
});

function formatDurationLabel(minutes) {
  const hrs = Math.floor(minutes / 60);
  const mins = minutes % 60;
  if (hrs > 0 && mins > 0) return `${hrs} hour${hrs > 1 ? 's' : ''}, ${mins} minutes`;
  if (hrs > 0) return `${hrs} hour${hrs > 1 ? 's' : ''}`;
  return `${mins} minutes`;
}

export async function listAllCategoriesAdmin(_req, res, next) {
  try {
    const result = await pool.query(
      `SELECT id, code, name, description, processing_minutes, processing_time_label,
              required_docs, show_on_monitor, is_active
       FROM service_categories
       ORDER BY id ASC`
    );
    return res.json({ categories: result.rows });
  } catch (err) {
    return next(err);
  }
}

export async function createCategoryAdmin(req, res, next) {
  try {
    const parsed = createCategorySchema.safeParse(req.body);
    if (!parsed.success) {
      return res.status(400).json({ error: parsed.error.issues[0]?.message || 'Invalid category data' });
    }

    const { code, name, description, processingMinutes, processingTimeLabel, requiredDocs, showOnMonitor } =
      parsed.data;
    const upperCode = code.toUpperCase();
    const label = processingTimeLabel || formatDurationLabel(processingMinutes);

    const result = await pool.query(
      `INSERT INTO service_categories
         (code, name, description, processing_minutes, processing_time_label, required_docs, show_on_monitor, is_active)
       VALUES ($1, $2, $3, $4, $5, $6::jsonb, $7, TRUE)
       RETURNING *`,
      [upperCode, name, description, processingMinutes, label, JSON.stringify(requiredDocs), showOnMonitor]
    );

    await queueEngine.hydrate();
    emitMonitorUpdate(await queueEngine.getMonitorSnapshot());
    return res.status(201).json({ category: result.rows[0] });
  } catch (err) {
    if (err.code === '23505') {
      return res.status(409).json({ error: 'A category with that letter code already exists.' });
    }
    return next(err);
  }
}

export async function updateCategoryAdmin(req, res, next) {
  try {
    const id = Number(req.params.id);
    if (!Number.isInteger(id) || id <= 0) {
      return res.status(400).json({ error: 'Invalid category ID' });
    }
    const parsed = updateCategorySchema.safeParse(req.body);
    if (!parsed.success) {
      return res.status(400).json({ error: parsed.error.issues[0]?.message || 'Invalid update payload' });
    }

    const existingRes = await pool.query('SELECT * FROM service_categories WHERE id = $1', [id]);
    if (existingRes.rowCount === 0) {
      return res.status(404).json({ error: 'Category not found' });
    }
    const cur = existingRes.rows[0];
    const d = parsed.data;
    const nextMins = d.processingMinutes ?? cur.processing_minutes;
    const nextLabel =
      d.processingTimeLabel ??
      (d.processingMinutes !== undefined ? formatDurationLabel(nextMins) : cur.processing_time_label);

    const result = await pool.query(
      `UPDATE service_categories
       SET name = $1,
           description = $2,
           processing_minutes = $3,
           processing_time_label = $4,
           required_docs = $5::jsonb,
           show_on_monitor = $6,
           is_active = $7
       WHERE id = $8
       RETURNING *`,
      [
        d.name ?? cur.name,
        d.description ?? cur.description,
        nextMins,
        nextLabel,
        JSON.stringify(d.requiredDocs ?? cur.required_docs ?? []),
        d.showOnMonitor ?? cur.show_on_monitor,
        d.isActive ?? cur.is_active,
        id,
      ]
    );

    await queueEngine.hydrate();
    emitMonitorUpdate(await queueEngine.getMonitorSnapshot());
    return res.json({ category: result.rows[0] });
  } catch (err) {
    return next(err);
  }
}

export async function deleteCategoryAdmin(req, res, next) {
  try {
    const id = Number(req.params.id);
    if (!Number.isInteger(id) || id <= 0) {
      return res.status(400).json({ error: 'Invalid category ID' });
    }

    const usedRes = await pool.query(
      'SELECT COUNT(*)::int AS cnt FROM queue_tickets WHERE category_id = $1',
      [id]
    );

    if (usedRes.rows[0].cnt > 0) {
      // Soft-deactivate so historical ticket logs stay intact
      const softRes = await pool.query(
        'UPDATE service_categories SET is_active = FALSE, show_on_monitor = FALSE WHERE id = $1 RETURNING *',
        [id]
      );
      await queueEngine.hydrate();
      emitMonitorUpdate(await queueEngine.getMonitorSnapshot());
      return res.json({
        category: softRes.rows[0],
        deactivated: true,
        message: 'Category has historical tickets, so it was deactivated instead of permanently deleted.',
      });
    }

    await pool.query('UPDATE counters SET default_category_code = NULL WHERE default_category_code = (SELECT code FROM service_categories WHERE id = $1)', [id]);
    const delRes = await pool.query('DELETE FROM service_categories WHERE id = $1 RETURNING *', [id]);
    if (delRes.rowCount === 0) {
      return res.status(404).json({ error: 'Category not found' });
    }

    await queueEngine.hydrate();
    emitMonitorUpdate(await queueEngine.getMonitorSnapshot());
    return res.json({ deleted: true, category: delRes.rows[0] });
  } catch (err) {
    return next(err);
  }
}
