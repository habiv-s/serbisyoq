import 'dotenv/config';
import http from 'node:http';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import express from 'express';
import cors from 'cors';
import { Server as SocketIOServer } from 'socket.io';
import { ensureDatabaseInitialized } from './config/db.js';
import { queueEngine } from './services/queueEngine.js';
import { initSocketService } from './services/socketService.js';
import apiRouter from './routes/api.js';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

const PORT = Number(process.env.PORT || 4000);
const CLIENT_ORIGIN = process.env.CLIENT_ORIGIN || 'http://localhost:5173';

const app = express();
const server = http.createServer(app);
const io = new SocketIOServer(server, {
  cors: {
    origin: CLIENT_ORIGIN,
    methods: ['GET', 'POST', 'PUT', 'PATCH', 'DELETE'],
  },
});

app.use(cors({ origin: CLIENT_ORIGIN }));
app.use(express.json());
app.use('/uploads', express.static(path.resolve(__dirname, '..', 'uploads')));
app.use('/api', apiRouter);

app.use((err, _req, res, _next) => {
  const isDbConnErr =
    err?.code === 'ECONNREFUSED' ||
    (Array.isArray(err?.errors) && err.errors.some((e) => e?.code === 'ECONNREFUSED'));
  if (isDbConnErr) {
    return res.status(503).json({
      error: 'Database connection failed. Make sure PostgreSQL is running (docker compose up -d).',
    });
  }
  const status = err.statusCode || 500;
  return res.status(status).json({ error: err.message || 'Internal server error' });
});

initSocketService(io);

async function bootstrap() {
  try {
    await ensureDatabaseInitialized();
    await queueEngine.hydrate();
    console.log('[SerbisyoQ] Database initialized and QueueEngine hydrated.');
  } catch (err) {
    console.warn('[SerbisyoQ] Database bootstrap warning:', err.message);
  }

  server.listen(PORT, () => {
    console.log(`[SerbisyoQ] Server listening on http://localhost:${PORT}`);
  });
}

bootstrap();
