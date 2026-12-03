import { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  CheckSquare,
  Clock,
  FileCheck2,
  Mail,
  MessageSquare,
  Search,
  Send,
  Sparkles,
  Ticket,
} from 'lucide-react';
import { api } from '../services/api.js';
import { useSocket } from '../hooks/useSocket.js';
import { playTurnAlert } from '../utils/sound.js';
import { categorizePurposeClient } from '../utils/purposeCategorizer.js';
import { CustomerTurnModal } from '../components/CustomerTurnModal.jsx';
import { QueueTicketCard } from '../components/QueueTicketCard.jsx';
import { ExpandableCancelButton } from '../components/ExpandableCancelButton.jsx';

const PHONE_REGEX = /^(\+639|639|09)\d{9}$/;
const EMAIL_REGEX = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export default function PortalIntake() {
  // Top-level tabs: 'apply' | 'search'
  const [activeTab, setActiveTab] = useState('apply');

  // Application Form multi-step state: 'welcome' | 'form' | 'confirm' | 'ticket'
  const [step, setStep] = useState('welcome');

  // Categories loaded from backend
  const [categories, setCategories] = useState([]);

  // Form inputs
  const [applicantName, setApplicantName] = useState('');
  const [dateOfBirth, setDateOfBirth] = useState('');
  const [phoneNumber, setPhoneNumber] = useState('');
  const [addressLine, setAddressLine] = useState('');
  const [street, setStreet] = useState('');
  const [barangay, setBarangay] = useState('');
  const [city, setCity] = useState('Carmona');
  const [email, setEmail] = useState('');
  const [purposeChoice, setPurposeChoice] = useState(''); // category code OR 'OTHERS'
  const [otherPurposeText, setOtherPurposeText] = useState('');

  // Confirmation / Cancel dialog state: null | 'cancel_form' | 'cancel_ticket'
  const [cancelModalMode, setCancelModalMode] = useState(null);

  // Active generated ticket state (Tab 1)
  const [activeTicketData, setActiveTicketData] = useState(null);

  // Search Queue Number state (Tab 2)
  const [searchInput, setSearchInput] = useState('');
  const [searchedTicketData, setSearchedTicketData] = useState(null);
  const [searching, setSearching] = useState(false);

  // Shared UI feedback
  const [turnAlert, setTurnAlert] = useState(null);
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    api
      .getCategories()
      .then((data) => {
        const list = data.categories || [];
        setCategories(list);
        const primary = list.filter((c) => c.code !== 'O');
        if (primary.length > 0) {
          setPurposeChoice(primary[0].code);
        } else if (list.length > 0) {
          setPurposeChoice(list[0].code);
        }
      })
      .catch((err) => setError(err.message));

    const savedTicket = localStorage.getItem('serbisyoq_ticket');
    if (savedTicket) {
      loadActiveTicket(savedTicket, false);
    }
  }, []);

  // All 9 Carmona PESO Citizen's Charter services (exclude 'O' since 'OTHERS' is its own explicit option)
  const selectablePurposes = useMemo(
    () => categories.filter((c) => c.code !== 'O'),
    [categories]
  );

  // Automatic Categorizer for Purpose when "Others:" is chosen
  const resolvedCategoryCode = useMemo(() => {
    if (purposeChoice === 'OTHERS') {
      return categorizePurposeClient(otherPurposeText, categories);
    }
    return purposeChoice;
  }, [purposeChoice, otherPurposeText, categories]);

  const resolvedCategory = useMemo(
    () => categories.find((c) => c.code === resolvedCategoryCode) || null,
    [categories, resolvedCategoryCode]
  );

  async function loadActiveTicket(queueNumber, switchToTicketStep = true) {
    try {
      const data = await api.getTicketStatus(queueNumber);
      setActiveTicketData(data);
      localStorage.setItem('serbisyoq_ticket', data.ticket.queue_number);
      if (switchToTicketStep) {
        setStep('ticket');
      }
    } catch {
      localStorage.removeItem('serbisyoq_ticket');
    }
  }

  async function refreshSearchedTicket(queueNumber) {
    try {
      const data = await api.getTicketStatus(queueNumber);
      setSearchedTicketData(data);
    } catch {
      // ignore background refresh error
    }
  }

  const trackedSocketTicket =
    activeTab === 'search'
      ? searchedTicketData?.ticket?.queue_number
      : activeTicketData?.ticket?.queue_number;

  useSocket({
    ticketNumber: trackedSocketTicket,
    handlers: {
      'ticket:called': (payload) => {
        if (payload.queueNumber === activeTicketData?.ticket?.queue_number) {
          playTurnAlert({ vibrate: true });
          setTurnAlert(payload);
          loadActiveTicket(payload.queueNumber, false);
        }
        if (payload.queueNumber === searchedTicketData?.ticket?.queue_number) {
          refreshSearchedTicket(payload.queueNumber);
        }
      },
      'ticket:status_changed': () => {
        if (activeTicketData?.ticket?.queue_number) {
          loadActiveTicket(activeTicketData.ticket.queue_number, false);
        }
        if (searchedTicketData?.ticket?.queue_number) {
          refreshSearchedTicket(searchedTicketData.ticket.queue_number);
        }
      },
      'queue:created': () => {
        if (activeTicketData?.ticket?.queue_number) {
          loadActiveTicket(activeTicketData.ticket.queue_number, false);
        }
        if (searchedTicketData?.ticket?.queue_number) {
          refreshSearchedTicket(searchedTicketData.ticket.queue_number);
        }
      },
    },
  });

  function clearFormInputs() {
    setApplicantName('');
    setDateOfBirth('');
    setPhoneNumber('');
    setAddressLine('');
    setStreet('');
    setBarangay('');
    setCity('Carmona');
    setEmail('');
    setOtherPurposeText('');
  }

  function handleSubmitForm(e) {
    e.preventDefault();
    setError('');

    if (applicantName.trim().length < 2) {
      setError('Please enter your full name.');
      return;
    }
    const cleanPhone = phoneNumber.replace(/[^\d+]/g, '');
    if (!PHONE_REGEX.test(cleanPhone)) {
      setError('Please enter a valid Philippine mobile number (e.g. 09171234567 or +639171234567).');
      return;
    }
    if (!EMAIL_REGEX.test(email.trim())) {
      setError('Please enter a valid email address.');
      return;
    }
    if (!addressLine.trim() || !street.trim() || !barangay.trim() || !city.trim()) {
      setError('Please complete your Address, Street, Barangay, and City.');
      return;
    }
    if (purposeChoice === 'OTHERS' && otherPurposeText.trim().length < 3) {
      setError('Please specify your purpose under "Others" so we can categorize your request.');
      return;
    }

    setStep('confirm');
  }

  async function handleConfirmAndGenerateTicket() {
    setError('');
    setSubmitting(true);
    try {
      const created = await api.createTicket({
        categoryCode: purposeChoice === 'OTHERS' ? 'AUTO' : resolvedCategoryCode,
        applicantName: applicantName.trim(),
        dateOfBirth: dateOfBirth.trim(),
        phoneNumber: phoneNumber.replace(/[^\d+]/g, ''),
        email: email.trim().toLowerCase(),
        addressLine: addressLine.trim(),
        street: street.trim(),
        barangay: barangay.trim(),
        city: city.trim(),
        purposeNotes: purposeChoice === 'OTHERS' ? otherPurposeText.trim() : '',
      });
      await loadActiveTicket(created.ticket.queue_number, true);
      clearFormInputs();
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleConfirmCancellation() {
    const mode = cancelModalMode;
    setCancelModalMode(null);
    setError('');

    if (mode === 'cancel_form') {
      clearFormInputs();
      setStep('welcome');
      return;
    }

    if (mode === 'cancel_ticket' && activeTicketData?.ticket?.queue_number) {
      try {
        await api.cancelApplicantTicket(activeTicketData.ticket.queue_number);
        localStorage.removeItem('serbisyoq_ticket');
        setActiveTicketData(null);
        setStep('welcome');
      } catch (err) {
        setError(err.message);
      }
    }
  }

  async function handleSearchQueue(e) {
    e.preventDefault();
    setError('');
    if (!searchInput.trim()) return;
    setSearching(true);
    try {
      const data = await api.getTicketStatus(searchInput.trim());
      setSearchedTicketData(data);
    } catch (err) {
      setSearchedTicketData(null);
      setError(err.message);
    } finally {
      setSearching(false);
    }
  }

  function resetToWelcome() {
    localStorage.removeItem('serbisyoq_ticket');
    setActiveTicketData(null);
    setStep('welcome');
  }

  return (
    <main className="mx-auto max-w-4xl px-4 py-8">
      <CustomerTurnModal alert={turnAlert} onDismiss={() => setTurnAlert(null)} />

      {/* Cancellation Confirmation Modal */}
      {cancelModalMode && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/70 p-4 backdrop-blur-sm">
          <div className="w-full max-w-md rounded-2xl border border-[#DFC98A] bg-white p-6 shadow-2xl">
            <div className="flex items-center gap-3 text-amber-700">
              <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-amber-100">
                <AlertTriangle className="h-6 w-6" />
              </div>
              <h3 className="text-lg font-bold text-slate-900">Confirm Cancellation?</h3>
            </div>
            <p className="mt-3 text-sm text-slate-600">
              {cancelModalMode === 'cancel_form'
                ? 'Are you sure you want to cancel your application? Choose Confirm if you noticed you do not have all required documents yet.'
                : `Are you sure you want to cancel Ticket ${String(
                    activeTicketData?.ticket?.queue_number || ''
                  ).replace('-', ' ')}? Your slot will be removed from the waiting line so you can return once your documents are ready.`}
            </p>
            <div className="mt-6 flex justify-end gap-2.5">
              <button
                type="button"
                onClick={() => setCancelModalMode(null)}
                className="rounded-xl border border-slate-300 bg-white px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-100"
              >
                Keep Application
              </button>
              <button
                type="button"
                onClick={handleConfirmCancellation}
                className="rounded-xl bg-rose-600 px-4 py-2 text-sm font-semibold text-white hover:bg-rose-700"
              >
                Confirm Cancel
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Top Navigation Tabs: Application Form | Search Queue Number */}
      <div className="mb-7 grid grid-cols-2 gap-2 rounded-2xl border border-[#DFC98A] bg-[#FDF6DC] p-1.5 shadow-sm">
        <button
          type="button"
          onClick={() => {
            setError('');
            setActiveTab('apply');
          }}
          className={`flex items-center justify-center gap-2 rounded-xl px-4 py-3 text-sm font-bold transition sm:text-base ${
            activeTab === 'apply'
              ? 'bg-[#761522] text-[#F5C16C] shadow-sm'
              : 'text-[#761522] hover:bg-[#F5E8B8]'
          }`}
        >
          <Ticket className="h-4 w-4" />
          Application Form
        </button>
        <button
          type="button"
          onClick={() => {
            setError('');
            setActiveTab('search');
          }}
          className={`flex items-center justify-center gap-2 rounded-xl px-4 py-3 text-sm font-bold transition sm:text-base ${
            activeTab === 'search'
              ? 'bg-[#761522] text-[#F5C16C] shadow-sm'
              : 'text-[#761522] hover:bg-[#F5E8B8]'
          }`}
        >
          <Search className="h-4 w-4" />
          Search Queue Number
        </button>
      </div>

      {error && (
        <div className="mb-6 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm font-medium text-rose-700">
          {error}
        </div>
      )}

      {/* =====================================================================
          TAB 1: APPLICATION FORM (Welcome -> Form -> Confirm -> Ticket Showcase)
         ===================================================================== */}
      {activeTab === 'apply' && (
        <>
          {/* STEP 1: WELCOME MESSAGE + GET TICKET BUTTON */}
          {step === 'welcome' && (
            <section className="overflow-hidden rounded-3xl border border-[#DFC98A] bg-white shadow-sm">
              <div className="bg-[#761522] px-8 py-8 text-center text-white">
                <span className="inline-block rounded-full bg-white/15 px-3.5 py-1 text-xs font-bold uppercase tracking-widest text-[#F5C16C]">
                  Office of the City PESO Manager • Carmona, Cavite
                </span>
                <h1 className="mt-3 text-3xl font-black tracking-tight sm:text-4xl">
                  Welcome to SerbisyoQ
                </h1>
                <p className="mx-auto mt-2 max-w-xl text-sm text-white/90 sm:text-base">
                  Digital queue management for Carmona City PESO Citizen&apos;s Charter (2026) external services—with instant document checklists and SNS &amp; Email notifications.
                </p>
              </div>

              <div className="p-8">
                <div className="grid gap-4 sm:grid-cols-3">
                  <div className="rounded-2xl border border-[#DFC98A]/70 bg-[#FDF6DC]/50 p-4">
                    <p className="text-xs font-bold uppercase text-[#761522]">1. Fill Out Form</p>
                    <p className="mt-1 text-xs text-slate-600">
                      Enter your Name, Date of Birth, Contact Number, Complete Address, Email, and Purpose of Visit.
                    </p>
                  </div>
                  <div className="rounded-2xl border border-[#DFC98A]/70 bg-[#FDF6DC]/50 p-4">
                    <p className="text-xs font-bold uppercase text-[#761522]">
                      2. Check Citizen&apos;s Charter Docs
                    </p>
                    <p className="mt-1 text-xs text-slate-600">
                      Review the exact documentary requirements &amp; issuing offices—or cancel if you need time to prepare them.
                    </p>
                  </div>
                  <div className="rounded-2xl border border-[#DFC98A]/70 bg-[#FDF6DC]/50 p-4">
                    <p className="text-xs font-bold uppercase text-[#761522]">3. Get Ticket &amp; Alerts</p>
                    <p className="mt-1 text-xs text-slate-600">
                      Receive your queue number and full document list via SNS (SMS) &amp; Email.
                    </p>
                  </div>
                </div>

                <div className="mt-8 flex flex-col items-center justify-center gap-3 sm:flex-row">
                  <button
                    type="button"
                    onClick={() => setStep('form')}
                    className="inline-flex w-full items-center justify-center gap-2 rounded-2xl bg-[#761522] px-8 py-4 text-base font-bold text-white shadow-md hover:bg-[#5E101B] sm:w-auto"
                  >
                    <Ticket className="h-5 w-5 text-[#F5C16C]" />
                    Get Ticket
                    <ArrowRight className="h-5 w-5" />
                  </button>

                  {activeTicketData?.ticket && (
                    <button
                      type="button"
                      onClick={() => setStep('ticket')}
                      className="inline-flex w-full items-center justify-center gap-2 rounded-2xl border-2 border-[#C49A28] bg-[#FDF6DC] px-6 py-3.5 text-sm font-bold text-[#761522] hover:bg-[#F5E8B8] sm:w-auto"
                    >
                      View Active Ticket (
                      {String(activeTicketData.ticket.queue_number).replace('-', ' ')})
                    </button>
                  )}
                </div>
              </div>
            </section>
          )}

          {/* STEP 2: APPLICATION FORM */}
          {step === 'form' && (
            <section className="rounded-2xl border border-[#DFC98A] bg-white p-6 shadow-sm sm:p-8">
              <div className="mb-6 flex items-center justify-between border-b border-slate-100 pb-4">
                <div>
                  <h2 className="text-xl font-bold text-[#761522]">PESO Application Form</h2>
                  <p className="text-xs text-slate-500">
                    City PESO Carmona, Cavite — Citizen&apos;s Charter (2026) Service Intake
                  </p>
                </div>
                <ExpandableCancelButton
                  onClick={() => setCancelModalMode('cancel_form')}
                  title="Cancel Application"
                />
              </div>

              <form onSubmit={handleSubmitForm} className="space-y-5">
                {/* Personal & Contact Info */}
                <div className="grid gap-4 sm:grid-cols-12">
                  <div className="sm:col-span-8">
                    <label className="block text-sm font-semibold text-slate-700">
                      Name <span className="font-normal text-slate-400">(Full Name / Company)</span>
                    </label>
                    <input
                      type="text"
                      required
                      value={applicantName}
                      onChange={(e) => setApplicantName(e.target.value)}
                      placeholder="e.g. Juan M. Dela Cruz"
                      className="mt-1 w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm focus:border-[#761522] focus:outline-none"
                    />
                  </div>

                  <div className="sm:col-span-4">
                    <label className="block text-sm font-semibold text-slate-700">
                      Date of Birth <span className="font-normal text-slate-400">(Optional)</span>
                    </label>
                    <input
                      type="date"
                      value={dateOfBirth}
                      onChange={(e) => setDateOfBirth(e.target.value)}
                      className="mt-1 w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm focus:border-[#761522] focus:outline-none"
                    />
                  </div>
                </div>

                <div className="grid gap-4 sm:grid-cols-2">
                  <div>
                    <label className="block text-sm font-semibold text-slate-700">
                      Contact Number
                    </label>
                    <input
                      type="tel"
                      required
                      value={phoneNumber}
                      onChange={(e) => setPhoneNumber(e.target.value)}
                      placeholder="e.g. 09171234567"
                      className="mt-1 w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm focus:border-[#761522] focus:outline-none"
                    />
                  </div>

                  <div>
                    <label className="block text-sm font-semibold text-slate-700">
                      Email Address
                    </label>
                    <input
                      type="email"
                      required
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      placeholder="e.g. juan.delacruz@gmail.com"
                      className="mt-1 w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm focus:border-[#761522] focus:outline-none"
                    />
                  </div>
                </div>

                {/* Complete Address: Address, Street, Barangay, City */}
                <div className="rounded-2xl border border-slate-200 bg-slate-50/70 p-4">
                  <p className="text-xs font-bold uppercase tracking-wider text-[#761522]">
                    Complete Address
                  </p>
                  <div className="mt-3 grid gap-3 sm:grid-cols-2">
                    <div>
                      <label className="block text-xs font-semibold text-slate-600">
                        Address (House / Unit / Blk &amp; Lot)
                      </label>
                      <input
                        type="text"
                        required
                        value={addressLine}
                        onChange={(e) => setAddressLine(e.target.value)}
                        placeholder="e.g. Blk 4 Lot 12 Phase 2"
                        className="mt-1 w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm focus:border-[#761522] focus:outline-none"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-semibold text-slate-600">Street</label>
                      <input
                        type="text"
                        required
                        value={street}
                        onChange={(e) => setStreet(e.target.value)}
                        placeholder="e.g. J.M. Loyola Street"
                        className="mt-1 w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm focus:border-[#761522] focus:outline-none"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-semibold text-slate-600">Barangay</label>
                      <input
                        type="text"
                        required
                        value={barangay}
                        onChange={(e) => setBarangay(e.target.value)}
                        placeholder="e.g. Brgy. Maduya"
                        className="mt-1 w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm focus:border-[#761522] focus:outline-none"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-semibold text-slate-600">
                        City / Municipality
                      </label>
                      <input
                        type="text"
                        required
                        value={city}
                        onChange={(e) => setCity(e.target.value)}
                        placeholder="e.g. Carmona, Cavite"
                        className="mt-1 w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm focus:border-[#761522] focus:outline-none"
                      />
                    </div>
                  </div>
                </div>

                {/* Purpose of Visit (9 Carmona PESO External Services + Others:) */}
                <div>
                  <label className="block text-sm font-semibold text-slate-700">
                    Purpose of Visit <span className="font-normal text-slate-400">(PESO External Services)</span>
                  </label>
                  <select
                    value={purposeChoice}
                    onChange={(e) => setPurposeChoice(e.target.value)}
                    className="mt-1 w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm font-medium text-slate-800 focus:border-[#761522] focus:outline-none"
                  >
                    {selectablePurposes.map((cat, index) => (
                      <option key={cat.code} value={cat.code}>
                        {index + 1}. {cat.name} [{cat.code}]
                      </option>
                    ))}
                    <option value="OTHERS">Others: (Please specify)</option>
                  </select>
                </div>

                {purposeChoice === 'OTHERS' && (
                  <div className="rounded-2xl border border-[#DFC98A] bg-[#FDF6DC]/60 p-4">
                    <label className="block text-xs font-bold uppercase tracking-wider text-[#761522]">
                      Others: Please Specify Your Purpose of Visit
                    </label>
                    <textarea
                      rows={3}
                      required
                      value={otherPurposeText}
                      onChange={(e) => setOtherPurposeText(e.target.value)}
                      placeholder="e.g. Applying for DOLE-SPES summer job, distressed OFW assistance, unpaid wages complaint..."
                      className="mt-1.5 w-full rounded-xl border border-[#D8B96B] bg-white px-3.5 py-2 text-sm text-slate-800 focus:border-[#761522] focus:outline-none"
                    />

                    {resolvedCategory && (
                      <div className="mt-3 flex items-start gap-2.5 rounded-xl border border-[#DFC98A] bg-white p-3">
                        <Sparkles className="mt-0.5 h-4 w-4 shrink-0 text-[#C49A28]" />
                        <div className="text-xs">
                          <span className="font-bold text-[#761522]">
                            Automatic Categorizer:{' '}
                          </span>
                          <span className="rounded bg-[#761522] px-1.5 py-0.5 font-bold text-[#F5C16C]">
                            Letter {resolvedCategory.code}
                          </span>{' '}
                          <span className="font-semibold text-slate-800">
                            {resolvedCategory.name}
                          </span>
                        </div>
                      </div>
                    )}
                  </div>
                )}

                {/* Citizen's Charter Documentary Requirements & Issuing Offices Preview */}
                {resolvedCategory?.required_docs?.length > 0 && (
                  <div className="rounded-2xl border border-[#DFC98A] bg-[#FDF6DC]/50 p-4">
                    <p className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-[#761522]">
                      <CheckSquare className="h-3.5 w-3.5" />
                      Documentary Requirements &amp; Issuing Offices ({resolvedCategory.name})
                    </p>
                    <ul className="mt-2.5 space-y-1.5 text-xs leading-relaxed text-slate-800 sm:text-sm">
                      {resolvedCategory.required_docs.map((doc) => (
                        <li key={doc} className="flex items-start gap-2">
                          <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-[#761522]" />
                          <span>{doc}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                {/* Bottom Action Row: Hover-Expanding (×) Cancel on left, Submit on right */}
                <div className="flex items-center justify-between gap-3 pt-2">
                  <ExpandableCancelButton
                    onClick={() => setCancelModalMode('cancel_form')}
                    title="Cancel (Missing Documents)"
                  />

                  <button
                    type="submit"
                    className="inline-flex items-center gap-2 rounded-xl bg-[#761522] px-8 py-3 text-sm font-bold text-white shadow-sm hover:bg-[#5E101B]"
                  >
                    <Send className="h-4 w-4 text-[#F5C16C]" />
                    Submit
                  </button>
                </div>
              </form>
            </section>
          )}

          {/* STEP 3: CONFIRMATION (FINALIZING INFORMATION AFTER CLICKING SUBMIT) */}
          {step === 'confirm' && resolvedCategory && (
            <section className="rounded-2xl border border-[#DFC98A] bg-white p-6 shadow-sm sm:p-8">
              <div className="flex items-start justify-between gap-4 border-b border-slate-100 pb-4">
                <div>
                  <span className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-[#C49A28]">
                    <FileCheck2 className="h-4 w-4" />
                    Finalizing Information
                  </span>
                  <h2 className="mt-1 text-xl font-bold text-[#761522]">
                    Confirm Your Submission &amp; Required Documents
                  </h2>
                  <p className="mt-0.5 text-xs text-slate-500">
                    Review all details below. If you lack any required document, click the (×) button to cancel safely.
                  </p>
                </div>
                <ExpandableCancelButton
                  onClick={() => setCancelModalMode('cancel_form')}
                  title="Cancel Application"
                />
              </div>

              {/* Applicant Details Summary */}
              <div className="mt-5 grid gap-3 rounded-2xl bg-slate-50 p-4 text-sm sm:grid-cols-2">
                <div>
                  <span className="text-xs font-semibold text-slate-400">Name</span>
                  <p className="font-bold text-slate-900">{applicantName}</p>
                </div>
                <div>
                  <span className="text-xs font-semibold text-slate-400">Date of Birth</span>
                  <p className="font-bold text-slate-900">{dateOfBirth || 'Not specified'}</p>
                </div>
                <div>
                  <span className="text-xs font-semibold text-slate-400">Contact Number</span>
                  <p className="font-bold text-slate-900">{phoneNumber}</p>
                </div>
                <div>
                  <span className="text-xs font-semibold text-slate-400">Email Address</span>
                  <p className="font-bold text-slate-900">{email}</p>
                </div>
                <div className="sm:col-span-2">
                  <span className="text-xs font-semibold text-slate-400">Complete Address</span>
                  <p className="font-bold text-slate-900">
                    {addressLine}, {street}, {barangay}, {city}
                  </p>
                </div>
                <div className="sm:col-span-2">
                  <span className="text-xs font-semibold text-slate-400">
                    Purpose of Visit / Assigned Ticket Category
                  </span>
                  <p className="font-bold text-[#761522]">
                    [{resolvedCategory.code}] {resolvedCategory.name}{' '}
                    <span className="text-xs font-normal text-slate-500">
                      ({resolvedCategory.processing_time_label})
                    </span>
                  </p>
                  {purposeChoice === 'OTHERS' && otherPurposeText && (
                    <p className="mt-0.5 text-xs italic text-slate-600">
                      Others specified: &ldquo;{otherPurposeText}&rdquo;
                    </p>
                  )}
                </div>
              </div>

              {/* Required Documents Verification Box */}
              <div className="mt-5 rounded-2xl border-2 border-[#DFC98A] bg-[#FDF6DC]/70 p-5">
                <h3 className="flex items-center gap-2 text-sm font-bold text-[#761522]">
                  <CheckSquare className="h-4 w-4" />
                  Required Documents ({resolvedCategory.name})
                </h3>
                <ul className="mt-3 space-y-1.5 text-xs font-medium leading-relaxed text-slate-800 sm:text-sm">
                  {(resolvedCategory.required_docs || []).map((doc) => (
                    <li key={doc} className="flex items-start gap-2">
                      <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-[#0D4A27]" />
                      <span>{doc}</span>
                    </li>
                  ))}
                </ul>
              </div>

              {/* Predefined SNS & Email Preview Note */}
              <div className="mt-4 flex flex-wrap items-center gap-4 rounded-xl border border-slate-200 bg-white px-4 py-3 text-xs text-slate-600">
                <span className="inline-flex items-center gap-1.5 font-semibold text-slate-800">
                  <MessageSquare className="h-3.5 w-3.5 text-emerald-700" />
                  SNS Text Alert
                </span>
                <span className="inline-flex items-center gap-1.5 font-semibold text-slate-800">
                  <Mail className="h-3.5 w-3.5 text-[#761522]" />
                  Email Notification
                </span>
                <span>
                  Predefined messages with your ticket number and required documents will be sent automatically upon confirmation.
                </span>
              </div>

              {/* Confirm / Back / Hover-X Cancel Actions */}
              <div className="mt-6 flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-2.5">
                  <ExpandableCancelButton
                    onClick={() => setCancelModalMode('cancel_form')}
                    title="Cancel Application"
                  />
                  <button
                    type="button"
                    onClick={() => setStep('form')}
                    className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-4 py-2.5 text-xs font-bold text-slate-700 hover:bg-slate-100"
                  >
                    <ArrowLeft className="h-4 w-4" />
                    Edit Form
                  </button>
                </div>

                <button
                  type="button"
                  disabled={submitting}
                  onClick={handleConfirmAndGenerateTicket}
                  className="inline-flex items-center gap-2 rounded-xl bg-[#0D4A27] px-6 py-3 text-sm font-bold text-white shadow-sm hover:bg-[#09351C] disabled:opacity-60"
                >
                  <CheckCircle2 className="h-4 w-4" />
                  {submitting ? 'Generating Ticket...' : 'Confirm & Generate Ticket'}
                </button>
              </div>
            </section>
          )}

          {/* STEP 4: TICKET SHOWCASE + SNS & EMAIL NOTIFICATIONS + THANK YOU WHEN DONE */}
          {step === 'ticket' && activeTicketData?.ticket && (
            <section className="space-y-4">
              <QueueTicketCard
                ticket={activeTicketData.ticket}
                positionInLetter={activeTicketData.positionInLetter}
                totalWaitingInLetter={activeTicketData.totalWaitingInLetter}
                currentServingInLetter={activeTicketData.currentServingInLetter}
                liveOrder={activeTicketData.liveOrder}
                notifications={activeTicketData.notifications}
                requiredDocs={activeTicketData.ticket.required_docs || []}
                onRequestCancel={() => setCancelModalMode('cancel_ticket')}
                onStartNew={resetToWelcome}
              />

              <div className="flex justify-between">
                <button
                  type="button"
                  onClick={() => setStep('welcome')}
                  className="rounded-xl border border-slate-200 bg-white px-4 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-100"
                >
                  ← Back to Welcome
                </button>
                {activeTicketData.ticket.status !== 'WAITING' && (
                  <button
                    type="button"
                    onClick={resetToWelcome}
                    className="rounded-xl bg-[#761522] px-4 py-2 text-xs font-bold text-white hover:bg-[#5E101B]"
                  >
                    Start a New Ticket Request
                  </button>
                )}
              </div>
            </section>
          )}
        </>
      )}

      {/* =====================================================================
          TAB 2: SEARCH QUEUE NUMBER (Identify Ticket Letter & Live Position)
         ===================================================================== */}
      {activeTab === 'search' && (
        <section className="space-y-6">
          <div className="rounded-2xl border border-[#DFC98A] bg-white p-6 shadow-sm">
            <h2 className="text-xl font-bold text-[#761522]">Search Queue Number</h2>
            <p className="mt-1 text-xs text-slate-500">
              Enter your ticket number (e.g. <code>J 001</code>, <code>R 002</code>,{' '}
              <code>P-001</code>) to check your ticket letter and exact position in line.
            </p>

            <form onSubmit={handleSearchQueue} className="mt-4 flex flex-col gap-2.5 sm:flex-row">
              <input
                type="text"
                required
                value={searchInput}
                onChange={(e) => setSearchInput(e.target.value)}
                placeholder="Enter Queue Number (e.g. R 001)"
                className="flex-1 rounded-xl border border-slate-300 px-4 py-3 text-base font-semibold uppercase text-slate-900 focus:border-[#761522] focus:outline-none"
              />
              <button
                type="submit"
                disabled={searching}
                className="inline-flex items-center justify-center gap-2 rounded-xl bg-[#761522] px-6 py-3 text-sm font-bold text-white hover:bg-[#5E101B] disabled:opacity-60"
              >
                <Search className="h-4 w-4 text-[#F5C16C]" />
                {searching ? 'Searching...' : 'Check Position'}
              </button>
            </form>
          </div>

          {searchedTicketData?.ticket ? (
            <div className="space-y-4">
              <div className="grid gap-4 rounded-2xl border-2 border-[#761522] bg-[#FDF6DC] p-5 sm:grid-cols-3">
                <div>
                  <p className="text-xs font-bold uppercase tracking-wider text-[#8B6F4E]">
                    Identified Queue Number
                  </p>
                  <p className="mt-1 text-3xl font-black text-[#761522]">
                    {String(searchedTicketData.ticket.queue_number).replace('-', ' ')}
                  </p>
                </div>
                <div>
                  <p className="text-xs font-bold uppercase tracking-wider text-[#8B6F4E]">
                    Current Ticket Letter
                  </p>
                  <p className="mt-1 text-xl font-extrabold text-slate-900">
                    Letter {searchedTicketData.ticket.category_code}
                  </p>
                  <p className="text-xs text-[#755A55]">
                    {searchedTicketData.ticket.category_name}
                  </p>
                </div>
                <div>
                  <p className="text-xs font-bold uppercase tracking-wider text-[#8B6F4E]">
                    Position on Letter {searchedTicketData.ticket.category_code}
                  </p>
                  <p className="mt-1 flex items-center gap-1.5 text-2xl font-black text-[#0D4A27]">
                    <Clock className="h-5 w-5" />
                    {searchedTicketData.ticket.status === 'WAITING'
                      ? `#${searchedTicketData.positionInLetter} in line`
                      : searchedTicketData.ticket.status}
                  </p>
                  {searchedTicketData.ticket.status === 'WAITING' && (
                    <p className="text-xs text-[#755A55]">
                      {searchedTicketData.aheadCount === 0
                        ? 'You are next to be called!'
                        : `${searchedTicketData.aheadCount} applicant(s) ahead of you`}
                    </p>
                  )}
                </div>
              </div>

              <QueueTicketCard
                ticket={searchedTicketData.ticket}
                positionInLetter={searchedTicketData.positionInLetter}
                totalWaitingInLetter={searchedTicketData.totalWaitingInLetter}
                currentServingInLetter={searchedTicketData.currentServingInLetter}
                liveOrder={searchedTicketData.liveOrder}
                notifications={searchedTicketData.notifications}
                requiredDocs={searchedTicketData.ticket.required_docs || []}
              />
            </div>
          ) : (
            <div className="rounded-2xl border border-dashed border-slate-300 bg-white/70 p-10 text-center">
              <Search className="mx-auto h-8 w-8 text-slate-400" />
              <p className="mt-2 text-sm font-semibold text-slate-700">
                Enter your queue number above
              </p>
              <p className="mt-1 text-xs text-slate-500">
                We will show your current ticket letter, exact position in line, live queue order, and Citizen&apos;s Charter documentary requirements.
              </p>
            </div>
          )}
        </section>
      )}
    </main>
  );
}
