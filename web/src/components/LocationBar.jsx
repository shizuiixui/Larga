import { useState } from "react";
import { Crosshair, Loader2, MapPin, X } from "lucide-react";

export default function LocationBar({
  locationInfo,
  loading,
  error,
  onSearchAddress,
  onUseGps,
  onClear,
}) {
  const [query, setQuery] = useState("");
  const [editing, setEditing] = useState(false);

  function handleSubmit(e) {
    e.preventDefault();
    if (!query.trim()) return;
    onSearchAddress(query.trim());
    setEditing(false);
  }

  return (
    <div className="space-y-1">
      <div className="rounded-2xl bg-white border border-[#E5E7EB] px-3.5 py-2.5 shadow-[0_2px_8px_rgba(0,0,0,0.03)] flex items-center justify-between gap-2.5">
        <div className="flex items-center gap-2.5 min-w-0 flex-1">
          <MapPin className="w-4 h-4 text-[#D93829] shrink-0" strokeWidth={2.2} />
          <div className="min-w-0 flex-1">
            <div className="text-[10px] font-semibold uppercase tracking-wider text-[#6B7280]">
              Your Location
            </div>

            {editing ? (
              <form onSubmit={handleSubmit} className="flex items-center gap-1.5 mt-0.5">
                <input
                  type="text"
                  autoFocus
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  onBlur={() => {
                    if (!query.trim()) setEditing(false);
                  }}
                  placeholder="Enter town or city (e.g. Binmaley, Makati)"
                  className="w-full text-xs font-semibold text-[#18181B] bg-transparent outline-none placeholder:text-[#9CA3AF]"
                />
                <button
                  type="submit"
                  className="text-[11px] font-bold text-[#D93829] shrink-0 cursor-pointer"
                >
                  Set
                </button>
              </form>
            ) : (
              <button
                type="button"
                onClick={() => setEditing(true)}
                className="w-full text-left text-xs font-bold text-[#18181B] truncate mt-0.5 cursor-pointer hover:text-[#D93829] transition-colors"
              >
                {loading
                  ? "Calculating travel to terminal..."
                  : locationInfo
                    ? `${locationInfo.label} · ${locationInfo.minutes_to_terminal}m to terminal`
                    : "Enter town or tap GPS for head-out time"}
              </button>
            )}
          </div>
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          {locationInfo && !loading && !editing && (
            <button
              type="button"
              onClick={() => {
                setQuery("");
                onClear?.();
              }}
              title="Clear saved location"
              className="w-7 h-7 rounded-full bg-[#FAF8F5] border border-[#E5E7EB] flex items-center justify-center text-[#6B7280] hover:text-[#18181B] hover:border-[#D1D5DB] active:scale-95 transition cursor-pointer"
            >
              <X className="w-3.5 h-3.5" strokeWidth={2.2} />
            </button>
          )}
          <button
            type="button"
            onClick={onUseGps}
            disabled={loading}
            title="Use current GPS location"
            className="w-8 h-8 rounded-full bg-[#FAF8F5] border border-[#E5E7EB] flex items-center justify-center hover:border-[#D93829] active:scale-95 transition cursor-pointer disabled:opacity-50"
          >
            {loading ? (
              <Loader2 className="w-3.5 h-3.5 text-[#18181B] animate-spin" />
            ) : (
              <Crosshair className="w-3.5 h-3.5 text-[#18181B]" strokeWidth={2.2} />
            )}
          </button>
        </div>
      </div>

      {error && (
        <p className="text-[11px] text-[#B91C1C] px-2">{error}</p>
      )}
    </div>
  );
}
