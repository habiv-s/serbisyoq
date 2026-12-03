import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import multer from 'multer';
import { z } from 'zod';
import { pool } from '../config/db.js';
import { queueEngine } from '../services/queueEngine.js';
import { emitMonitorUpdate } from '../services/socketService.js';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
export const MEDIA_UPLOAD_DIR = path.resolve(__dirname, '..', '..', 'uploads', 'media');

const storage = multer.diskStorage({
  destination: async (_req, _file, cb) => {
    try {
      await fs.mkdir(MEDIA_UPLOAD_DIR, { recursive: true });
      cb(null, MEDIA_UPLOAD_DIR);
    } catch (err) {
      cb(err);
    }
  },
  filename: (_req, file, cb) => {
    const ext = path.extname(file.originalname || '').toLowerCase();
    const safeBase = path
      .basename(file.originalname || 'media', ext)
      .replace(/[^a-zA-Z0-9_-]/g, '_')
      .slice(0, 40);
    cb(null, `${Date.now()}_${safeBase}${ext}`);
  },
});

const ALLOWED_MIME = new Set([
  'image/jpeg',
  'image/png',
  'image/webp',
  'image/gif',
  'video/mp4',
  'video/webm',
  'video/ogg',
]);

export const uploadMonitorMediaMiddleware = multer({
  storage,
  limits: { fileSize: 50 * 1024 * 1024 }, // 50 MB max
  fileFilter: (_req, file, cb) => {
    if (ALLOWED_MIME.has(file.mimetype)) {
      cb(null, true);
    } else {
      cb(Object.assign(new Error('Only JPG, PNG, WebP, GIF images and MP4/WebM/OGG videos are allowed.'), { statusCode: 400 }));
    }
  },
});

const settingsSchema = z.object({
  announcementText: z.string().trim().min(1).max(500),
  slideDurationSeconds: z.coerce.number().int().min(3).max(120).default(8),
});

const urlMediaSchema = z.object({
  title: z.string().trim().min(1).max(150),
  mediaType: z.enum(['image', 'video']),
  url: z.string().trim().url('Provide a valid http(s) media URL'),
});

export async function getMonitorConfig(_req, res, next) {
  try {
    const [settingsRes, mediaRes] = await Promise.all([
      pool.query('SELECT announcement_text, slide_duration_seconds FROM monitor_settings WHERE id = 1'),
      pool.query('SELECT * FROM monitor_media ORDER BY display_order ASC, id ASC'),
    ]);
    return res.json({
      settings: settingsRes.rows[0] || {
        announcement_text: 'Welcome to PESO! Please prepare your required documents.',
        slide_duration_seconds: 8,
      },
      media: mediaRes.rows,
    });
  } catch (err) {
    return next(err);
  }
}

export async function updateMonitorSettings(req, res, next) {
  try {
    const parsed = settingsSchema.safeParse(req.body);
    if (!parsed.success) {
      return res.status(400).json({ error: parsed.error.issues[0]?.message || 'Invalid settings' });
    }
    const { announcementText, slideDurationSeconds } = parsed.data;
    const result = await pool.query(
      `INSERT INTO monitor_settings (id, announcement_text, slide_duration_seconds, updated_at)
       VALUES (1, $1, $2, NOW())
       ON CONFLICT (id) DO UPDATE SET
         announcement_text = EXCLUDED.announcement_text,
         slide_duration_seconds = EXCLUDED.slide_duration_seconds,
         updated_at = NOW()
       RETURNING *`,
      [announcementText, slideDurationSeconds]
    );
    emitMonitorUpdate(await queueEngine.getMonitorSnapshot());
    return res.json({ settings: result.rows[0] });
  } catch (err) {
    return next(err);
  }
}

export async function uploadMonitorMedia(req, res, next) {
  try {
    if (!req.file) {
      return res.status(400).json({ error: 'Please select an image or video file to upload.' });
    }
    const mediaType = req.file.mimetype.startsWith('video/') ? 'video' : 'image';
    const title = String(req.body?.title || req.file.originalname || 'Monitor Media').trim().slice(0, 150);
    const url = `/uploads/media/${req.file.filename}`;

    const orderRes = await pool.query('SELECT COALESCE(MAX(display_order), 0) + 1 AS next_order FROM monitor_media');
    const result = await pool.query(
      `INSERT INTO monitor_media (title, media_type, url, display_order, is_active)
       VALUES ($1, $2, $3, $4, TRUE)
       RETURNING *`,
      [title, mediaType, url, orderRes.rows[0].next_order]
    );

    emitMonitorUpdate(await queueEngine.getMonitorSnapshot());
    return res.status(201).json({ media: result.rows[0] });
  } catch (err) {
    return next(err);
  }
}

export async function addMonitorMediaUrl(req, res, next) {
  try {
    const parsed = urlMediaSchema.safeParse(req.body);
    if (!parsed.success) {
      return res.status(400).json({ error: parsed.error.issues[0]?.message || 'Invalid media URL' });
    }
    const { title, mediaType, url } = parsed.data;
    const orderRes = await pool.query('SELECT COALESCE(MAX(display_order), 0) + 1 AS next_order FROM monitor_media');
    const result = await pool.query(
      `INSERT INTO monitor_media (title, media_type, url, display_order, is_active)
       VALUES ($1, $2, $3, $4, TRUE)
       RETURNING *`,
      [title, mediaType, url, orderRes.rows[0].next_order]
    );

    emitMonitorUpdate(await queueEngine.getMonitorSnapshot());
    return res.status(201).json({ media: result.rows[0] });
  } catch (err) {
    return next(err);
  }
}

export async function toggleMonitorMedia(req, res, next) {
  try {
    const id = Number(req.params.id);
    if (!Number.isInteger(id) || id <= 0) {
      return res.status(400).json({ error: 'Invalid media ID' });
    }
    const isActive = Boolean(req.body?.isActive);
    const result = await pool.query(
      'UPDATE monitor_media SET is_active = $1 WHERE id = $2 RETURNING *',
      [isActive, id]
    );
    if (result.rowCount === 0) {
      return res.status(404).json({ error: 'Media item not found' });
    }
    emitMonitorUpdate(await queueEngine.getMonitorSnapshot());
    return res.json({ media: result.rows[0] });
  } catch (err) {
    return next(err);
  }
}

export async function deleteMonitorMedia(req, res, next) {
  try {
    const id = Number(req.params.id);
    if (!Number.isInteger(id) || id <= 0) {
      return res.status(400).json({ error: 'Invalid media ID' });
    }
    const result = await pool.query('DELETE FROM monitor_media WHERE id = $1 RETURNING *', [id]);
    if (result.rowCount === 0) {
      return res.status(404).json({ error: 'Media item not found' });
    }

    const removed = result.rows[0];
    if (removed.url && removed.url.startsWith('/uploads/media/')) {
      const filename = path.basename(removed.url);
      await fs.unlink(path.join(MEDIA_UPLOAD_DIR, filename)).catch(() => {});
    }

    emitMonitorUpdate(await queueEngine.getMonitorSnapshot());
    return res.json({ deleted: true, media: removed });
  } catch (err) {
    return next(err);
  }
}
