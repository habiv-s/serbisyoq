import { CheckSquare, Clock, ListOrdered, Mail, MessageSquare, Ticket } from 'lucide-react';

const STATUS_BADGE = {
  WAITING: 'bg-amber-100 text-amber-800 border-amber-200',
  CALLED: 'bg-emerald-100 text-emerald-800 border-emerald-200',
  SERVING: 'bg-blue-100 text-blue-800 border-blue-200',
  SKIPPED: 'bg-rose-100 text-rose-800 border-rose-200',
  COMPLETED: 'bg-slate-200 text-slate-700 border-slate-300',
};

export function QueueTicketCard({
  ticket,
  aheadCount = 0,
  liveOrder = [],
  notifications = [],
  requiredDocs = [],
}) {
  if (!ticket) return null;

  const badgeClass = STATUS_BADGE[ticket.status] || STATUS_BADGE.WAITING;
  const formattedNumber = String(ticket.queue_number || '').replace('-', ' ');

  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
      <div className="flex items-start justify-between gap-4 border-b border-slate-100 pb-4">
        <div>
          <span className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-[#761522]">
            <Ticket className="h-4 w-4" />
            {ticket.category_name || ticket.category_code}
          </span>
          <h2 className="mt-1 text-4xl font-black tracking-tight text-slate-900">
            {formattedNumber}
          </h2>
          <p className="mt-1 text-sm font-medium text-slate-700">{ticket.applicant_name}</p>
          {ticket.email && <p className="text-xs text-slate-500">{ticket.email}</p>}
        </div>
        <span className={`rounded-full border px-3 py-1 text-xs font-bold ${badgeClass}`}>
          {ticket.status}
        </span>
      </div>

      <div className="mt-4 grid grid-cols-3 gap-2.5 text-sm">
        <div className="rounded-xl bg-slate-50 p-3">
          <div className="flex items-center gap-1 text-[11px] text-slate-500">
            <Clock className="h-3.5 w-3.5" />
            Position
          </div>
          <p className="mt-1 text-lg font-bold text-slate-900">
            {ticket.status === 'WAITING' ? `#${aheadCount + 1}` : ticket.status}
          </p>
        </div>
        <div className="rounded-xl bg-slate-50 p-3">
          <div className="text-[11px] text-slate-500">Est. Processing</div>
          <p className="mt-1 text-xs font-bold text-slate-900">
            {ticket.processing_time_label || 'Standard'}
          </p>
        </div>
        <div className="rounded-xl bg-slate-50 p-3">
          <div className="text-[11px] text-slate-500">Counter</div>
          <p className="mt-1 text-xs font-bold text-slate-900">
            {ticket.counter_label || 'Pending'}
          </p>
        </div>
      </div>

      {liveOrder.length > 0 && (
        <div className="mt-5">
          <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-500">
            <ListOrdered className="h-3.5 w-3.5" />
            Live Queue Order ({ticket.category_code})
          </h3>
          <div className="mt-2 flex flex-wrap gap-1.5">
            {liveOrder.map((item) => {
              const isMine = item.queue_number === ticket.queue_number;
              const isServing = item.status === 'CALLED' || item.status === 'SERVING';
              return (
                <span
                  key={item.queue_number}
                  className={`rounded-lg border px-2.5 py-1 text-xs font-bold ${
                    isMine
                      ? 'border-[#761522] bg-[#761522] text-white'
                      : isServing
                        ? 'border-emerald-300 bg-emerald-50 text-emerald-800'
                        : 'border-slate-200 bg-slate-50 text-slate-700'
                  }`}
                >
                  {String(item.queue_number).replace('-', ' ')}
                  {isServing ? ' • Serving' : ''}
                </span>
              );
            })}
          </div>
        </div>
      )}

      {requiredDocs.length > 0 && (
        <div className="mt-5">
          <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-500">
            <CheckSquare className="h-3.5 w-3.5" />
            Required Documents Checklist
          </h3>
          <ul className="mt-2 space-y-1.5">
            {requiredDocs.map((doc) => (
              <li key={doc} className="flex items-center gap-2 text-sm text-slate-700">
                <span className="h-1.5 w-1.5 rounded-full bg-[#761522]" />
                {doc}
              </li>
            ))}
          </ul>
        </div>
      )}

      {notifications.length > 0 && (
        <div className="mt-5 border-t border-slate-100 pt-4">
          <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-500">
            <MessageSquare className="h-3.5 w-3.5" />
            Automated Text &amp; Email Alerts
          </h3>
          <div className="mt-2 space-y-2">
            {notifications.map((n) => (
              <div
                key={n.id}
                className="rounded-xl border border-slate-100 bg-slate-50 p-2.5 text-xs text-slate-700"
              >
                <div className="flex items-center justify-between font-semibold text-slate-800">
                  <span className="inline-flex items-center gap-1">
                    {n.channel === 'EMAIL_NOTIFICATION' ? (
                      <Mail className="h-3 w-3 text-[#761522]" />
                    ) : (
                      <MessageSquare className="h-3 w-3 text-emerald-700" />
                    )}
                    {n.channel === 'EMAIL_NOTIFICATION' ? 'Gmail' : n.channel === 'SMS_NOTIFICATION' ? 'SMS' : 'Pop-Up'} •{' '}
                    {n.event_type}
                  </span>
                  <span className="rounded bg-blue-100 px-1.5 py-0.5 text-[10px] text-blue-800">
                    {n.delivery_status}
                  </span>
                </div>
                <p className="mt-1 text-slate-600">{n.message_body}</p>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
