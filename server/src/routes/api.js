import { Router } from 'express';
import rateLimit from 'express-rate-limit';
import { requireStaffAuth } from '../middleware/auth.js';
import { loginStaff } from '../controllers/authController.js';
import {
  listCategories,
  createTicket,
  getTicketStatus,
  searchTickets,
  getMonitorState,
  recallTicket,
  skipTicket,
  completeTicket,
  transferTicket,
  undoLastAdminAction,
} from '../controllers/ticketController.js';
import { listCounters, callNextForCounter } from '../controllers/counterController.js';
import { getOperationalMetrics, exportDoleReport } from '../controllers/analyticsController.js';
import {
  listAllCategoriesAdmin,
  createCategoryAdmin,
  updateCategoryAdmin,
  deleteCategoryAdmin,
} from '../controllers/categoryController.js';
import {
  getMonitorConfig,
  updateMonitorSettings,
  uploadMonitorMediaMiddleware,
  uploadMonitorMedia,
  addMonitorMediaUrl,
  toggleMonitorMedia,
  deleteMonitorMedia,
} from '../controllers/monitorConfigController.js';

const router = Router();

const intakeLimiter = rateLimit({
  windowMs: 60 * 1000,
  max: 30,
  standardHeaders: true,
  legacyHeaders: false,
  message: { error: 'Too many ticket requests, please wait a moment.' },
});

// Health
router.get('/health', (_req, res) => res.json({ status: 'ok', service: 'serbisyoq-server' }));

// Public Portal & Monitor
router.get('/categories', listCategories);
router.post('/tickets', intakeLimiter, createTicket);
router.get('/tickets/:queueNumber', getTicketStatus);
router.get('/monitor', getMonitorState);
router.get('/monitor/config', getMonitorConfig);
router.get('/counters', listCounters);

// Staff Auth
router.post('/auth/login', loginStaff);

// Admin Queue Controls
router.get('/admin/tickets', requireStaffAuth, searchTickets);
router.post('/counters/:counterId/call-next', requireStaffAuth, callNextForCounter);
router.post('/tickets/:queueNumber/recall', requireStaffAuth, recallTicket);
router.post('/tickets/:queueNumber/skip', requireStaffAuth, skipTicket);
router.post('/tickets/:queueNumber/complete', requireStaffAuth, completeTicket);
router.post('/tickets/:queueNumber/transfer', requireStaffAuth, transferTicket);
router.post('/admin/undo', requireStaffAuth, undoLastAdminAction);

// Admin Category Customization
router.get('/admin/categories', requireStaffAuth, listAllCategoriesAdmin);
router.post('/admin/categories', requireStaffAuth, createCategoryAdmin);
router.patch('/admin/categories/:id', requireStaffAuth, updateCategoryAdmin);
router.delete('/admin/categories/:id', requireStaffAuth, deleteCategoryAdmin);

// Admin Monitor TV Display & Media Management
router.put('/admin/monitor/settings', requireStaffAuth, updateMonitorSettings);
router.post(
  '/admin/monitor/media/upload',
  requireStaffAuth,
  uploadMonitorMediaMiddleware.single('file'),
  uploadMonitorMedia
);
router.post('/admin/monitor/media/url', requireStaffAuth, addMonitorMediaUrl);
router.patch('/admin/monitor/media/:id', requireStaffAuth, toggleMonitorMedia);
router.delete('/admin/monitor/media/:id', requireStaffAuth, deleteMonitorMedia);

// Analytics & DOLE Exports
router.get('/analytics/metrics', requireStaffAuth, getOperationalMetrics);
router.get('/analytics/export', requireStaffAuth, exportDoleReport);

export default router;
