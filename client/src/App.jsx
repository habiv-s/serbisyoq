import { Link, Navigate, Route, Routes, useLocation } from 'react-router-dom';
import PortalIntake from './pages/PortalIntake.jsx';
import PublicMonitor from './pages/PublicMonitor.jsx';
import AdminDashboard from './pages/AdminDashboard.jsx';

export default function App() {
  const location = useLocation();
  const isStandalone =
    location.pathname.startsWith('/monitor') || location.pathname.startsWith('/admin');

  return (
    <div className={isStandalone ? 'min-h-screen bg-white text-slate-900' : 'min-h-screen bg-slate-50 text-slate-900'}>
      {!isStandalone && (
        <header className="border-b border-slate-200 bg-white">
          <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-3">
            <Link to="/portal" className="flex items-center gap-2">
              <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-blue-600 text-sm font-black text-white">
                SQ
              </span>
              <div>
                <span className="font-bold tracking-tight text-slate-900">SerbisyoQ</span>
                <span className="ml-2 hidden text-xs text-slate-500 sm:inline">
                  PESO Digital Queue System
                </span>
              </div>
            </Link>
            <nav className="flex items-center gap-2 text-sm font-medium">
              <Link
                to="/portal"
                className="rounded-lg px-3 py-1.5 text-slate-600 hover:bg-slate-100 hover:text-slate-900"
              >
                Applicant Portal
              </Link>
              <Link
                to="/monitor"
                className="rounded-lg px-3 py-1.5 text-slate-600 hover:bg-slate-100 hover:text-slate-900"
              >
                TV Monitor
              </Link>
              <Link
                to="/admin"
                className="rounded-lg bg-slate-900 px-3 py-1.5 text-white hover:bg-slate-800"
              >
                Staff Admin
              </Link>
            </nav>
          </div>
        </header>
      )}

      <Routes>
        <Route path="/" element={<Navigate to="/portal" replace />} />
        <Route path="/portal" element={<PortalIntake />} />
        <Route path="/monitor" element={<PublicMonitor />} />
        <Route path="/admin" element={<AdminDashboard />} />
      </Routes>
    </div>
  );
}
