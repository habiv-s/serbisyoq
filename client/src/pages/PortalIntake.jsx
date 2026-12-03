import { useEffect, useMemo, useState } from 'react';
import { CheckCircle2, Clock, QrCode, Search } from 'lucide-react';
import { api } from '../services/api.js';
import { useSocket } from '../hooks/useSocket.js';
import { playTurnAlert } from '../utils/sound.js';
import { CustomerTurnModal } from '../components/CustomerTurnModal.jsx';
import { QueueTicketCard } from '../components/QueueTicketCard.jsx';

export default function PortalIntake() {
  const [categories, setCategories] = useState([]);
  const [selectedCode, setSelectedCode] = useState('');
  const [applicantName, setApplicantName] = useState('');
  const [phoneNumber, setPhoneNumber] = useState('');
  const [email, setEmail] = useState('');
  const [lookupNumber, setLookupNumber] = useState('');

  const [activeTicket, setActiveTicket] = useState(null);
  const [aheadCount, setAheadCount] = useState(0);
  const [liveOrder, setLiveOrder] = useState([]);
  const [notifications, setNotifications] = useState([]);
  const [turnAlert, setTurnAlert] = useState(null);
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    api
      .getCategories()
      .then((data) => {
        const list = data.categories || [];
        setCategories(list);
        if (list.length) {
          setSelectedCode(list[0].code);
        }
      })
      .catch((err) => setError(err.message));

    const savedTicket = localStorage.getItem('serbisyoq_ticket');
    if (savedTicket) {
      refreshTicket(savedTicket);
    }
  }, []);

  const selectedCategory = useMemo(
    () => categories.find((c) => c.code === selectedCode),
    [categories, selectedCode]
  );

  async function refreshTicket(queueNumber) {
    try {
      const data = await api.getTicketStatus(queueNumber);
      setActiveTicket(data.ticket);
      setAheadCount(data.aheadCount || 0);
      setLiveOrder(data.liveOrder || []);
      setNotifications(data.notifications || []);
      localStorage.setItem('serbisyoq_ticket', data.ticket.queue_number);
    } catch {
      localStorage.removeItem('serbisyoq_ticket');
    }
  }

  useSocket({
    ticketNumber: activeTicket?.queue_number,
    handlers: {
      'ticket:called': (payload) => {
        if (payload.queueNumber === activeTicket?.queue_number) {
          playTurnAlert({ vibrate: true });
          setTurnAlert(payload);
          refreshTicket(payload.queueNumber);
        }
      },
      'ticket:status_changed': () => {
        if (activeTicket?.queue_number) {
          refreshTicket(activeTicket.queue_number);
        }
      },
      'queue:created': () => {
        if (activeTicket?.queue_number) {
          refreshTicket(activeTicket.queue_number);
        }
      },
    },
  });

  async function handleSubmit(e) {
    e.preventDefault();
    setError('');
    setSubmitting(true);
    try {
      const data = await api.createTicket({
        categoryCode: selectedCode,
        applicantName,
        phoneNumber,
        email,
      });
      setActiveTicket(data.ticket);
      setNotifications(data.notifications || []);
      localStorage.setItem('serbisyoq_ticket', data.ticket.queue_number);
      await refreshTicket(data.ticket.queue_number);
      setApplicantName('');
      setPhoneNumber('');
      setEmail('');
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleLookup(e) {
    e.preventDefault();
    setError('');
    if (!lookupNumber.trim()) return;
    try {
      const data = await api.getTicketStatus(lookupNumber.trim());
      setActiveTicket(data.ticket);
      setAheadCount(data.aheadCount || 0);
      setLiveOrder(data.liveOrder || []);
      setNotifications(data.notifications || []);
      localStorage.setItem('serbisyoq_ticket', data.ticket.queue_number);
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <main className="mx-auto max-w-6xl px-4 py-8">
      <CustomerTurnModal alert={turnAlert} onDismiss={() => setTurnAlert(null)} />

      <div className="mb-8 flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <span className="inline-flex items-center gap-1.5 rounded-full bg-[#FDF6DC] px-3 py-1 text-xs font-semibold text-[#761522] border border-[#DFC98A]">
            <QrCode className="h-3.5 w-3.5" />
            PESO Public Ticketing Portal
          </span>
          <h1 className="mt-2 text-2xl font-bold text-slate-900 sm:text-3xl">
            Request a Queue Ticket
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Enter your details and choose a PESO transaction to receive instant SMS &amp; Gmail alerts and live queue tracking.
          </p>
        </div>

        <form onSubmit={handleLookup} className="flex gap-2">
          <input
            type="text"
            placeholder="Track ticket (e.g. J 001)"
            value={lookupNumber}
            onChange={(e) => setLookupNumber(e.target.value)}
            className="w-44 rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm focus:border-[#761522] focus:outline-none"
          />
          <button
            type="submit"
            className="inline-flex items-center gap-1 rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-100"
          >
            <Search className="h-4 w-4" />
            Track
          </button>
        </form>
      </div>

      {error && (
        <div className="mb-6 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
          {error}
        </div>
      )}

      <div className="grid gap-8 lg:grid-cols-12">
        <section className="lg:col-span-7">
          <form
            onSubmit={handleSubmit}
            className="space-y-5 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm"
          >
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="sm:col-span-2">
                <label className="block text-sm font-medium text-slate-700">Full Name / Company Name</label>
                <input
                  type="text"
                  required
                  value={applicantName}
                  onChange={(e) => setApplicantName(e.target.value)}
                  placeholder="Juan Dela Cruz"
                  className="mt-1 w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm focus:border-[#761522] focus:outline-none"
                />
              </div>

              <div>
                <label className="block text-sm font-medium text-slate-700">Contact Number</label>
                <input
                  type="tel"
                  required
                  value={phoneNumber}
                  onChange={(e) => setPhoneNumber(e.target.value)}
                  placeholder="09171234567 or +639171234567"
                  className="mt-1 w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm focus:border-[#761522] focus:outline-none"
                />
              </div>

              <div>
                <label className="block text-sm font-medium text-slate-700">Gmail Address</label>
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="juan.delacruz@gmail.com"
                  className="mt-1 w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm focus:border-[#761522] focus:outline-none"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-semibold uppercase tracking-wider text-slate-500">
                Reason for Service (Supported PESO Transactions)
              </label>
              <div className="mt-2 space-y-2">
                {categories.map((cat) => (
                  <button
                    key={cat.code}
                    type="button"
                    onClick={() => setSelectedCode(cat.code)}
                    className={`flex w-full items-start justify-between gap-3 rounded-xl border p-3.5 text-left transition ${
                      selectedCode === cat.code
                        ? 'border-[#761522] bg-[#FDF6DC]/70 ring-2 ring-[#761522]/15'
                        : 'border-slate-200 hover:border-slate-300'
                    }`}
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="rounded bg-[#761522] px-2 py-0.5 text-xs font-bold text-[#F5C16C]">
                          {cat.code}
                        </span>
                        <p className="text-sm font-bold text-slate-900">{cat.name}</p>
                      </div>
                      <p className="mt-1 flex items-center gap-1 text-xs font-medium text-slate-600">
                        <Clock className="h-3.5 w-3.5 text-[#C49A28]" />
                        Processing Time: {cat.processing_time_label}
                      </p>
                    </div>
                    {selectedCode === cat.code && (
                      <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-[#761522]" />
                    )}
                  </button>
                ))}
              </div>
            </div>

            {selectedCategory?.required_docs?.length > 0 && (
              <div className="rounded-xl border border-[#DFC98A] bg-[#FDF6DC]/60 p-4">
                <p className="text-xs font-semibold uppercase tracking-wider text-[#761522]">
                  Required Documents Checklist
                </p>
                <ul className="mt-2 space-y-1 text-sm text-slate-700">
                  {selectedCategory.required_docs.map((doc) => (
                    <li key={doc} className="flex items-center gap-2">
                      <span className="h-1.5 w-1.5 rounded-full bg-[#761522]" />
                      {doc}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            <button
              type="submit"
              disabled={submitting || !selectedCode}
              className="w-full rounded-xl bg-[#761522] px-5 py-3 text-sm font-semibold text-white shadow-sm hover:bg-[#5E101B] disabled:opacity-60"
            >
              {submitting ? 'Generating Ticket & Sending Alerts...' : 'Get Queue Ticket'}
            </button>
          </form>
        </section>

        <section className="lg:col-span-5">
          {activeTicket ? (
            <div className="space-y-4">
              <QueueTicketCard
                ticket={activeTicket}
                aheadCount={aheadCount}
                liveOrder={liveOrder}
                notifications={notifications}
                requiredDocs={activeTicket.required_docs || selectedCategory?.required_docs || []}
              />
              <button
                type="button"
                onClick={() => {
                  localStorage.removeItem('serbisyoq_ticket');
                  setActiveTicket(null);
                  setLiveOrder([]);
                  setNotifications([]);
                }}
                className="w-full rounded-xl border border-slate-200 bg-white px-4 py-2 text-xs font-medium text-slate-500 hover:bg-slate-100"
              >
                Clear Active Ticket
              </button>
            </div>
          ) : (
            <div className="rounded-2xl border border-dashed border-slate-300 bg-white/70 p-8 text-center">
              <p className="text-sm font-semibold text-slate-700">No Active Ticket</p>
              <p className="mt-1 text-xs text-slate-500">
                Submit the form to receive your ticket number via SMS &amp; Gmail and track your live queue position here.
              </p>
            </div>
          )}
        </section>
      </div>
    </main>
  );
}
