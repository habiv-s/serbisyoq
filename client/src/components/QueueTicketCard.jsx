import {
  CheckSquare,
  Clock,
  HeartHandshake,
  ListOrdered,
  Mail,
  MapPin,
  MessageSquare,
  Ticket,
} from 'lucide-react';
import { ExpandableCancelButton } from './ExpandableCancelButton.jsx';

const STATUS_BADGE = {
  WAITING: 'bg-amber-100 text-amber-800 border-amber-200',
  CALLED: 'bg-emerald-100 text-emerald-800 border-emerald-200',
  SERVING: 'bg-blue-100 text-blue-800 border-blue-200',
  SKIPPED: 'bg-rose-100 text-rose-800 border-rose-200',
  CANCELLED: 'bg-slate-200 text-slate-600 border-slate-300',
  COMPLETED: 'bg-emerald-100 text-emerald-900 border-emerald-300',
};

function formatFullAddress(ticket) {
  return [ticket.address_line, ticket.street, ticket.barangay, ticket.city]
    .map((p) => String(p || '').trim())
    .filter(Boolean)
    .join(', ');
}

export function QueueTicketCard({
  ticket,
  positionInLetter = 0,
  totalWaitingInLetter = 0,
  currentServingInLetter = null,
  liveOrder = [],
  notifications = [],
  requiredDocs = [],
  onRequestCancel = null,
  onStartNew = null,
}) {
  if (!ticket) return null;

  const badgeClass = STATUS_BADGE[ticket.status] || STATUS_BADGE.WAITING;
  const formattedNumber = String(ticket.queue_number || '').replace('-', ' ');
  const isCompleted = ticket.status === 'COMPLETED';
  const isCancelled = ticket.status === 'CANCELLED';
  const fullAddress = formatFullAddress(ticket);

  return (
    <div className="space-y-4">
      {/* Thank You Card when Queue is Done */}
      {isCompleted && (
        <div className="rounded-2xl border-2 border-emerald-400 bg-emerald-50 p-6 text-center shadow-sm">
          <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-full bg-emerald-600 text-white">
            <HeartHandshake className="h-7 w-7" />
          </div>
          <h3 className="mt-3 text-2xl font-extrabold text-emerald-950">
            Thank You for Visiting City PESO Carmona!
          </h3>
          <p className="mt-1.5 text-sm text-emerald-800">
            Your transaction for ticket <span className="font-bold">{formattedNumber}</span> (
            {ticket.category_name}) is now complete. Have a great day!
          </p>
          {onStartNew && (
            <button
              type="button"
              onClick={onStartNew}
              className="mt-4 rounded-xl bg-emerald-700 px-5 py-2.5 text-sm font-semibold text-white hover:bg-emerald-800"
            >
              Done — Return to Welcome Screen
            </button>
          )}
        </div>
      )}

      {/* Main Ticket Showcase */}
      <div className="rounded-2xl border border-[#DFC98A] bg-white p-6 shadow-sm">
        <div className="flex items-start justify-between gap-4 border-b border-slate-100 pb-5">
          <div>
            <span className="inline-flex items-center gap-1.5 rounded-md bg-[#FDF6DC] px-2.5 py-1 text-xs font-bold uppercase tracking-wider text-[#761522]">
              <Ticket className="h-3.5 w-3.5" />
              Letter {ticket.category_code} • {ticket.category_name}
            </span>
            <p className="mt-3 text-xs font-semibold uppercase tracking-widest text-slate-400">
              Your Queue Number
            </p>
            <h2 className="mt-0.5 text-5xl font-black tracking-tight text-[#761522]">
              {formattedNumber}
            </h2>
            <p className="mt-2 text-sm font-semibold text-slate-800">{ticket.applicant_name}</p>
            <p className="text-xs text-slate-500">
              {ticket.phone_number} {ticket.email ? `• ${ticket.email}` : ''}
              {ticket.date_of_birth
                ? ` • DOB: ${String(ticket.date_of_birth).slice(0, 10)}`
                : ''}
            </p>
            {fullAddress && (
              <p className="mt-1 flex items-center gap-1 text-xs text-slate-500">
                <MapPin className="h-3.5 w-3.5 shrink-0 text-[#761522]" />
                {fullAddress}
              </p>
            )}
            {ticket.purpose_notes && (
              <p className="mt-1 text-xs italic text-slate-600">
                Others / Specified Purpose: &ldquo;{ticket.purpose_notes}&rdquo;
              </p>
            )}
          </div>

          <div className="flex flex-col items-end gap-2">
            <span className={`rounded-full border px-3.5 py-1 text-xs font-bold ${badgeClass}`}>
              {ticket.status}
            </span>
            {onRequestCancel && ticket.status === 'WAITING' && !isCancelled && (
              <ExpandableCancelButton
                onClick={onRequestCancel}
                title="Cancel Ticket (Missing Documents)"
              />
            )}
          </div>
        </div>

        {/* Letter Position & Serving Metrics */}
        <div className="mt-5 grid gap-3 sm:grid-cols-3">
          <div className="rounded-xl border border-[#DFC98A]/60 bg-[#FDF6DC]/50 p-3.5">
            <div className="flex items-center gap-1 text-xs font-semibold text-[#755A55]">
              <Clock className="h-3.5 w-3.5 text-[#761522]" />
              Position in Letter {ticket.category_code}
            </div>
            <p className="mt-1 text-xl font-black text-[#761522]">
              {ticket.status === 'WAITING'
                ? `#${positionInLetter} of ${Math.max(positionInLetter, totalWaitingInLetter)}`
                : ticket.status}
            </p>
          </div>

          <div className="rounded-xl bg-slate-50 p-3.5">
            <div className="text-xs font-semibold text-slate-500">
              Now Serving (Letter {ticket.category_code})
            </div>
            <p className="mt-1 text-lg font-extrabold text-slate-900">
              {currentServingInLetter?.queue_number
                ? String(currentServingInLetter.queue_number).replace('-', ' ')
                : 'None called yet'}
            </p>
            {currentServingInLetter?.counter_label && (
              <p className="text-[11px] text-slate-500">{currentServingInLetter.counter_label}</p>
            )}
          </div>

          <div className="rounded-xl bg-slate-50 p-3.5">
            <div className="text-xs font-semibold text-slate-500">Est. Processing Time</div>
            <p className="mt-1 text-sm font-bold text-slate-900">
              {ticket.processing_time_label || 'Standard'}
            </p>
            <p className="mt-0.5 text-[11px] text-slate-500">
              {ticket.counter_label || 'Counter assigned when called'}
            </p>
          </div>
        </div>

        {/* Live Queue Order on this Letter */}
        {liveOrder.length > 0 && (
          <div className="mt-5">
            <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-500">
              <ListOrdered className="h-3.5 w-3.5" />
              Live Queue Line for Letter {ticket.category_code}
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
                        ? 'border-[#761522] bg-[#761522] text-[#F5C16C]'
                        : isServing
                          ? 'border-emerald-300 bg-emerald-50 text-emerald-800'
                          : 'border-slate-200 bg-slate-50 text-slate-700'
                    }`}
                  >
                    {String(item.queue_number).replace('-', ' ')}
                    {isMine ? ' (You)' : isServing ? ' • Serving' : ''}
                  </span>
                );
              })}
            </div>
          </div>
        )}

        {/* Required Documents for this Purpose */}
        {requiredDocs.length > 0 && (
          <div className="mt-5 rounded-xl border border-[#DFC98A] bg-[#FDF6DC]/50 p-4">
            <h3 className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-[#761522]">
              <CheckSquare className="h-3.5 w-3.5" />
              Citizen&apos;s Charter Documentary Requirements &amp; Issuing Offices
            </h3>
            <ul className="mt-2.5 space-y-1.5">
              {requiredDocs.map((doc) => (
                <li key={doc} className="flex items-start gap-2 text-xs leading-relaxed text-slate-800 sm:text-sm">
                  <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-[#761522]" />
                  <span>{doc}</span>
                </li>
              ))}
            </ul>
          </div>
        )}

        {/* Predefined SNS (SMS) & Email Notifications Sent */}
        {notifications.length > 0 && (
          <div className="mt-5 border-t border-slate-100 pt-4">
            <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-500">
              <MessageSquare className="h-3.5 w-3.5" />
              SNS (SMS) &amp; Email Notifications Sent
            </h3>
            <div className="mt-2.5 space-y-2.5">
              {notifications.map((n) => (
                <div
                  key={n.id}
                  className="rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs text-slate-700"
                >
                  <div className="flex items-center justify-between font-bold text-slate-800">
                    <span className="inline-flex items-center gap-1.5">
                      {n.channel === 'EMAIL_NOTIFICATION' ? (
                        <Mail className="h-3.5 w-3.5 text-[#761522]" />
                      ) : (
                        <MessageSquare className="h-3.5 w-3.5 text-emerald-700" />
                      )}
                      {n.channel === 'EMAIL_NOTIFICATION'
                        ? 'Email Notification'
                        : n.channel === 'SMS_NOTIFICATION'
                          ? 'SNS / SMS Notification'
                          : 'Browser Turn Pop-Up'}{' '}
                      ({n.event_type})
                    </span>
                    <span className="rounded bg-emerald-100 px-2 py-0.5 text-[10px] font-bold text-emerald-800">
                      {n.delivery_status}
                    </span>
                  </div>
                  <p className="mt-1.5 whitespace-pre-line leading-relaxed text-slate-600">
                    {n.message_body}
                  </p>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
