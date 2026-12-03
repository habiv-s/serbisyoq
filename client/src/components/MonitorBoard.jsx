import { useEffect, useMemo, useState } from 'react';

const DEFAULT_MEDIA_SLIDES = [
  {
    type: 'placeholder',
    title: 'Videos | Images cascading',
    subtitle: 'Public Employment Service Office — Upload images or videos from the Admin Monitor Display panel',
  },
  {
    type: 'placeholder',
    title: 'PESO Digital Queue & Employment Services',
    subtitle: 'Please prepare your required documents and monitor this screen or your phone for your turn.',
  },
];

const FALLBACK_CARDS = [
  { code: 'J', name: 'Job Fair', currentTicket: null, upNextTicket: null },
  { code: 'L', name: 'LRA', currentTicket: null, upNextTicket: null },
  { code: 'S', name: 'SRA', currentTicket: null, upNextTicket: null },
  { code: 'R', name: 'Recommendation', currentTicket: null, upNextTicket: null },
];

function formatQueueNumber(raw, fallbackCode) {
  if (!raw) return `${fallbackCode} ---`;
  return String(raw).replace('-', ' ');
}

export function MonitorBoard({ snapshot, highlightedQueueNumber = null }) {
  const [slideIndex, setSlideIndex] = useState(0);

  const mediaSlides = useMemo(() => {
    const dbMedia = snapshot?.monitorMedia || [];
    if (dbMedia.length > 0) {
      return dbMedia.map((m) => ({
        id: m.id,
        type: m.media_type,
        src: m.url,
        title: m.title,
      }));
    }
    return DEFAULT_MEDIA_SLIDES;
  }, [snapshot?.monitorMedia]);

  const slideDurationMs = Math.max(
    3000,
    Number(snapshot?.monitorSettings?.slide_duration_seconds || 8) * 1000
  );

  useEffect(() => {
    setSlideIndex(0);
  }, [mediaSlides.length]);

  useEffect(() => {
    if (mediaSlides.length <= 1) return undefined;
    const timer = setInterval(() => {
      setSlideIndex((prev) => (prev + 1) % mediaSlides.length);
    }, slideDurationMs);
    return () => clearInterval(timer);
  }, [mediaSlides.length, slideDurationMs]);

  const cards =
    snapshot?.categoryCards && snapshot.categoryCards.length > 0
      ? snapshot.categoryCards.slice(0, 4)
      : FALLBACK_CARDS;

  const activeSlide = mediaSlides[slideIndex % mediaSlides.length] || DEFAULT_MEDIA_SLIDES[0];

  return (
    <div className="flex flex-1 flex-col gap-5 overflow-hidden px-6 py-5">
      {/* Main Cascading Videos | Images Stage */}
      <section className="relative flex min-h-[260px] flex-1 items-center justify-center overflow-hidden rounded-2xl border-2 border-[#2B6A44] bg-[#E8F1EC] shadow-inner">
        {activeSlide.type === 'video' ? (
          <video
            key={activeSlide.src}
            src={activeSlide.src}
            autoPlay
            muted
            loop
            playsInline
            className="h-full w-full object-contain bg-black"
          />
        ) : activeSlide.type === 'image' ? (
          <img
            key={activeSlide.src}
            src={activeSlide.src}
            alt={activeSlide.title || 'PESO Announcement Media'}
            className="h-full w-full object-contain transition-opacity duration-700"
          />
        ) : (
          <div key={slideIndex} className="px-8 text-center transition-opacity duration-700">
            <p className="text-3xl font-semibold tracking-tight text-[#1E5B3A] sm:text-4xl lg:text-5xl">
              {activeSlide.title}
            </p>
            {activeSlide.subtitle && (
              <p className="mt-3 text-sm font-medium text-[#2E6F4B]/80 sm:text-base lg:text-lg">
                {activeSlide.subtitle}
              </p>
            )}
          </div>
        )}

        {/* Caption pill for uploaded image/video */}
        {(activeSlide.type === 'image' || activeSlide.type === 'video') && activeSlide.title && (
          <div className="absolute bottom-3 left-4 rounded-full bg-black/60 px-3.5 py-1 text-xs font-semibold text-white backdrop-blur-sm">
            {activeSlide.title}
          </div>
        )}

        {/* Subtle cascade slide indicators */}
        {mediaSlides.length > 1 && (
          <div className="absolute bottom-3 right-4 flex items-center gap-1.5 rounded-full bg-white/70 px-2.5 py-1.5 backdrop-blur-sm">
            {mediaSlides.map((s, idx) => (
              <span
                key={`${s.title}-${idx}`}
                className={`h-2 rounded-full transition-all ${
                  idx === slideIndex % mediaSlides.length
                    ? 'w-6 bg-[#1E5B3A]'
                    : 'w-2 bg-[#1E5B3A]/35'
                }`}
              />
            ))}
          </div>
        )}
      </section>

      {/* Bottom 4 Queue Cards Row (Alternating Maroon & Forest Green) */}
      <section className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-4">
        {cards.map((card, idx) => {
          const isMaroon = idx % 2 === 0;
          const accentBg = isMaroon ? 'bg-[#7B0F14]' : 'bg-[#0D4A27]';
          const accentText = isMaroon ? 'text-[#7B0F14]' : 'text-[#0D4A27]';
          const currentNumber = card.currentTicket?.queue_number || null;
          const upNextNumber = card.upNextTicket?.queue_number || null;
          const isHighlighted =
            highlightedQueueNumber && currentNumber === highlightedQueueNumber;

          return (
            <div
              key={card.code}
              className={`overflow-hidden rounded-2xl border border-[#D4CECC] bg-white shadow-sm transition-all ${
                isHighlighted ? 'scale-[1.02] ring-4 ring-amber-400' : ''
              }`}
            >
              {/* Colored top cap bar */}
              <div className={`h-2 w-full ${accentBg}`} />

              {/* Current Serving Number */}
              <div className="px-4 py-5 text-center">
                <p className={`text-4xl font-bold tracking-wide xl:text-5xl ${accentText}`}>
                  {formatQueueNumber(currentNumber, card.code)}
                </p>
              </div>

              {/* Dashed divider */}
              <div className="mx-4 border-t border-dashed border-[#C9BEBA]" />

              {/* Up Next */}
              <div className="px-4 py-3 text-center">
                <p className="text-sm font-medium text-[#755A55] xl:text-base">
                  Up next: {upNextNumber ? formatQueueNumber(upNextNumber, card.code) : '---'}
                </p>
              </div>
            </div>
          );
        })}
      </section>
    </div>
  );
}
