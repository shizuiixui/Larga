import { useEffect, useRef, useState } from "react";
import { Calendar, Check, ChevronDown } from "lucide-react";

export default function DatePickerPill({ days, value, onChange }) {
  const [open, setOpen] = useState(false);
  const containerRef = useRef(null);

  const selected = days.find((d) => d.value === value) || days[0];

  useEffect(() => {
    if (!open) return;

    function handleClickOutside(e) {
      if (containerRef.current && !containerRef.current.contains(e.target)) {
        setOpen(false);
      }
    }

    function handleKeyDown(e) {
      if (e.key === "Escape") setOpen(false);
    }

    document.addEventListener("mousedown", handleClickOutside);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("mousedown", handleClickOutside);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [open]);

  return (
    <div ref={containerRef} className="relative inline-block">
      <button
        type="button"
        onClick={() => setOpen((prev) => !prev)}
        aria-haspopup="listbox"
        aria-expanded={open}
        className={`inline-flex items-center gap-1.5 bg-white border rounded-full px-3.5 py-1.5 text-xs font-bold text-[#18181B] transition cursor-pointer shadow-[0_2px_8px_rgba(0,0,0,0.03)] ${
          open ? "border-[#D93829]" : "border-[#E5E7EB] hover:border-[#D1D5DB]"
        }`}
      >
        <Calendar className="w-3.5 h-3.5 text-[#D93829]" strokeWidth={2.2} />
        <span>{selected?.label}</span>
        <ChevronDown
          className={`w-3.5 h-3.5 text-[#6B7280] transition-transform ${
            open ? "rotate-180" : ""
          }`}
          strokeWidth={2.2}
        />
      </button>

      {open && (
        <div
          role="listbox"
          className="absolute left-0 mt-2 w-48 rounded-2xl bg-white border border-[#E5E7EB] p-1.5 shadow-xl z-40 space-y-0.5"
        >
          {days.map((day) => {
            const isSelected = day.value === value;
            return (
              <button
                key={day.value}
                type="button"
                role="option"
                aria-selected={isSelected}
                onClick={() => {
                  onChange(day.value);
                  setOpen(false);
                }}
                className={`w-full flex items-center justify-between px-3 py-2 rounded-xl text-xs transition cursor-pointer ${
                  isSelected
                    ? "bg-[#FAF8F5] font-bold text-[#18181B]"
                    : "font-medium text-[#52525B] hover:bg-[#FAF8F5] hover:text-[#18181B]"
                }`}
              >
                <span>{day.label}</span>
                {isSelected && (
                  <Check className="w-3.5 h-3.5 text-[#D93829]" strokeWidth={2.5} />
                )}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
