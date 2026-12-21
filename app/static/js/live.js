/**
 * Browser helper for SerbisyoQ:
 *  - Live Date & Time clock
 *  - Full-Screen Mode toggle for TV Display (/monitor)
 *  - Cascading / Fading image & video slideshow
 *  - Alert Chime (Two-Tone Bell / Three-Note Airport Chime) + Web Speech Voice Announcements
 *  - Seamless in-place WebSocket synchronization for:
 *      1) Dynamic 1..4 Counter TV Monitor (/monitor) without page reload
 *      2) Supervisor Real-Time Counter Monitoring (?tab=supervisor)
 *      3) Counter Staff Queue & Applicant Portal turn pop-ups
 */
(function () {
  const soundAllowed = document.body.dataset.soundEnabled !== "0";
  const monitorShell = document.querySelector(".monitor-shell");
  const chimeStyle = (monitorShell && monitorShell.dataset.chimeStyle) || "chime";
  const voiceEnabled = !monitorShell || monitorShell.dataset.voiceEnabled !== "0";

  function escapeHtml(raw) {
    return String(raw == null ? "" : raw)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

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
      const lbl = fsBtn.querySelector("[data-fs-label]");
      if (lbl) {
        lbl.textContent = document.fullscreenElement ? "Exit Full Screen" : "Full Screen";
      } else {
        fsBtn.textContent = document.fullscreenElement ? "Exit Full Screen" : "Full Screen";
      }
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

  // Login password visibility toggle
  const togglePwdBtn = document.getElementById("toggle-password-btn");
  const loginPwdInput = document.getElementById("login-password");
  if (togglePwdBtn && loginPwdInput) {
    const eyeOpen = document.getElementById("eye-open-icon");
    const eyeClosed = document.getElementById("eye-closed-icon");
    togglePwdBtn.addEventListener("click", () => {
      const showing = loginPwdInput.type === "password";
      loginPwdInput.type = showing ? "text" : "password";
      togglePwdBtn.setAttribute("aria-label", showing ? "Hide password" : "Show password");
      togglePwdBtn.setAttribute("title", showing ? "Hide password" : "Show password");
      togglePwdBtn.setAttribute("aria-pressed", showing ? "true" : "false");
      if (eyeOpen) eyeOpen.style.display = showing ? "none" : "block";
      if (eyeClosed) eyeClosed.style.display = showing ? "block" : "none";
    });
  }

  // Global Light / Dark Theme Toggle (persisted in localStorage)
  const themeToggleBtns = document.querySelectorAll("[data-theme-toggle]");
  if (themeToggleBtns.length) {
    const getEffectiveTheme = () => {
      const attr = document.documentElement.getAttribute("data-theme") || "light";
      if (attr === "system") {
        return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches
          ? "dark"
          : "light";
      }
      return attr;
    };
    const reduceMotion =
      window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    themeToggleBtns.forEach((btn) => {
      btn.addEventListener("click", (event) => {
        const next = getEffectiveTheme() === "dark" ? "light" : "dark";
        const applyTheme = () => {
          document.documentElement.setAttribute("data-theme", next);
          try {
            localStorage.setItem("serbisyoq-theme", next);
          } catch (_) {}
        };

        // Circular reveal from the toggle button (View Transitions API), with graceful fallback
        if (!document.startViewTransition || reduceMotion) {
          applyTheme();
          return;
        }
        const rect = btn.getBoundingClientRect();
        const x = event.clientX || rect.left + rect.width / 2;
        const y = event.clientY || rect.top + rect.height / 2;
        const radius = Math.hypot(
          Math.max(x, window.innerWidth - x),
          Math.max(y, window.innerHeight - y)
        );
        const root = document.documentElement;
        root.classList.add("theme-switching");
        const transition = document.startViewTransition(applyTheme);
        transition.ready
          .then(() => {
            root.animate(
              {
                clipPath: [
                  `circle(0px at ${x}px ${y}px)`,
                  `circle(${radius}px at ${x}px ${y}px)`,
                ],
              },
              {
                duration: 520,
                easing: "cubic-bezier(0.22, 1, 0.36, 1)",
                pseudoElement: "::view-transition-new(root)",
              }
            );
          })
          .catch(() => {});
        transition.finished.finally(() => root.classList.remove("theme-switching"));
      });
    });
  }

  // Sidebar collapse toggle (collapsed by default; opens only when menu button is clicked)
  const sidebarBtn = document.getElementById("sidebar-toggle-btn");
  if (sidebarBtn) {
    document.body.classList.add("sidebar-collapsed");
    const syncSidebarAria = () => {
      const open = !document.body.classList.contains("sidebar-collapsed");
      sidebarBtn.setAttribute("aria-expanded", open ? "true" : "false");
    };
    syncSidebarAria();
    sidebarBtn.addEventListener("click", () => {
      document.body.classList.toggle("sidebar-collapsed");
      syncSidebarAria();
    });
    const scrim = document.getElementById("admin-scrim");
    if (scrim) {
      scrim.addEventListener("click", () => {
        document.body.classList.add("sidebar-collapsed");
        syncSidebarAria();
      });
    }
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !document.body.classList.contains("sidebar-collapsed")) {
        document.body.classList.add("sidebar-collapsed");
        syncSidebarAria();
      }
    });
  }


  // Universal styled confirmation modal + auto-dismiss toasts + dropzones + submit guard
  const confirmDlg = document.getElementById("sq-confirm-dialog");
  if (confirmDlg) {
    let pendingForm = null;
    const titleEl = document.getElementById("sq-confirm-title");
    const bodyEl = document.getElementById("sq-confirm-body");
    const acceptBtn = document.getElementById("sq-confirm-accept");
    const cancelBtn = document.getElementById("sq-confirm-cancel");

    document.querySelectorAll("form[data-confirm-title]").forEach((form) => {
      form.addEventListener("submit", (e) => {
        if (form.dataset.confirmed === "1") {
          form.dataset.confirmed = "";
          return;
        }
        e.preventDefault();
        pendingForm = form;
        if (titleEl) titleEl.textContent = form.dataset.confirmTitle || "Confirm Action?";
        if (bodyEl) bodyEl.textContent = form.dataset.confirmBody || "";
        if (acceptBtn) acceptBtn.textContent = form.dataset.confirmCta || "Confirm";
        confirmDlg.showModal();
      });
    });

    if (cancelBtn) {
      cancelBtn.addEventListener("click", () => {
        pendingForm = null;
        confirmDlg.close();
      });
    }
    if (acceptBtn) {
      acceptBtn.addEventListener("click", () => {
        if (!pendingForm) return;
        const f = pendingForm;
        pendingForm = null;
        confirmDlg.close();
        f.dataset.confirmed = "1";
        if (f.requestSubmit) f.requestSubmit();
        else f.submit();
      });
    }
  }

  document.querySelectorAll("[data-auto-toast]").forEach((toast) => {
    setTimeout(() => {
      toast.classList.add("is-hiding");
      setTimeout(() => toast.remove(), 320);
    }, 6000);
  });

  document.querySelectorAll("[data-dropzone]").forEach((zone) => {
    const fileInput = zone.querySelector('input[type="file"]');
    const labelEl = zone.querySelector("[data-dropzone-label]");
    if (!fileInput || !labelEl) return;
    const syncName = () => {
      const f = fileInput.files && fileInput.files[0];
      if (f) {
        labelEl.textContent = f.name;
        zone.classList.add("has-file");
      }
    };
    fileInput.addEventListener("change", syncName);
    ["dragenter", "dragover"].forEach((evName) =>
      zone.addEventListener(evName, (e) => {
        e.preventDefault();
        zone.classList.add("is-dragover");
      })
    );
    ["dragleave", "drop"].forEach((evName) =>
      zone.addEventListener(evName, () => zone.classList.remove("is-dragover"))
    );
  });

  document.querySelectorAll("form").forEach((form) => {
    form.addEventListener("submit", (e) => {
      if (e.defaultPrevented) return;
      const submitter = e.submitter || form.querySelector('button[type="submit"]');
      if (submitter && !submitter.classList.contains("sq-switch")) {
        submitter.classList.add("is-submitting");
      }
    });
  });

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

  // Application Form "Others:" toggle & strict client-side required-field validation
  const purposeSelect = document.getElementById("purpose-select");
  const othersBox = document.getElementById("others-box");
  if (purposeSelect && othersBox) {
    const othersTextarea = othersBox.querySelector('textarea[name="other_purpose_text"]');
    const syncPurpose = () => {
      const isOthers = purposeSelect.value === "OTHERS";
      othersBox.style.display = isOthers ? "block" : "none";
      if (othersTextarea) {
        othersTextarea.required = isOthers;
        if (!isOthers) {
          othersTextarea.setCustomValidity("");
        }
      }
      document.querySelectorAll("[data-docs-for]").forEach((box) => {
        box.style.display = box.dataset.docsFor === purposeSelect.value ? "block" : "none";
      });
    };
    purposeSelect.addEventListener("change", syncPurpose);
    syncPurpose();

    const appForm = purposeSelect.closest('form[action="/portal/review"]');
    if (appForm) {
      const clearValidity = (el) => el.setCustomValidity("");
      appForm.querySelectorAll("input, select, textarea").forEach((el) => {
        el.addEventListener("input", () => clearValidity(el));
        el.addEventListener("change", () => clearValidity(el));
      });

      appForm.addEventListener("submit", (event) => {
        const requiredFields = [
          { el: appForm.querySelector('input[name="applicant_name"]'), label: "Full Name / Company Name" },
          { el: appForm.querySelector('input[name="date_of_birth"]'), label: "Date of Birth" },
          { el: appForm.querySelector('input[name="phone_number"]'), label: "Mobile Number" },
          { el: appForm.querySelector('input[name="email"]'), label: "Email Address" },
          { el: appForm.querySelector('select[name="country"]'), label: "Country" },
          { el: appForm.querySelector('select[name="province"]'), label: "Province" },
          { el: appForm.querySelector('select[name="city"]'), label: "City / Municipality" },
          { el: appForm.querySelector('select[name="barangay"]'), label: "Barangay" },
          { el: appForm.querySelector('input[name="address_line"]'), label: "House / Unit / Block & Lot" },
          { el: appForm.querySelector('input[name="street"]'), label: "Street" },
          { el: purposeSelect, label: "Purpose of Visit" },
        ];

        for (const { el, label } of requiredFields) {
          if (!el) continue;
          el.setCustomValidity("");
          const val = (el.value || "").trim();
          if (el.disabled || !val) {
            if (!el.disabled) {
              el.setCustomValidity(`Please fill out ${label}.`);
              el.reportValidity();
            }
            event.preventDefault();
            return;
          }
        }

        if (purposeSelect.value === "OTHERS" && othersTextarea) {
          const notes = (othersTextarea.value || "").trim();
          if (notes.length < 3) {
            othersTextarea.setCustomValidity(
              "Please describe your purpose of visit (at least 3 characters)."
            );
            othersTextarea.reportValidity();
            event.preventDefault();
            return;
          }
          othersTextarea.setCustomValidity("");
        }

        if (!appForm.checkValidity()) {
          appForm.reportValidity();
          event.preventDefault();
        }
      });
    }
  }

  // Cascading Philippine Address Dropdown (Country -> Province -> City/Municipality -> Barangay)
  const addressCascade = document.getElementById("ph-address-cascade");
  if (addressCascade) {
    const countrySelect = document.getElementById("addr-country");
    const provinceSelect = document.getElementById("addr-province");
    const citySelect = document.getElementById("addr-city");
    const barangaySelect = document.getElementById("addr-barangay");

    const populateOptions = (selectEl, items, placeholder, selectedValue) => {
      const prev = selectedValue || "";
      selectEl.innerHTML = "";
      if (placeholder !== null) {
        const phOpt = document.createElement("option");
        phOpt.value = "";
        phOpt.textContent = placeholder;
        selectEl.appendChild(phOpt);
      }
      let matched = "";
      items.forEach((item) => {
        const opt = document.createElement("option");
        opt.value = item;
        opt.textContent = item;
        if (prev && item.toLowerCase() === prev.toLowerCase()) {
          opt.selected = true;
          matched = item;
        }
        selectEl.appendChild(opt);
      });
      selectEl.disabled = items.length === 0;
      if (matched) selectEl.value = matched;
      return matched;
    };

    const locationsUrl = addressCascade.dataset.locationsUrl || "/static/data/ph_locations.json";
    fetch(locationsUrl)
      .then((res) => {
        if (!res.ok) throw new Error("Failed to load address directory");
        return res.json();
      })
      .then((locations) => {
        const countries = Object.keys(locations);
        const initCountry = addressCascade.dataset.initialCountry || "Philippines";
        const initProvince = addressCascade.dataset.initialProvince || "";
        const initCity = addressCascade.dataset.initialCity || "";
        const initBarangay = addressCascade.dataset.initialBarangay || "";

        const syncBarangays = (chosenBarangay) => {
          const provMap = locations[countrySelect.value] || {};
          const brgys = (provinceSelect.value && provMap[provinceSelect.value] && provMap[provinceSelect.value][citySelect.value]) || [];
          if (!citySelect.value || brgys.length === 0) {
            populateOptions(barangaySelect, [], "Select City / Municipality first", "");
            barangaySelect.disabled = true;
            return;
          }
          populateOptions(barangaySelect, brgys, "-- Select Barangay --", chosenBarangay);
        };

        const syncCities = (chosenCity, chosenBarangay) => {
          const provMap = locations[countrySelect.value] || {};
          const cities = (provinceSelect.value && provMap[provinceSelect.value])
            ? Object.keys(provMap[provinceSelect.value])
            : [];
          if (!provinceSelect.value || cities.length === 0) {
            populateOptions(citySelect, [], "Select Province first", "");
            citySelect.disabled = true;
            populateOptions(barangaySelect, [], "Select City / Municipality first", "");
            barangaySelect.disabled = true;
            return;
          }
          const matchedCity = populateOptions(citySelect, cities, "-- Select City / Municipality --", chosenCity);
          if (matchedCity) {
            syncBarangays(chosenBarangay);
          } else {
            populateOptions(barangaySelect, [], "Select City / Municipality first", "");
            barangaySelect.disabled = true;
          }
        };

        const syncProvinces = (chosenProvince, chosenCity, chosenBarangay) => {
          const provMap = locations[countrySelect.value] || {};
          const provinces = Object.keys(provMap);
          const matchedProv = populateOptions(provinceSelect, provinces, "-- Select Province --", chosenProvince);
          if (matchedProv) {
            syncCities(chosenCity, chosenBarangay);
          } else {
            populateOptions(citySelect, [], "Select Province first", "");
            citySelect.disabled = true;
            populateOptions(barangaySelect, [], "Select City / Municipality first", "");
            barangaySelect.disabled = true;
          }
        };

        populateOptions(countrySelect, countries, null, initCountry);
        if (!countrySelect.value && countries.length) {
          countrySelect.value = countries[0];
        }
        syncProvinces(initProvince, initCity, initBarangay);

        countrySelect.addEventListener("change", () => syncProvinces("", "", ""));
        provinceSelect.addEventListener("change", () => syncCities("", ""));
        citySelect.addEventListener("change", () => syncBarangays(""));
      })
      .catch(() => {
        populateOptions(provinceSelect, [], "Unable to load provinces", "");
        provinceSelect.disabled = true;
      });
  }

  // Build HTML for a Classic TV Counter Card (Counter Number + Status Only, No Services Text)
  function renderTvCounterCardHtml(cp, idx, pulse) {
    const isMaroon = idx % 2 === 0;
    const isUnavail = cp.status_key === "unavailable";
    const capCls = isUnavail ? "cap-gray" : isMaroon ? "cap-maroon" : "cap-green";
    const textCls = isUnavail ? "text-muted-tv" : isMaroon ? "text-maroon-tv" : "text-green-tv";
    const pulseCls = pulse ? " qcard-called-pulse" : "";

    return `
      <div
        class="monitor-qcard tv-qcard-${escapeHtml(cp.status_key)}${pulseCls}"
        data-counter-id="${escapeHtml(cp.id)}"
        data-counter-number="${escapeHtml(cp.counter_number)}"
      >
        <div class="monitor-qcard-cap ${capCls}"></div>
        <div class="monitor-qcard-top">
          <div class="monitor-qcard-top-row">
            <span class="monitor-qcard-counter">Counter ${escapeHtml(cp.counter_number)}</span>
            <span class="tv-status-dot tv-dot-${escapeHtml(cp.status_key)}" data-tv-status>${escapeHtml(cp.display_status)}</span>
          </div>
        </div>
        <div class="monitor-qcard-now ${textCls}" data-qcard-now>${escapeHtml(cp.current_display)}</div>
        <div class="monitor-qcard-divider"></div>
        <div class="monitor-qcard-next" data-qcard-next>Up next: ${escapeHtml(cp.up_next_display)}</div>
      </div>
    `;
  }

  // Smooth scrolling ticker for /monitor announcements when text exceeds container width
  function syncMonitorTicker() {
    const wrap = document.getElementById("monitor-ticker-wrap");
    const track = document.getElementById("monitor-live-banner");
    if (!wrap || !track) return;
    wrap.classList.remove("is-scrolling");
    if (wrap.classList.contains("is-calling")) return;
    requestAnimationFrame(() => {
      const overflow = track.scrollWidth - (wrap.clientWidth - 24);
      if (overflow > 4) {
        const secs = Math.max(14, Math.min(45, Math.round((track.scrollWidth + wrap.clientWidth) / 65)));
        wrap.style.setProperty("--ticker-duration", `${secs}s`);
        wrap.classList.add("is-scrolling");
      }
    });
  }
  if (document.getElementById("monitor-ticker-wrap")) {
    syncMonitorTicker();
    window.addEventListener("resize", syncMonitorTicker);
  }

  // Seamless in-place DOM refresh for /monitor counter panels & layout
  let bannerTimer = null;
  async function refreshMonitorInPlace(calledPayload) {
    try {
      const isDraftPreview = monitorShell && monitorShell.dataset.preview === "1";
      const url = isDraftPreview ? "/monitor/state?preview=draft" : "/monitor/state";
      const res = await fetch(url);
      if (!res.ok) return;
      const state = await res.json();
      const panels = state.counters || state.cards || [];
      const gridEl = document.getElementById("monitor-cards-grid");

      if (gridEl) {
        if (panels.length === 0) {
          gridEl.className = "monitor-cards-row layout-count-0";
          gridEl.style.gridTemplateColumns = "1fr";
          gridEl.innerHTML = `<div class="monitor-empty-strip">Counters are currently closed — waiting for Supervisor to open a counter.</div>`;
        } else {
          const count = Math.max(1, Math.min(4, panels.length));
          gridEl.className = `monitor-cards-row layout-count-${count}`;
          gridEl.style.gridTemplateColumns = `repeat(${count}, minmax(0, 1fr))`;
          gridEl.innerHTML = panels
            .map((cp, idx) => {
              const shouldPulse = Boolean(
                calledPayload && cp.current_raw && cp.current_raw === calledPayload.queue_number
              );
              return renderTvCounterCardHtml(cp, idx, shouldPulse);
            })
            .join("");
        }
      }

      let spotlightTimer = null;
      const spotlightEl = document.getElementById("monitor-spotlight-toast");
      const spotlightNum = document.getElementById("monitor-spotlight-num");
      const spotlightCounter = document.getElementById("monitor-spotlight-counter");
      if (calledPayload && spotlightEl && spotlightNum && spotlightCounter) {
        spotlightNum.textContent = calledPayload.display_number || "";
        spotlightCounter.textContent = calledPayload.short_counter || calledPayload.counter || "";
        spotlightEl.hidden = false;
        spotlightEl.classList.remove("is-visible");
        void spotlightEl.offsetWidth;
        spotlightEl.classList.add("is-visible");
        clearTimeout(spotlightEl._hideTimer);
        spotlightEl._hideTimer = setTimeout(() => {
          spotlightEl.classList.remove("is-visible");
          setTimeout(() => {
            if (!spotlightEl.classList.contains("is-visible")) spotlightEl.hidden = true;
          }, 360);
        }, 9000);
      }

      const bannerEl = document.getElementById("monitor-live-banner");
      const tickerWrap = document.getElementById("monitor-ticker-wrap");
      if (bannerEl) {
        if (calledPayload) {
          const targetName = calledPayload.short_counter || calledPayload.counter;
          bannerEl.textContent = `NOW CALLING ${calledPayload.display_number} — Proceed to ${targetName}`;
          if (tickerWrap) tickerWrap.classList.add("is-calling");
          syncMonitorTicker();
          clearTimeout(bannerTimer);
          bannerTimer = setTimeout(() => {
            bannerTimer = null;
            bannerEl.textContent = state.announcement_text || "";
            if (tickerWrap) tickerWrap.classList.remove("is-calling");
            syncMonitorTicker();
          }, 10000);
        } else if (!bannerTimer) {
          bannerEl.textContent = state.announcement_text || "";
          syncMonitorTicker();
        }
      }
    } catch (_) {}
  }

  // Seamless in-place DOM refresh for Supervisor Counter Monitoring (?tab=supervisor)
  async function refreshSupervisorInPlace() {
    const supRoot = document.querySelector('[data-supervisor-live="1"]');
    if (!supRoot) return false;
    try {
      const res = await fetch("/admin/supervisor/state");
      if (!res.ok) return false;
      const data = await res.json();
      const counters = data.counters || [];

      let avail = 0;
      let serv = 0;
      let unav = 0;

      counters.forEach((c) => {
        if (c.is_configured) {
          if (c.display_status === "Available") avail += 1;
          else if (c.display_status === "Serving") serv += 1;
          else unav += 1;
        }
        const card = supRoot.querySelector(`[data-sup-counter="${c.id}"]`);
        if (!card) return;
        card.className = `counter-monitor-card counter-state-${c.is_configured ? c.status_key : "unconfigured"}`;

        const stEl = card.querySelector("[data-sup-status]");
        if (stEl && c.is_configured) {
          stEl.className = `counter-pill counter-pill-${c.status_key}`;
          stEl.textContent = `● ${c.display_status}`;
        }
        const tEl = card.querySelector("[data-sup-ticket]");
        if (tEl) tEl.textContent = c.current_ticket || "None";

        const appEl = card.querySelector("[data-sup-applicant]");
        if (appEl) {
          if (c.current_ticket && c.current_ticket !== "None") {
            appEl.textContent = `${c.current_applicant} — ${c.current_service}`;
          } else if (c.display_status === "Available") {
            appEl.textContent = "Ready to accept & call applicants";
          } else {
            appEl.textContent = "Counter unavailable for new routing";
          }
        }
        const wEl = card.querySelector("[data-sup-waiting]");
        if (wEl) wEl.textContent = String(c.waiting_count);
        const nEl = card.querySelector("[data-sup-next]");
        if (nEl) nEl.textContent = c.up_next_ticket || "---";
        const dEl = card.querySelector("[data-sup-done]");
        if (dEl) dEl.textContent = String(c.completed_today_count);

        const svcWrap = card.querySelector("[data-sup-services]");
        if (svcWrap) {
          const svcs = c.assigned_services || [];
          svcWrap.innerHTML = svcs.length
            ? svcs
                .map(
                  (s) =>
                    `<li class="counter-service-item"><span class="counter-service-check">✓</span><span>${escapeHtml(s.name)}</span></li>`
                )
                .join("")
            : `<li class="counter-service-empty">No services selected yet — click "+ Add Services"</li>`;
        }
      });

      const kAvail = supRoot.querySelector('[data-sup-kpi="available"]');
      const kServ = supRoot.querySelector('[data-sup-kpi="serving"]');
      const kUnav = supRoot.querySelector('[data-sup-kpi="unavailable"]');
      if (kAvail) kAvail.textContent = String(avail);
      if (kServ) kServ.textContent = String(serv);
      if (kUnav) kUnav.textContent = String(unav);
      return true;
    } catch (_) {
      return false;
    }
  }

  // WebSocket Live Updates
  const wsMeta = document.body.dataset.wsRooms;
  if (wsMeta) {
    const myTicket = (document.body.dataset.watchTicket || "").toUpperCase();
    const isMonitor = document.body.dataset.isMonitor === "1";
    const proto = location.protocol === "https:" ? "wss:" : "ws:";

    const connect = () => {
      const ws = new WebSocket(`${proto}//${location.host}/ws?rooms=${encodeURIComponent(wsMeta)}`);
      ws.onmessage = async (ev) => {
        try {
          const msg = JSON.parse(ev.data);
          if (isMonitor) {
            if (msg.type === "ticket_called") {
              announceTicketOnTv(msg.display_number, msg.short_counter || msg.counter);
              refreshMonitorInPlace(msg);
              return;
            }
            if (msg.type === "refresh" || msg.type === "counter_sync") {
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
              document.getElementById("turn-counter").textContent = msg.short_counter || msg.counter;
              document.getElementById("turn-msg").textContent = msg.message;
              dlg.showModal();
              return;
            }
          }

          if (document.querySelector('[data-supervisor-live="1"]')) {
            await refreshSupervisorInPlace();
            return;
          }

          if (
            msg.type === "refresh" ||
            msg.type === "counter_sync" ||
            msg.type === "reload" ||
            msg.type === "ticket_called"
          ) {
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
