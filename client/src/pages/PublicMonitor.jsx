import { useEffect, useState } from 'react';
import { api } from '../services/api.js';
import { useSocket } from '../hooks/useSocket.js';
import { playTurnAlert } from '../utils/sound.js';
import { MonitorBoard } from '../components/MonitorBoard.jsx';

function formatClock(date) {
  return date.toLocaleTimeString('en-US', {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: true,
  });
}

export default function PublicMonitor() {
  const [snapshot, setSnapshot] = useState(null);
  const [liveCallBanner, setLiveCallBanner] = useState('');
  const [highlightedTicket, setHighlightedTicket] = useState(null);
  const [clock, setClock] = useState(() => formatClock(new Date()));

  useEffect(() => {
    api.getMonitor().then(setSnapshot).catch(console.error);
    const timer = setInterval(() => setClock(formatClock(new Date())), 1000);
    return () => clearInterval(timer);
  }, []);

  useSocket({
    room: 'monitor',
    handlers: {
      'monitor:update': (data) => {
        setSnapshot(data);
      },
      'ticket:called': (payload) => {
        playTurnAlert();
        setHighlightedTicket(payload.queueNumber);
        setLiveCallBanner(
          `Now Calling ${String(payload.queueNumber || '').replace('-', ' ')} — Please proceed to ${payload.counter}`
        );
        setTimeout(() => {
          setHighlightedTicket(null);
          setLiveCallBanner('');
        }, 8000);
      },
    },
  });

  const activeAnnouncement =
    liveCallBanner || snapshot?.monitorSettings?.announcement_text || '';

  return (
    <div className="flex h-screen w-screen flex-col overflow-hidden border-l-4 border-[#7B0F14] bg-white">
      {/* Top Maroon Bar with Dark Green Bottom Accent */}
      <header className="flex items-center justify-between gap-4 border-b-4 border-[#0D4A27] bg-[#7B0F14] px-6 py-4 text-white">
        <div className="flex min-w-0 items-center gap-4">
          <h1 className="shrink-0 text-2xl font-bold tracking-tight sm:text-3xl">
            Announcement
          </h1>
          {activeAnnouncement && (
            <span className="truncate rounded-full bg-white/15 px-3.5 py-1 text-sm font-medium text-white/95">
              {activeAnnouncement}
            </span>
          )}
        </div>

        <button
          type="button"
          onClick={() => playTurnAlert()}
          title="Click to enable/test audio chime"
          className="shrink-0 font-sans text-lg font-bold tracking-tight text-white/95 hover:text-white sm:text-xl"
        >
          Time: {clock}
        </button>
      </header>

      {/* Main Media Stage + 4-Card Queue Row */}
      <MonitorBoard
        snapshot={snapshot}
        highlightedQueueNumber={highlightedTicket}
      />
    </div>
  );
}
