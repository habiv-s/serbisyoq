const API_BASE = import.meta.env.VITE_API_URL || '/api';

async function request(path, options = {}) {
  const token = localStorage.getItem('serbisyoq_token');
  const isFormData = options.body instanceof FormData;
  const headers = {
    ...(isFormData ? {} : { 'Content-Type': 'application/json' }),
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...(options.headers || {}),
  };

  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  });

  if (!res.ok) {
    const body = await res.json().catch(() => null);
    if (!body && res.status === 500) {
      throw new Error(
        'Cannot reach backend server on port 4000. Start it with: npm --prefix server run dev'
      );
    }
    throw new Error(body?.error || `Request failed (${res.status})`);
  }

  return res.json();
}

export const api = {
  // Public
  getCategories: () => request('/categories'),
  createTicket: (payload) =>
    request('/tickets', { method: 'POST', body: JSON.stringify(payload) }),
  getTicketStatus: (queueNumber) =>
    request(`/tickets/${encodeURIComponent(queueNumber)}`),
  cancelApplicantTicket: (queueNumber) =>
    request(`/tickets/${encodeURIComponent(queueNumber)}/cancel`, { method: 'POST' }),
  getMonitor: () => request('/monitor'),
  getMonitorConfig: () => request('/monitor/config'),
  getCounters: () => request('/counters'),

  // Auth
  login: (credentials) =>
    request('/auth/login', { method: 'POST', body: JSON.stringify(credentials) }),

  // Admin Queue
  adminSearchTickets: (q = '', category = 'ALL') =>
    request(
      `/admin/tickets?q=${encodeURIComponent(q)}&category=${encodeURIComponent(category)}`
    ),
  callNext: (counterId) =>
    request(`/counters/${counterId}/call-next`, { method: 'POST' }),
  recallTicket: (queueNumber) =>
    request(`/tickets/${encodeURIComponent(queueNumber)}/recall`, { method: 'POST' }),
  skipTicket: (queueNumber) =>
    request(`/tickets/${encodeURIComponent(queueNumber)}/skip`, { method: 'POST' }),
  completeTicket: (queueNumber) =>
    request(`/tickets/${encodeURIComponent(queueNumber)}/complete`, { method: 'POST' }),
  transferTicket: (queueNumber, counterId) =>
    request(`/tickets/${encodeURIComponent(queueNumber)}/transfer`, {
      method: 'POST',
      body: JSON.stringify({ counterId }),
    }),
  undoAdminAction: () => request('/admin/undo', { method: 'POST' }),

  // Admin Categories
  adminListCategories: () => request('/admin/categories'),
  adminCreateCategory: (payload) =>
    request('/admin/categories', { method: 'POST', body: JSON.stringify(payload) }),
  adminUpdateCategory: (id, payload) =>
    request(`/admin/categories/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),
  adminDeleteCategory: (id) =>
    request(`/admin/categories/${id}`, { method: 'DELETE' }),

  // Admin Monitor Display & Media
  adminUpdateMonitorSettings: (payload) =>
    request('/admin/monitor/settings', { method: 'PUT', body: JSON.stringify(payload) }),
  adminUploadMonitorMedia: (file, title) => {
    const formData = new FormData();
    formData.append('file', file);
    if (title) formData.append('title', title);
    return request('/admin/monitor/media/upload', { method: 'POST', body: formData });
  },
  adminAddMonitorMediaUrl: (payload) =>
    request('/admin/monitor/media/url', { method: 'POST', body: JSON.stringify(payload) }),
  adminToggleMonitorMedia: (id, isActive) =>
    request(`/admin/monitor/media/${id}`, {
      method: 'PATCH',
      body: JSON.stringify({ isActive }),
    }),
  adminDeleteMonitorMedia: (id) =>
    request(`/admin/monitor/media/${id}`, { method: 'DELETE' }),

  // Analytics & Export
  getAnalyticsMetrics: () => request('/analytics/metrics'),
  getExportUrl: (format = 'xlsx') =>
    `${API_BASE}/analytics/export?format=${format}`,
};
