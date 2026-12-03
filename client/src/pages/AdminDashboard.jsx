import { useEffect, useState } from 'react';
import {
  ArrowRightLeft,
  Check,
  Download,
  LogOut,
  Megaphone,
  PhoneForwarded,
  RotateCcw,
  Search,
  SkipForward,
} from 'lucide-react';
import { api } from '../services/api.js';
import { useSocket } from '../hooks/useSocket.js';
import { AdminCategoriesPanel } from '../components/AdminCategoriesPanel.jsx';
import { AdminMonitorPanel } from '../components/AdminMonitorPanel.jsx';

function formatClock(date) {
  return date.toLocaleTimeString('en-US', {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: true,
  });
}

function formatRowTime(isoString) {
  if (!isoString) return '—';
  const d = new Date(isoString);
  if (Number.isNaN(d.getTime())) return '—';
  return d.toLocaleTimeString('en-US', {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  });
}

function formatQueueNum(num) {
  return String(num || '').replace('-', ' ');
}

const TAB_TITLES = {
  queue: 'Queue',
  categories: 'Categories',
  monitor: 'Monitor Display',
  report: 'Report',
};

export default function AdminDashboard() {
  const [token, setToken] = useState(() => localStorage.getItem('serbisyoq_token') || '');
  const [user, setUser] = useState(() => {
    try {
      return JSON.parse(localStorage.getItem('serbisyoq_user') || 'null');
    } catch {
      return null;
    }
  });

  const [activeTab, setActiveTab] = useState('queue'); // 'queue' | 'categories' | 'monitor' | 'report'
  const [clock, setClock] = useState(() => formatClock(new Date()));

  const [username, setUsername] = useState('admin');
  const [password, setPassword] = useState('peso-admin-2026');
  const [authError, setAuthError] = useState('');

  const [counters, setCounters] = useState([]);
  const [selectedCounterId, setSelectedCounterId] = useState('');
  const [categoryFilter, setCategoryFilter] = useState('ALL');
  const [snapshot, setSnapshot] = useState(null);
  const [adminCategories, setAdminCategories] = useState([]);
  const [monitorConfig, setMonitorConfig] = useState(null);
  const [metrics, setMetrics] = useState(null);
  const [searchQuery, setSearchQuery] = useState('');
  const [searchResults, setSearchResults] = useState(null);
  const [statusMessage, setStatusMessage] = useState('');

  useEffect(() => {
    const timer = setInterval(() => setClock(formatClock(new Date())), 1000);
    return () => clearInterval(timer);
  }, []);

  async function loadDashboard() {
    const [cData, mData] = await Promise.all([api.getCounters(), api.getMonitor()]);
    setCounters(cData.counters || []);
    if (!selectedCounterId && cData.counters?.length) {
      setSelectedCounterId(String(cData.counters[0].id));
    }
    setSnapshot(mData);
  }

  async function loadCategories() {
    const data = await api.adminListCategories();
    setAdminCategories(data.categories || []);
  }

  async function loadMonitorConfig() {
    const data = await api.getMonitorConfig();
    setMonitorConfig(data);
  }

  useEffect(() => {
    if (token) {
      loadDashboard().catch((err) => setStatusMessage(err.message));
      loadCategories().catch(() => {});
      loadMonitorConfig().catch(() => {});
    }
  }, [token]);

  useEffect(() => {
    if (token && activeTab === 'report') {
      api
        .getAnalyticsMetrics()
        .then(setMetrics)
        .catch(() => setMetrics(null));
    }
  }, [token, activeTab]);

  useSocket({
    room: token ? 'monitor' : null,
    handlers: {
      'queue:created': () => token && loadDashboard(),
      'ticket:status_changed': () => token && loadDashboard(),
      'monitor:update': (data) => setSnapshot(data),
    },
  });

  async function handleLogin(e) {
    e.preventDefault();
    setAuthError('');
    try {
      const res = await api.login({ username, password });
      localStorage.setItem('serbisyoq_token', res.token);
      localStorage.setItem('serbisyoq_user', JSON.stringify(res.user));
      setToken(res.token);
      setUser(res.user);
    } catch (err) {
      setAuthError(err.message);
    }
  }

  function handleLogout() {
    localStorage.removeItem('serbisyoq_token');
    localStorage.removeItem('serbisyoq_user');
    setToken('');
    setUser(null);
  }

  async function handleCallNext() {
    if (!selectedCounterId) return;
    setStatusMessage('');
    try {
      const res = await api.callNext(Number(selectedCounterId));
      if (!res.ticket) {
        setStatusMessage('No waiting tickets in queue.');
      } else {
        setStatusMessage(`Called ${formatQueueNum(res.ticket.queue_number)} to ${res.counter.label}`);
      }
      await loadDashboard();
    } catch (err) {
      setStatusMessage(err.message);
    }
  }

  async function handleAction(fn) {
    setStatusMessage('');
    try {
      await fn();
      await loadDashboard();
    } catch (err) {
      setStatusMessage(err.message);
    }
  }

  async function handleSearch(e) {
    e.preventDefault();
    if (!searchQuery.trim()) {
      setSearchResults(null);
      return;
    }
    const res = await api.adminSearchTickets(searchQuery, categoryFilter);
    setSearchResults(res.tickets || []);
  }

  async function handleDownloadReport(format) {
    setStatusMessage('');
    const res = await fetch(api.getExportUrl(format), {
      headers: { Authorization: `Bearer ${token}` },
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      setStatusMessage(err.error || 'Failed to export report (ensure Python analytics service is running)');
      return;
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `serbisyoq_dole_report.${format}`;
    a.click();
    URL.revokeObjectURL(url);
  }

  if (!token) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#FDF6DC] px-4">
        <form
          onSubmit={handleLogin}
          className="w-full max-w-md overflow-hidden rounded-2xl border border-[#DFC98A] bg-white shadow-lg"
        >
          <div className="bg-[#761522] px-6 py-5 text-white">
            <h1 className="text-xl font-bold">SerbisyoQ Admin</h1>
            <p className="mt-1 text-xs text-[#F5C16C]">PESO Staff Queue &amp; Display Console</p>
          </div>
          <div className="space-y-4 p-6">
            <p className="text-xs text-[#755A55]">
              Default dev credentials: <code className="font-semibold">admin</code> /{' '}
              <code className="font-semibold">peso-admin-2026</code>
            </p>
            {authError && (
              <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
                {authError}
              </div>
            )}
            <div>
              <label className="block text-sm font-medium text-[#5E161E]">Username</label>
              <input
                type="text"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                className="mt-1 w-full rounded-xl border border-[#D8B96B] px-3 py-2 text-sm focus:border-[#761522] focus:outline-none"
              />
            </div>
            <div>
              <label className="block text-sm font-medium text-[#5E161E]">Password</label>
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="mt-1 w-full rounded-xl border border-[#D8B96B] px-3 py-2 text-sm focus:border-[#761522] focus:outline-none"
              />
            </div>
            <button
              type="submit"
              className="w-full rounded-xl bg-[#761522] px-4 py-2.5 text-sm font-semibold text-white hover:bg-[#5E101B]"
            >
              Sign In
            </button>
          </div>
        </form>
      </div>
    );
  }

  const nowServing = snapshot?.nowServing || [];
  const upcoming = snapshot?.upcoming || [];
  const baseTickets = searchResults ?? [...nowServing, ...upcoming];
  const displayedTickets =
    categoryFilter === 'ALL'
      ? baseTickets
      : baseTickets.filter((t) => t.category_code === categoryFilter);
  const fillerRowCount = Math.max(0, 4 - displayedTickets.length);
  const activeCategoryList = snapshot?.categories || adminCategories.filter((c) => c.is_active);

  return (
    <div className="flex min-h-screen w-full bg-white">
      {/* Left Cream Sidebar */}
      <aside className="flex w-56 shrink-0 flex-col justify-between border-r border-[#DFC98A] bg-[#FDF6DC] p-4 sm:w-60">
        <div>
          {/* Logo Box */}
          <div className="mb-6 flex h-24 items-center justify-center rounded-2xl border-2 border-dashed border-[#D6BA6A] bg-white px-4">
            <span className="text-lg font-bold tracking-tight text-[#761522]">logo</span>
          </div>

          {/* Navigation */}
          <nav className="space-y-2">
            {[
              { id: 'queue', label: 'Queue' },
              { id: 'categories', label: 'Categories' },
              { id: 'monitor', label: 'Monitor Display' },
              { id: 'report', label: 'Report' },
            ].map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => setActiveTab(item.id)}
                className={`w-full rounded-xl px-4 py-3 text-left text-base font-bold transition ${
                  activeTab === item.id
                    ? 'bg-[#C49A28] text-white shadow-sm'
                    : 'text-[#761522] hover:bg-[#F5E8B8]'
                }`}
              >
                {item.label}
              </button>
            ))}
          </nav>
        </div>

        {/* Footer Staff Info & Logout */}
        <div className="border-t border-[#DFC98A] pt-4">
          <p className="truncate text-xs font-semibold text-[#5E161E]">
            {user?.fullName || user?.username}
          </p>
          <p className="text-[11px] text-[#8B6F4E]">{user?.role}</p>
          <button
            type="button"
            onClick={handleLogout}
            className="mt-3 inline-flex w-full items-center justify-center gap-1.5 rounded-xl border border-[#D8B96B] bg-white px-3 py-2 text-xs font-semibold text-[#761522] hover:bg-[#FBF0C9]"
          >
            <LogOut className="h-3.5 w-3.5" />
            Logout
          </button>
        </div>
      </aside>

      {/* Main Content Column */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Top Deep Maroon Header Bar */}
        <header className="flex items-center justify-between bg-[#761522] px-7 py-5 text-white">
          <h1 className="text-2xl font-bold tracking-tight">{TAB_TITLES[activeTab]}</h1>
          <div className="text-lg font-bold tracking-tight text-[#F5C16C]">Time: {clock}</div>
        </header>

        {/* Body */}
        <main className="flex-1 p-7">
          {statusMessage && (
            <div className="mb-5 rounded-xl border border-[#D8B96B] bg-[#FDF6DC] px-4 py-2.5 text-sm font-medium text-[#5E161E]">
              {statusMessage}
            </div>
          )}

          {activeTab === 'queue' && (
            <>
              {/* Compact Controls + Category Filter Bar */}
              <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
                <div className="flex flex-wrap items-center gap-2.5">
                  <select
                    value={selectedCounterId}
                    onChange={(e) => setSelectedCounterId(e.target.value)}
                    className="rounded-xl border border-[#D8B96B] bg-[#FDF6DC]/60 px-3 py-2 text-sm font-semibold text-[#5E161E] focus:border-[#761522] focus:outline-none"
                  >
                    {counters.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.label}
                      </option>
                    ))}
                  </select>

                  <button
                    type="button"
                    onClick={handleCallNext}
                    className="inline-flex items-center gap-1.5 rounded-xl bg-[#761522] px-4 py-2 text-sm font-semibold text-white shadow-sm hover:bg-[#5E101B]"
                  >
                    <PhoneForwarded className="h-4 w-4 text-[#F5C16C]" />
                    Call Next
                  </button>

                  <button
                    type="button"
                    onClick={() => handleAction(() => api.undoAdminAction())}
                    className="inline-flex items-center gap-1.5 rounded-xl border border-[#D8B96B] bg-white px-3.5 py-2 text-sm font-semibold text-[#761522] hover:bg-[#FDF6DC]"
                  >
                    <RotateCcw className="h-4 w-4" />
                    Undo ({snapshot?.dsaSummary?.undoStackSize ?? 0})
                  </button>
                </div>

                <form onSubmit={handleSearch} className="flex items-center gap-2">
                  <input
                    type="text"
                    value={searchQuery}
                    onChange={(e) => {
                      setSearchQuery(e.target.value);
                      if (!e.target.value.trim()) setSearchResults(null);
                    }}
                    placeholder="Search queue # or name..."
                    className="w-52 rounded-xl border border-[#D8B96B] px-3 py-1.5 text-sm text-[#5E161E] focus:border-[#761522] focus:outline-none"
                  />
                  <button
                    type="submit"
                    className="inline-flex items-center gap-1 rounded-xl bg-[#C49A28] px-3 py-2 text-xs font-bold text-white hover:bg-[#AE861E]"
                  >
                    <Search className="h-3.5 w-3.5" />
                    Search
                  </button>
                </form>
              </div>

              {/* Category Filter Pills */}
              <div className="mb-4 flex flex-wrap items-center gap-2">
                <span className="text-xs font-bold uppercase tracking-wider text-[#8B6F4E]">
                  Filter:
                </span>
                <button
                  type="button"
                  onClick={() => setCategoryFilter('ALL')}
                  className={`rounded-full px-3 py-1 text-xs font-bold transition ${
                    categoryFilter === 'ALL'
                      ? 'bg-[#761522] text-[#F5C16C]'
                      : 'border border-[#D8B96B] bg-white text-[#5E161E] hover:bg-[#FDF6DC]'
                  }`}
                >
                  All
                </button>
                {activeCategoryList.map((cat) => (
                  <button
                    key={cat.code}
                    type="button"
                    onClick={() => setCategoryFilter(cat.code)}
                    className={`rounded-full px-3 py-1 text-xs font-bold transition ${
                      categoryFilter === cat.code
                        ? 'bg-[#761522] text-[#F5C16C]'
                        : 'border border-[#D8B96B] bg-white text-[#5E161E] hover:bg-[#FDF6DC]'
                    }`}
                  >
                    {cat.code} — {cat.name.split(' ').slice(0, 3).join(' ')}
                  </button>
                ))}
              </div>

              {/* Queue Table */}
              <div className="overflow-x-auto">
                <table className="w-full border-collapse text-left">
                  <thead>
                    <tr className="bg-[#761522] text-[#F5C16C]">
                      <th className="px-5 py-3.5 text-base font-bold">Number</th>
                      <th className="px-5 py-3.5 text-base font-bold">Name</th>
                      <th className="px-5 py-3.5 text-base font-bold">Concern</th>
                      <th className="px-5 py-3.5 text-base font-bold">Time</th>
                      <th className="px-5 py-3.5 text-right text-base font-bold">Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {displayedTickets.map((t, idx) => {
                      const isHighlighted =
                        t.status === 'CALLED' || t.status === 'SERVING' || idx === 0;
                      return (
                        <tr
                          key={t.id}
                          className={`border-b border-[#D8B96B] ${
                            isHighlighted ? 'bg-[#FBF0C9]' : 'bg-white hover:bg-[#FDF6DC]/50'
                          }`}
                        >
                          <td className="px-5 py-4 text-base font-bold text-[#5E161E]">
                            {formatQueueNum(t.queue_number)}
                          </td>
                          <td className="px-5 py-4 text-base font-medium text-[#5E161E]">
                            <div>{t.applicant_name}</div>
                            {t.email && <div className="text-xs text-[#8B6F4E]">{t.email}</div>}
                            {(t.barangay || t.city) && (
                              <div className="text-xs text-[#8B6F4E]">
                                {[t.barangay, t.city].filter(Boolean).join(', ')}
                              </div>
                            )}
                          </td>
                          <td className="px-5 py-4 text-sm font-medium text-[#5E161E]">
                            <div>{t.category_name}</div>
                            {t.purpose_notes && (
                              <div className="mt-0.5 text-xs italic text-[#8B6F4E]">
                                Others: {t.purpose_notes}
                              </div>
                            )}
                          </td>
                          <td className="px-5 py-4 text-base font-medium text-[#5E161E]">
                            {formatRowTime(t.called_at || t.created_at)}
                          </td>
                          <td className="px-5 py-4 text-right">
                            <div className="inline-flex gap-1.5">
                              <button
                                type="button"
                                title="Recall"
                                onClick={() => handleAction(() => api.recallTicket(t.queue_number))}
                                className="rounded-lg border border-[#D8B96B] bg-white p-1.5 text-[#761522] hover:bg-[#FDF6DC]"
                              >
                                <Megaphone className="h-3.5 w-3.5" />
                              </button>
                              <button
                                type="button"
                                title="Transfer to selected counter"
                                onClick={() =>
                                  handleAction(() =>
                                    api.transferTicket(t.queue_number, Number(selectedCounterId))
                                  )
                                }
                                className="rounded-lg border border-[#D8B96B] bg-white p-1.5 text-[#761522] hover:bg-[#FDF6DC]"
                              >
                                <ArrowRightLeft className="h-3.5 w-3.5" />
                              </button>
                              <button
                                type="button"
                                title="Skip / No-Show"
                                onClick={() => handleAction(() => api.skipTicket(t.queue_number))}
                                className="rounded-lg border border-[#D8B96B] bg-white p-1.5 text-amber-700 hover:bg-amber-50"
                              >
                                <SkipForward className="h-3.5 w-3.5" />
                              </button>
                              <button
                                type="button"
                                title="Complete"
                                onClick={() => handleAction(() => api.completeTicket(t.queue_number))}
                                className="rounded-lg border border-[#D8B96B] bg-white p-1.5 text-emerald-700 hover:bg-emerald-50"
                              >
                                <Check className="h-3.5 w-3.5" />
                              </button>
                            </div>
                          </td>
                        </tr>
                      );
                    })}

                    {Array.from({ length: fillerRowCount }).map((_, idx) => (
                      <tr key={`filler-${idx}`} className="border-b border-[#D8B96B] bg-white">
                        <td className="px-5 py-6" colSpan={5}>
                          &nbsp;
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}

          {activeTab === 'categories' && (
            <AdminCategoriesPanel
              categories={adminCategories}
              onRefresh={async () => {
                await Promise.all([loadCategories(), loadDashboard()]);
              }}
              onStatus={setStatusMessage}
            />
          )}

          {activeTab === 'monitor' && (
            <AdminMonitorPanel
              config={monitorConfig}
              onRefresh={async () => {
                await Promise.all([loadMonitorConfig(), loadDashboard()]);
              }}
              onStatus={setStatusMessage}
            />
          )}

          {activeTab === 'report' && (
            <div className="space-y-6">
              <div className="flex flex-wrap items-center justify-between gap-4">
                <div>
                  <h2 className="text-lg font-bold text-[#761522]">
                    DOLE Compliance &amp; Operational Summary
                  </h2>
                  <p className="text-sm text-[#755A55]">
                    Export daily/monthly queue logs and operational metrics generated by the Python Polars/Pandas pipeline.
                  </p>
                </div>
                <div className="flex gap-2.5">
                  <button
                    type="button"
                    onClick={() => handleDownloadReport('xlsx')}
                    className="inline-flex items-center gap-2 rounded-xl bg-[#761522] px-4 py-2.5 text-sm font-semibold text-white hover:bg-[#5E101B]"
                  >
                    <Download className="h-4 w-4 text-[#F5C16C]" />
                    Export Excel (.xlsx)
                  </button>
                  <button
                    type="button"
                    onClick={() => handleDownloadReport('csv')}
                    className="inline-flex items-center gap-2 rounded-xl bg-[#C49A28] px-4 py-2.5 text-sm font-semibold text-white hover:bg-[#AE861E]"
                  >
                    <Download className="h-4 w-4" />
                    Export CSV
                  </button>
                </div>
              </div>

              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                <div className="rounded-2xl border border-[#DFC98A] bg-[#FDF6DC] p-5">
                  <p className="text-xs font-bold uppercase tracking-wider text-[#8B6F4E]">
                    Waiting Now
                  </p>
                  <p className="mt-2 text-3xl font-black text-[#761522]">
                    {snapshot?.waitingCount ?? 0}
                  </p>
                </div>
                <div className="rounded-2xl border border-[#DFC98A] bg-[#FDF6DC] p-5">
                  <p className="text-xs font-bold uppercase tracking-wider text-[#8B6F4E]">
                    Completed Today
                  </p>
                  <p className="mt-2 text-3xl font-black text-[#761522]">
                    {metrics?.completed_tickets ?? snapshot?.completedCount ?? 0}
                  </p>
                </div>
                <div className="rounded-2xl border border-[#DFC98A] bg-[#FDF6DC] p-5">
                  <p className="text-xs font-bold uppercase tracking-wider text-[#8B6F4E]">
                    Avg Wait (min)
                  </p>
                  <p className="mt-2 text-3xl font-black text-[#761522]">
                    {metrics ? metrics.avg_wait_minutes : '—'}
                  </p>
                </div>
                <div className="rounded-2xl border border-[#DFC98A] bg-[#FDF6DC] p-5">
                  <p className="text-xs font-bold uppercase tracking-wider text-[#8B6F4E]">
                    Skip Rate (%)
                  </p>
                  <p className="mt-2 text-3xl font-black text-[#761522]">
                    {metrics ? `${metrics.skip_rate_pct}%` : '—'}
                  </p>
                </div>
              </div>
            </div>
          )}
        </main>
      </div>
    </div>
  );
}
