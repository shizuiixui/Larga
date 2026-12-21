import { useState } from "react";
import { X } from "lucide-react";
import { submitCommuterReport } from "../lib/api";

const WAIT_OPTIONS = [
  { label: "~10m", value: 10 },
  { label: "~20m", value: 20 },
  { label: "~35m", value: 35 },
  { label: "60m+", value: 60 },
];

export default function ReportSheet({ open, routeId, routeLabel, onClose, onSubmitted }) {
  const [waitMins, setWaitMins] = useState(20);
  const [crowdLevel, setCrowdLevel] = useState(3);
  const [note, setNote] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  if (!open) return null;

  async function handleSubmit(e) {
    e.preventDefault();
    setSubmitting(true);
    setError("");
    try {
      await submitCommuterReport({
        route_id: routeId,
        terminal_wait_minutes: waitMins,
        crowd_level: crowdLevel,
        bus_line: "Victory Liner",
        note: note.trim(),
      });
      setNote("");
      onSubmitted?.();
      onClose();
    } catch (err) {
      setError(err.message || "Could not save report. Is FastAPI running?");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 bg-black/45 backdrop-blur-[1px] flex items-end sm:items-center justify-center p-0 sm:p-4"
      onClick={onClose}
    >
      <div
        className="w-full max-w-md rounded-t-[28px] sm:rounded-3xl bg-white border border-[#E5E7EB] p-5 space-y-4 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="w-10 h-1 rounded-full bg-[#E5E7EB] mx-auto sm:hidden" />

        <div className="flex items-start justify-between gap-2">
          <div>
            <h2 className="font-bold text-base text-[#18181B]">1-Tap Terminal Report</h2>
            <p className="text-xs text-[#6B7280] mt-0.5">{routeLabel} · Victory Liner</p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="w-8 h-8 rounded-full bg-[#FAF8F5] border border-[#E5E7EB] flex items-center justify-center text-[#52525B] cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          {/* Wait time quick chips */}
          <div className="space-y-1.5">
            <label className="block text-xs font-semibold text-[#52525B]">
              Estimated queue wait
            </label>
            <div className="grid grid-cols-4 gap-2">
              {WAIT_OPTIONS.map((opt) => (
                <button
                  key={opt.value}
                  type="button"
                  onClick={() => setWaitMins(opt.value)}
                  className={`py-2 rounded-xl text-xs font-mono font-bold border transition cursor-pointer ${
                    waitMins === opt.value
                      ? "bg-[#D93829] text-white border-[#D93829]"
                      : "bg-white text-[#52525B] border-[#E5E7EB] hover:border-[#D93829]"
                  }`}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          </div>

          {/* Crowd level 1-5 */}
          <div className="space-y-1.5">
            <div className="flex items-center justify-between text-xs">
              <span className="font-semibold text-[#52525B]">Terminal crowd</span>
              <span className="text-[11px] text-[#6B7280]">1 = Empty · 5 = Packed</span>
            </div>
            <div className="grid grid-cols-5 gap-2">
              {[1, 2, 3, 4, 5].map((lvl) => (
                <button
                  key={lvl}
                  type="button"
                  onClick={() => setCrowdLevel(lvl)}
                  className={`py-2 rounded-xl text-xs font-mono font-bold border transition cursor-pointer ${
                    crowdLevel === lvl
                      ? "bg-[#18181B] text-white border-[#18181B]"
                      : "bg-white text-[#52525B] border-[#E5E7EB] hover:border-[#18181B]"
                  }`}
                >
                  {lvl}
                </button>
              ))}
            </div>
          </div>

          {/* Optional note */}
          <input
            type="text"
            maxLength={200}
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder="Optional note (e.g. Long line before 6 PM trip)"
            className="w-full text-xs px-3.5 py-2.5 rounded-xl bg-[#FAF8F5] border border-[#E5E7EB] text-[#18181B] placeholder:text-[#9CA3AF] outline-none focus:border-[#D93829]"
          />

          {error && <p className="text-xs text-[#B91C1C]">{error}</p>}

          <button
            type="submit"
            disabled={submitting}
            className="w-full py-3 rounded-2xl bg-[#D93829] text-white font-bold text-sm hover:opacity-95 active:scale-[0.99] transition cursor-pointer disabled:opacity-60"
          >
            {submitting ? "Saving report..." : "Submit Report"}
          </button>
        </form>
      </div>
    </div>
  );
}
