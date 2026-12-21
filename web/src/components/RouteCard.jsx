import { ArrowUpDown } from "lucide-react";

function weatherPillStyle(label = "") {
  const lower = label.toLowerCase();
  if (lower.includes("rain")) {
    return "bg-[#EFF6FF] text-[#1D4ED8]";
  }
  return "bg-[#FAF8F5] text-[#52525B]";
}

export default function RouteCard({
  origin,
  destination,
  originWeather,
  destWeather,
  hub,
  onSelectHub,
  onSwap,
}) {
  return (
    <div className="rounded-2xl bg-white border border-[#E5E7EB] p-4 shadow-[0_2px_8px_rgba(0,0,0,0.04)] space-y-3.5">
      {/* From -> To with vertical dashed connector + inline weather pills */}
      <div className="flex items-center justify-between gap-2.5">
        <div className="flex items-stretch gap-3 flex-1 min-w-0">
          {/* Vertical dot -> dashed line -> red dot */}
          <div className="flex flex-col items-center py-1 shrink-0">
            <span className="w-2.5 h-2.5 rounded-full border-[2.5px] border-[#18181B]" />
            <div className="flex-1 my-1 border-l-[1.5px] border-dashed border-[#9CA3AF] min-h-[24px]" />
            <span className="w-2.5 h-2.5 rounded-full bg-[#D93829]" />
          </div>

          <div className="flex-1 min-w-0 space-y-2.5">
            <div className="flex items-center justify-between gap-2">
              <div className="min-w-0">
                <div className="text-[11px] leading-none text-[#6B7280]">From</div>
                <div className="text-sm font-bold text-[#18181B] leading-tight mt-0.5 truncate">
                  {origin}
                </div>
              </div>
              {originWeather?.label && (
                <span
                  className={`text-[10px] font-medium px-2 py-0.5 rounded-full shrink-0 ${weatherPillStyle(originWeather.label)}`}
                >
                  {originWeather.label}
                </span>
              )}
            </div>

            <div className="border-t border-[#F3F4F6]" />

            <div className="flex items-center justify-between gap-2">
              <div className="min-w-0">
                <div className="text-[11px] leading-none text-[#6B7280]">To</div>
                <div className="text-sm font-bold text-[#18181B] leading-tight mt-0.5 truncate">
                  {destination}
                </div>
              </div>
              {destWeather?.label && (
                <span
                  className={`text-[10px] font-medium px-2 py-0.5 rounded-full shrink-0 ${weatherPillStyle(destWeather.label)}`}
                >
                  {destWeather.label}
                </span>
              )}
            </div>
          </div>
        </div>

        <button
          type="button"
          onClick={onSwap}
          title="Swap origin and destination"
          className="w-9 h-9 rounded-full bg-[#FAF8F5] border border-[#E5E7EB] flex items-center justify-center shrink-0 hover:border-[#D93829] active:scale-95 transition cursor-pointer"
        >
          <ArrowUpDown className="w-4 h-4 text-[#18181B]" strokeWidth={2.2} />
        </button>
      </div>

      {/* Corridor pills */}
      <div className="grid grid-cols-2 gap-2">
        <button
          type="button"
          onClick={() => onSelectHub("pasay")}
          className={`text-xs font-semibold py-2 rounded-full transition cursor-pointer ${
            hub === "pasay"
              ? "bg-[#D93829] text-white"
              : "bg-[#F3F4F6] text-[#52525B] hover:bg-[#E5E7EB]"
          }`}
        >
          Pasay Corridor
        </button>
        <button
          type="button"
          onClick={() => onSelectHub("cubao")}
          className={`text-xs font-semibold py-2 rounded-full transition cursor-pointer ${
            hub === "cubao"
              ? "bg-[#D93829] text-white"
              : "bg-[#F3F4F6] text-[#52525B] hover:bg-[#E5E7EB]"
          }`}
        >
          Cubao Corridor
        </button>
      </div>
    </div>
  );
}
