import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import pg from 'pg';
import bcrypt from 'bcryptjs';

const { Pool } = pg;

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

export const pool = new Pool({
  connectionString:
    process.env.DATABASE_URL ||
    'postgresql://serbisyoq:serbisyoq_dev_password@localhost:5432/serbisyoq',
});

/**
 * Ensures schema, seed categories/counters, and default dev staff account exist.
 */
export async function ensureDatabaseInitialized() {
  const repoRoot = path.resolve(__dirname, '..', '..', '..');
  const schemaPath = path.join(repoRoot, 'database', 'migrations', '001_initial_schema.sql');
  const seedPath = path.join(repoRoot, 'database', 'seeds', '001_seed_data.sql');

  const schemaSql = await fs.readFile(schemaPath, 'utf8');
  await pool.query(schemaSql);

  const seedSql = await fs.readFile(seedPath, 'utf8');
  await pool.query(seedSql);

  const defaultUsername = process.env.DEFAULT_ADMIN_USERNAME || 'admin';
  const defaultPassword = process.env.DEFAULT_ADMIN_PASSWORD || 'peso-admin-2026';
  const existing = await pool.query(
    'SELECT id FROM staff_users WHERE username = $1',
    [defaultUsername]
  );

  if (existing.rowCount === 0) {
    const hash = await bcrypt.hash(defaultPassword, 10);
    await pool.query(
      `INSERT INTO staff_users (username, full_name, role, password_hash)
       VALUES ($1, $2, 'ADMIN', $3)
       ON CONFLICT (username) DO NOTHING`,
      [defaultUsername, 'PESO Duty Officer', hash]
    );
  }
}
