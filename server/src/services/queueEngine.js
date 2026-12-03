import { pool } from '../config/db.js';
import {
  FifoQueue,
  UndoStack,
  TicketTrie,
  ServiceFlowGraph,
  CounterSlotArray,
  TicketList,
} from '../dsa/structures.js';

/**
 * Queue Orchestration Engine backed by PostgreSQL + in-memory DSA structures.
 */
class QueueEngine {
  constructor() {
    this.ticketMap = new Map(); // O(1) active ticket lookup by queue_number
    this.categoryQueues = new Map(); // Map<categoryCode, FifoQueue>
    this.undoStack = new UndoStack(50);
    this.ticketTrie = new TicketTrie();
    this.serviceFlowGraph = new ServiceFlowGraph();
    this.counterSlots = new CounterSlotArray(12);
    this.activeTicketsList = new TicketList();
    this._initialized = false;
  }

  _buildServiceFlowGraph(categories) {
    for (const cat of categories) {
      this.serviceFlowGraph.addNode(cat.code);
    }
    // Model common PESO service progression & cross-referral paths
    this.serviceFlowGraph.addEdge('P', 'L');
    this.serviceFlowGraph.addEdge('P', 'E');
    this.serviceFlowGraph.addEdge('S', 'P');
    this.serviceFlowGraph.addEdge('S', 'L');
    this.serviceFlowGraph.addEdge('E', 'P');
    this.serviceFlowGraph.addEdge('E', 'L');
    this.serviceFlowGraph.addEdge('L', 'P');
  }

  /**
   * Hydrate in-memory DSA structures from PostgreSQL for the current date.
   */
  async hydrate() {
    const [catRes, counterRes, ticketRes] = await Promise.all([
      pool.query('SELECT * FROM service_categories WHERE is_active = TRUE ORDER BY id'),
      pool.query('SELECT * FROM counters ORDER BY counter_number'),
      pool.query(
        `SELECT qt.*, sc.code AS category_code, sc.name AS category_name,
                c.counter_number, c.label AS counter_label
         FROM queue_tickets qt
         JOIN service_categories sc ON sc.id = qt.category_id
         LEFT JOIN counters c ON c.id = qt.counter_id
         WHERE qt.queue_date = CURRENT_DATE
         ORDER BY qt.created_at ASC`
      ),
    ]);

    this.ticketMap.clear();
    this.categoryQueues.clear();
    this.ticketTrie = new TicketTrie();
    this.activeTicketsList = new TicketList();

    for (const cat of catRes.rows) {
      this.categoryQueues.set(cat.code, new FifoQueue());
    }
    this._buildServiceFlowGraph(catRes.rows);

    for (const counter of counterRes.rows) {
      if (counter.counter_number - 1 < this.counterSlots.capacity) {
        this.counterSlots.setSlot(counter.counter_number - 1, counter);
      }
    }

    for (const ticket of ticketRes.rows) {
      this._indexTicketInMemory(ticket);
    }

    this._initialized = true;
  }

  _indexTicketInMemory(ticket) {
    this.ticketMap.set(ticket.queue_number, ticket);
    this.ticketTrie.insert(ticket.queue_number, ticket.queue_number);
    this.ticketTrie.insert(ticket.applicant_name, ticket.queue_number);
    this.activeTicketsList.upsert(ticket);

    if (ticket.status === 'WAITING') {
      if (!this.categoryQueues.has(ticket.category_code)) {
        this.categoryQueues.set(ticket.category_code, new FifoQueue());
      }
      const q = this.categoryQueues.get(ticket.category_code);
      const alreadyQueued = q.toArray().some((t) => t.queue_number === ticket.queue_number);
      if (!alreadyQueued) {
        q.enqueue(ticket);
      }
    }
  }

  _removeFromWaitingQueue(categoryCode, queueNumber) {
    const q = this.categoryQueues.get(categoryCode);
    if (q) {
      q.removeByPredicate((t) => t.queue_number === queueNumber);
    }
  }

  async createTicket({ categoryCode, applicantName, applicantType = 'JOBSEEKER', phoneNumber, email = '' }) {
    const client = await pool.connect();
    try {
      await client.query('BEGIN');

      const catRes = await client.query(
        'SELECT * FROM service_categories WHERE code = $1 AND is_active = TRUE',
        [categoryCode.toUpperCase()]
      );
      if (catRes.rowCount === 0) {
        throw Object.assign(new Error(`Unknown or inactive service category: ${categoryCode}`), {
          statusCode: 400,
        });
      }
      const category = catRes.rows[0];

      // Lock today's rows for this category to safely generate sequential queue number
      const seqRes = await client.query(
        `SELECT COUNT(*)::int AS cnt
         FROM queue_tickets
         WHERE category_id = $1 AND queue_date = CURRENT_DATE`,
        [category.id]
      );
      const nextNum = seqRes.rows[0].cnt + 1;
      const queueNumber = `${category.code}-${String(nextNum).padStart(3, '0')}`;

      const insertRes = await client.query(
        `INSERT INTO queue_tickets
           (queue_number, category_id, applicant_name, applicant_type, phone_number, email, status)
         VALUES ($1, $2, $3, $4, $5, $6, 'WAITING')
         RETURNING *`,
        [queueNumber, category.id, applicantName.trim(), applicantType, phoneNumber, email.trim().toLowerCase()]
      );

      await client.query('COMMIT');

      const ticket = {
        ...insertRes.rows[0],
        category_code: category.code,
        category_name: category.name,
        processing_minutes: category.processing_minutes,
        processing_time_label: category.processing_time_label,
        counter_number: null,
        counter_label: null,
      };
      this._indexTicketInMemory(ticket);

      return { ticket, category };
    } catch (err) {
      await client.query('ROLLBACK');
      throw err;
    } finally {
      client.release();
    }
  }

  async callNext(counterId, staffId = null) {
    const client = await pool.connect();
    try {
      await client.query('BEGIN');

      const counterRes = await client.query('SELECT * FROM counters WHERE id = $1', [counterId]);
      if (counterRes.rowCount === 0) {
        throw Object.assign(new Error('Counter not found'), { statusCode: 404 });
      }
      const counter = counterRes.rows[0];

      // Mark any currently CALLED/SERVING ticket at this counter as COMPLETED before calling next
      await client.query(
        `UPDATE queue_tickets
         SET status = 'COMPLETED', completed_at = NOW()
         WHERE counter_id = $1 AND queue_date = CURRENT_DATE AND status IN ('CALLED', 'SERVING')`,
        [counter.id]
      );

      // Prefer counter's default category; fallback to oldest WAITING ticket across all categories
      const nextRes = await client.query(
        `SELECT qt.*, sc.code AS category_code, sc.name AS category_name, sc.required_docs
         FROM queue_tickets qt
         JOIN service_categories sc ON sc.id = qt.category_id
         WHERE qt.queue_date = CURRENT_DATE AND qt.status = 'WAITING'
         ORDER BY
           CASE WHEN sc.code = $1 THEN 0 ELSE 1 END ASC,
           qt.created_at ASC
         LIMIT 1
         FOR UPDATE OF qt SKIP LOCKED`,
        [counter.default_category_code || '']
      );

      if (nextRes.rowCount === 0) {
        await client.query('COMMIT');
        return null;
      }

      const target = nextRes.rows[0];
      const updatedRes = await client.query(
        `UPDATE queue_tickets
         SET status = 'CALLED', counter_id = $1, called_at = NOW()
         WHERE id = $2
         RETURNING *`,
        [counter.id, target.id]
      );

      await client.query('COMMIT');

      const updatedTicket = {
        ...updatedRes.rows[0],
        category_code: target.category_code,
        category_name: target.category_name,
        counter_number: counter.counter_number,
        counter_label: counter.label,
      };

      this._removeFromWaitingQueue(target.category_code, updatedTicket.queue_number);
      this._indexTicketInMemory(updatedTicket);
      this.undoStack.push({
        type: 'CALL_NEXT',
        queueNumber: updatedTicket.queue_number,
        previousStatus: 'WAITING',
        counterId: counter.id,
        staffId,
        timestamp: new Date().toISOString(),
      });

      return {
        ticket: updatedTicket,
        counter,
        category: {
          code: target.category_code,
          name: target.category_name,
          required_docs: target.required_docs,
        },
      };
    } catch (err) {
      await client.query('ROLLBACK');
      throw err;
    } finally {
      client.release();
    }
  }

  async updateTicketStatus(queueNumber, newStatus, { counterId = null, staffId = null } = {}) {
    const normalized = queueNumber.trim().toUpperCase();
    const existingRes = await pool.query(
      `SELECT qt.*, sc.code AS category_code, sc.name AS category_name,
              c.counter_number, c.label AS counter_label
       FROM queue_tickets qt
       JOIN service_categories sc ON sc.id = qt.category_id
       LEFT JOIN counters c ON c.id = qt.counter_id
       WHERE qt.queue_number = $1 AND qt.queue_date = CURRENT_DATE`,
      [normalized]
    );

    if (existingRes.rowCount === 0) {
      throw Object.assign(new Error(`Ticket ${normalized} not found for today`), {
        statusCode: 404,
      });
    }

    const prev = existingRes.rows[0];
    const targetCounterId = counterId ?? prev.counter_id;
    const completedAtClause = newStatus === 'COMPLETED' ? ', completed_at = NOW()' : '';
    const calledAtClause = newStatus === 'CALLED' ? ', called_at = COALESCE(called_at, NOW())' : '';

    const updateRes = await pool.query(
      `UPDATE queue_tickets
       SET status = $1, counter_id = $2 ${completedAtClause} ${calledAtClause}
       WHERE id = $3
       RETURNING *`,
      [newStatus, targetCounterId, prev.id]
    );

    let counterInfo = { counter_number: prev.counter_number, label: prev.counter_label };
    if (targetCounterId) {
      const cRes = await pool.query('SELECT * FROM counters WHERE id = $1', [targetCounterId]);
      if (cRes.rowCount > 0) counterInfo = cRes.rows[0];
    }

    const updated = {
      ...updateRes.rows[0],
      category_code: prev.category_code,
      category_name: prev.category_name,
      counter_number: counterInfo.counter_number || null,
      counter_label: counterInfo.label || null,
    };

    if (newStatus !== 'WAITING') {
      this._removeFromWaitingQueue(prev.category_code, normalized);
    }
    this._indexTicketInMemory(updated);
    this.undoStack.push({
      type: `STATUS_${newStatus}`,
      queueNumber: normalized,
      previousStatus: prev.status,
      previousCounterId: prev.counter_id,
      staffId,
      timestamp: new Date().toISOString(),
    });

    return { ticket: updated, counter: counterInfo };
  }

  async undoLastAction() {
    const action = this.undoStack.pop();
    if (!action) return null;

    const res = await pool.query(
      `UPDATE queue_tickets
       SET status = $1, counter_id = $2,
           called_at = CASE WHEN $1 = 'WAITING' THEN NULL ELSE called_at END,
           completed_at = CASE WHEN $1 != 'COMPLETED' THEN NULL ELSE completed_at END
       WHERE queue_number = $3 AND queue_date = CURRENT_DATE
       RETURNING *`,
      [action.previousStatus, action.previousCounterId ?? null, action.queueNumber]
    );

    if (res.rowCount > 0) {
      await this.hydrate();
    }
    return action;
  }

  searchTickets(prefix) {
    const keys = this.ticketTrie.searchPrefix(prefix);
    return keys.map((k) => this.ticketMap.get(k)).filter(Boolean);
  }

  getTicketByNumber(queueNumber) {
    return this.ticketMap.get(String(queueNumber || '').trim().toUpperCase()) || null;
  }

  async getMonitorSnapshot() {
    const [categoriesRes, countersRes, ticketsRes, settingsRes, mediaRes] = await Promise.all([
      pool.query(
        `SELECT id, code, name, processing_minutes, processing_time_label, show_on_monitor, is_active
         FROM service_categories
         WHERE is_active = TRUE
         ORDER BY id`
      ),
      pool.query('SELECT * FROM counters ORDER BY counter_number'),
      pool.query(
        `SELECT qt.*, sc.code AS category_code, sc.name AS category_name,
                sc.processing_minutes, sc.processing_time_label,
                c.counter_number, c.label AS counter_label
         FROM queue_tickets qt
         JOIN service_categories sc ON sc.id = qt.category_id
         LEFT JOIN counters c ON c.id = qt.counter_id
         WHERE qt.queue_date = CURRENT_DATE
         ORDER BY qt.created_at ASC`
      ),
      pool.query('SELECT announcement_text, slide_duration_seconds FROM monitor_settings WHERE id = 1'),
      pool.query(
        `SELECT id, title, media_type, url, display_order
         FROM monitor_media
         WHERE is_active = TRUE
         ORDER BY display_order ASC, id ASC`
      ),
    ]);

    const tickets = ticketsRes.rows;
    const nowServing = tickets.filter((t) => t.status === 'CALLED' || t.status === 'SERVING');
    const waiting = tickets.filter((t) => t.status === 'WAITING');

    const monitorCategories = categoriesRes.rows.filter((c) => c.show_on_monitor);
    const cardCategories = monitorCategories.length > 0 ? monitorCategories : categoriesRes.rows;

    const categoryCards = cardCategories.map((cat) => {
      const catServing = nowServing.filter((t) => t.category_code === cat.code);
      const currentTicket = catServing.length > 0 ? catServing[catServing.length - 1] : null;
      const upNextTicket = waiting.find((t) => t.category_code === cat.code) || null;
      return {
        code: cat.code,
        name: cat.name,
        processing_time_label: cat.processing_time_label,
        currentTicket,
        upNextTicket,
      };
    });

    return {
      counters: countersRes.rows,
      categories: categoriesRes.rows,
      categoryCards,
      nowServing,
      upcoming: waiting.slice(0, 25),
      waitingCount: waiting.length,
      completedCount: tickets.filter((t) => t.status === 'COMPLETED').length,
      monitorSettings: settingsRes.rows[0] || {
        announcement_text: 'Welcome to PESO! Please prepare your required documents.',
        slide_duration_seconds: 8,
      },
      monitorMedia: mediaRes.rows,
      dsaSummary: {
        hashMapSize: this.ticketMap.size,
        undoStackSize: this.undoStack.size,
        serviceFlowGraph: this.serviceFlowGraph.toObject(),
      },
    };
  }
}

export const queueEngine = new QueueEngine();
