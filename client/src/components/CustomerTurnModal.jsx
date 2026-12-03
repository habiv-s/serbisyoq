import { BellRing, CheckCircle2 } from 'lucide-react';

export function CustomerTurnModal({ alert, onDismiss }) {
  if (!alert) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/80 p-4 backdrop-blur-sm">
      <div className="w-full max-w-md rounded-3xl border-4 border-emerald-400 bg-white p-8 text-center shadow-2xl animate-bounce-once">
        <div className="mx-auto mb-4 flex h-16 w-16 items-center justify-center rounded-full bg-emerald-100 text-emerald-600">
          <BellRing className="h-9 w-9 animate-pulse" />
        </div>
        <p className="text-xs font-bold uppercase tracking-widest text-emerald-600">
          Now Calling
        </p>
        <h2 className="mt-2 text-5xl font-black tracking-tight text-slate-900">
          {alert.queueNumber}
        </h2>
        <p className="mt-3 rounded-xl bg-emerald-50 px-4 py-3 text-lg font-semibold text-emerald-900">
          {alert.counter}
        </p>
        <p className="mt-3 text-sm text-slate-600">
          {alert.message || 'It is your turn! Please proceed to your assigned counter.'}
        </p>
        {alert.staff && (
          <p className="mt-1 text-xs text-slate-400">Assisted by: {alert.staff}</p>
        )}
        <button
          type="button"
          onClick={onDismiss}
          className="mt-6 inline-flex w-full items-center justify-center gap-2 rounded-xl bg-emerald-600 px-5 py-3.5 text-sm font-semibold text-white shadow-sm hover:bg-emerald-700"
        >
          <CheckCircle2 className="h-4 w-4" />
          I&apos;m On My Way
        </button>
      </div>
    </div>
  );
}
