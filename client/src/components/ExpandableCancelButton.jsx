import { X } from 'lucide-react';

/**
 * Displays only an (×) icon button at rest; smoothly expands on hover to reveal "Cancel",
 * and triggers the cancellation confirmation modal when clicked.
 */
export function ExpandableCancelButton({ onClick, title = 'Cancel' }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={title}
      title={title}
      className="group inline-flex h-11 w-11 items-center justify-center overflow-hidden rounded-full border border-rose-300 bg-rose-50 px-3 text-rose-700 shadow-sm transition-all duration-300 hover:w-28 hover:justify-start hover:border-rose-600 hover:bg-rose-600 hover:text-white"
    >
      <X className="h-5 w-5 shrink-0" />
      <span className="max-w-0 overflow-hidden whitespace-nowrap text-sm font-bold opacity-0 transition-all duration-300 group-hover:ml-2 group-hover:max-w-[72px] group-hover:opacity-100">
        Cancel
      </span>
    </button>
  );
}
