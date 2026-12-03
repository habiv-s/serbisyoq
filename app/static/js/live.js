/**
 * Browser helper for SerbisyoQ:
 *  - Live Date & Time clock
 *  - Full-Screen Mode toggle for Private TV Display (/monitor)
 *  - Cascading / Fading image & video slideshow
 *  - Alert Chime (Two-Tone Bell / Three-Note Airport Chime) + Web Speech Voice Announcements
 *  - Seamless in-place DOM queue updates on /monitor (preserves video playback & voice TTS)
 */
(function () {
  const soundAllowed = document.body.dataset.soundEnabled !== "0";
  const monitorShell = document.querySelector(".monitor-shell");
  const chimeStyle = (monitorShell && monitorShell.dataset.chimeStyle) || "chime";
  const voiceEnabled = !monitorShell || monitorShell.dataset.voiceEnabled !== "0";

  function playChime(vibrate, overrideStyle) {
    const style = overrideStyle || chimeStyle;
    if (!soundAllowed || style === "none") return 0;
    let totalDurationMs = 550;
    try {
      const Ctx = window.AudioContext || window.webkitAudioContext;
      if (Ctx) {
        const ctx = new Ctx();
        const now = ctx.currentTime;
        const notes =
          style === "airport"
            ? [
                [523.25, 0, 0.24],
                [659.25, 0.2, 0.24],
                [783.99, 0.4, 0.42],
              ]
            : [
                [659.25, 0, 0.25],
                [880.0, 0.18, 0.4],
              ];
        totalDurationMs = style === "airport" ? 820 : 580;
        notes.forEach(([freq, offset, dur]) => {
          const osc = ctx.createOscillator();
          const gain = ctx.createGain();
          osc.type = "sine";
          osc.frequency.setValueAtTime(freq, now + offset);
          gain.gain.setValueAtTime(0.001, now + offset);
          gain.gain.exponentialRampToValueAtTime(0.28, now + offset + 0.03);
          gain.gain.exponentialRampToValueAtTime(0.001, now + offset + dur);
          osc.connect(gain);
          gain.connect(ctx.destination);
          osc.start(now + offset);
          osc.stop(now + offset + dur);
        });
      }
    } catch (_) {}
    if (vibrate && navigator.vibrate) navigator.vibrate([250, 100, 250]);
    return totalDurationMs;
  }

  function speakAnnouncement(displayNumber, counterLabel) {
    if (!soundAllowed || !voiceEnabled || !("speechSynthesis" in window)) return;
    try {
      window.speechSynthesis.cancel();
      const spokenTicket = String(displayNumber || "")
        .replace("-", " ")
        .split("")
        .join(" ")
        .replace(/\s+/g, " ")
        .trim();
      const text = counterLabel
        ? `Now calling ticket ${spokenTicket}. Please proceed to ${counterLabel}.`
        : `Now calling ticket ${spokenTicket}.`;
      const utter = new SpeechSynthesisUtterance(text);
      utter.rate = 0.92;
      utter.pitch = 1.0;
      window.speechSynthesis.speak(utter);
    } catch (_) {}
  }

  function announceTicketOnTv(displayNumber, counterLabel) {
    const delay = playChime(false);
    setTimeout(() => speakAnnouncement(displayNumber, counterLabel), delay);
  }

  window.serbisyoqPlayChime = playChime;
  window.serbisyoqTestMonitorAudio = function () {
    announceTicketOnTv("R 001", "Counter 1");
  };

  // Full-Screen TV Mode Toggle
  const fsBtn = document.getElementById("fullscreen-toggle-btn");
  if (fsBtn) {
    const syncFsLabel = () => {
      fsBtn.textContent = document.fullscreenElement ? "✕ Exit Full Screen" : "⛶ Full Screen";
    };
    fsBtn.addEventListener("click", () => {
      if (!document.fullscreenElement) {
        document.documentElement.requestFullscreen && document.documentElement.requestFullscreen();
      } else {
        document.exitFullscreen && document.exitFullscreen();
      }
    });
    document.addEventListener("fullscreenchange", syncFsLabel);
  }

  // Sidebar collapse toggle
  const sidebarBtn = document.getElementById("sidebar-toggle-btn");
  if (sidebarBtn) {
    if (localStorage.getItem("sq_sidebar_collapsed") === "1") {
      document.body.classList.add("sidebar-collapsed");
    }
    sidebarBtn.addEventListener("click", () => {
      const collapsed = document.body.classList.toggle("sidebar-collapsed");
      localStorage.setItem("sq_sidebar_collapsed", collapsed ? "1" : "0");
    });
  }

  // Live Date / Time Clock
  function fmtDate(d, fmt) {
    const yyyy = d.getFullYear();
    const mm = String(d.getMonth() + 1).padStart(2, "0");
    const dd = String(d.getDate()).padStart(2, "0");
    if (fmt === "MM/DD/YYYY") return `${mm}/${dd}/${yyyy}`;
    if (fmt === "DD/MM/YYYY") return `${dd}/${mm}/${yyyy}`;
    return `${yyyy}-${mm}-${dd}`;
  }

  const clockEls = document.querySelectorAll("[data-live-clock]");
  if (clockEls.length) {
    const dateFmt = document.body.dataset.dateFormat || "YYYY-MM-DD";
    const tick = () => {
      const now = new Date();
      const timeStr = now.toLocaleTimeString("en-US", {
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
        hour12: true,
      });
      clockEls.forEach((el) => {
        if (el.dataset.withDate === "1") {
          el.textContent = `${fmtDate(now, dateFmt)} • ${timeStr}`;
        } else {
          el.textContent = "Time: " + timeStr;
        }
      });
    };
    tick();
    setInterval(tick, 1000);
  }

  // TV Monitor Slideshow (Cascading / Fading + Video playback sync)
  const stage = document.querySelector("[data-slideshow]");
  if (stage) {
    const slides = stage.querySelectorAll(".monitor-slide");
    const dots = stage.querySelectorAll(".monitor-dot");
    const fallbackSec = Math.max(3, Number(stage.dataset.duration || 8));
    let idx = 0;

    const activateSlide = (nextIdx) => {
      const prevVid = slides[idx].querySelector("video");
      if (prevVid) prevVid.pause();
      slides[idx].classList.remove("active");
      if (dots[idx]) dots[idx].classList.remove("active");

      idx = nextIdx;
      slides[idx].classList.add("active");
      if (dots[idx]) dots[idx].classList.add("active");
      const nextVid = slides[idx].querySelector("video");
      if (nextVid) {
        nextVid.currentTime = 0;
        nextVid.play().catch(() => {});
      }
    };

    if (slides.length > 1) {
      const scheduleNext = () => {
        const curDur = Math.max(3, Number(slides[idx].dataset.slideDuration || fallbackSec)) * 1000;
        setTimeout(() => {
          activateSlide((idx + 1) % slides.length);
          scheduleNext();
        }, curDur);
      };
      scheduleNext();
    }
  }

  // Application Form "Others:" toggle
  const purposeSelect = document.getElementById("purpose-select");
  const othersBox = document.getElementById("others-box");
  if (purposeSelect && othersBox) {
    const syncPurpose = () => {
      const isOthers = purposeSelect.value === "OTHERS";
      othersBox.style.display = isOthers ? "block" : "none";
      document.querySelectorAll("[data-docs-for]").forEach((box) => {
        box.style.display = box.dataset.docsFor === purposeSelect.value ? "block" : "none";
      });
    };
    purposeSelect.addEventListener("change", syncPurpose);
    syncPurpose();
  }

  // Seamless in-place DOM refresh for /monitor queue cards
  let bannerTimer = null;
  async function refreshMonitorInPlace(calledPayload) {
    try {
      const res = await fetch("/monitor/state");
      if (!res.ok) return;
      const state = await res.json();
      (state.cards || []).forEach((c) => {
        const cardEl = document.querySelector(`[data-qcard-code="${c.code}"]`);
        if (!cardEl) return;
        const nowEl = cardEl.querySelector("[data-qcard-now]");
        const nextEl = cardEl.querySelector("[data-qcard-next]");
        if (nowEl) nowEl.textContent = c.current_display;
        if (nextEl) nextEl.textContent = "Up next: " + c.up_next_display;
        if (calledPayload && c.current_raw === calledPayload.queue_number) {
          cardEl.classList.remove("qcard-called-pulse");
          void cardEl.offsetWidth;
          cardEl.classList.add("qcard-called-pulse");
        }
      });

      const bannerEl = document.getElementById("monitor-live-banner");
      if (bannerEl) {
        if (calledPayload) {
          bannerEl.textContent = `NOW CALLING ${calledPayload.display_number} — Proceed to ${calledPayload.counter}`;
          clearTimeout(bannerTimer);
          bannerTimer = setTimeout(() => {
            bannerEl.textContent = state.announcement_text || "";
          }, 10000);
        } else if (!bannerTimer) {
          bannerEl.textContent = state.announcement_text || "";
        }
      }
    } catch (_) {}
  }

  // WebSocket Live Updates
  const wsMeta = document.body.dataset.wsRooms;
  if (wsMeta) {
    const myTicket = (document.body.dataset.watchTicket || "").toUpperCase();
    const isMonitor = document.body.dataset.isMonitor === "1";
    const proto = location.protocol === "https:" ? "wss:" : "ws:";

    const connect = () => {
      const ws = new WebSocket(`${proto}//${location.host}/ws?rooms=${encodeURIComponent(wsMeta)}`);
      ws.onmessage = (ev) => {
        try {
          const msg = JSON.parse(ev.data);
          if (isMonitor) {
            if (msg.type === "ticket_called") {
              announceTicketOnTv(msg.display_number, msg.counter);
              refreshMonitorInPlace(msg);
              return;
            }
            if (msg.type === "refresh") {
              refreshMonitorInPlace(null);
              return;
            }
            if (msg.type === "reload") {
              location.reload();
              return;
            }
          }

          if (msg.type === "ticket_called" && myTicket && msg.queue_number === myTicket) {
            playChime(true);
            const dlg = document.getElementById("turn-alert-dialog");
            if (dlg) {
              document.getElementById("turn-num").textContent = msg.display_number;
              document.getElementById("turn-counter").textContent = msg.counter;
              document.getElementById("turn-msg").textContent = msg.message;
              dlg.showModal();
              return;
            }
          }

          if (msg.type === "refresh" || msg.type === "reload" || msg.type === "ticket_called") {
            const openDialog = document.querySelector("dialog[open]");
            const activeTag = (document.activeElement && document.activeElement.tagName) || "";
            if (!openDialog && !["INPUT", "TEXTAREA", "SELECT"].includes(activeTag)) {
              location.reload();
            }
          }
        } catch (_) {}
      };
      ws.onclose = () => setTimeout(connect, 3000);
    };
    connect();
  }
})();
