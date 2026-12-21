import { computeHeadOutTime, formatDuration } from "../lib/time";

function crowdStyle(level) {
  if (level === "Light") return "bg-[#DCFCE7] text-[#15803D]";
  if (level === "Moderate") return "bg-[#FEF3C7] text-[#B45309]";
  return "bg-[#FEE2E2] text-[#B91C1C]";
}

function tagStyle(tone) {
  if (tone === "good") return "bg-[#FAF8F5] text-[#047857]";
  if (tone === "warn") return "bg-[#FAF8F5] text-[#B45309]";
  return "bg-[#FAF8F5] text-[#52525B]";
}

export default function TripCard({ trip, isExpanded, onToggle, minutesToTerminal }) {
  const isExpress = trip.service_type === "Express";
  const crowdText = trip.crowd_level === "Packed" ? "Packed" : `${trip.crowd_level} crowd`;
  const travelMins = minutesToTerminal ?? 15;
  const hasCustomLocation = minutesToTerminal != null;
  const headOut = computeHeadOutTime(trip.time_12h, travelMins, trip.early_buffer_minutes);

  return (
    <div
      role="button"
      tabIndex={0}
      onClick={onToggle}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          onToggle();
        }
      }}
      className={`rounded-2xl bg-white p-4 space-y-2.5 transition cursor-pointer shadow-[0_2px_8px_rgba(0,0,0,0.03)] ${
        isExpanded
          ? trip.is_best
            ? "border-2 border-[#D93829]"
            : "border-2 border-[#18181B]"
          : "border border-[#E5E7EB] hover:border-[#D1D5DB]"
      }`}
    >
      {/* Top row: Badges + Dual Fares */}
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 flex-wrap">
          {trip.is_best && (
            <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded-full bg-[#D93829] text-white">
              Best
            </span>
          )}
          <span
            className={`text-[10px] font-bold uppercase px-2 py-0.5 rounded-full ${
              isExpress
                ? "bg-[#ECFDF5] text-[#047857]"
                : "bg-[#F3F4F6] text-[#52525B]"
            }`}
          >
            {trip.bus_class} · {trip.service_type}
          </span>
        </div>

        <div className="text-right leading-tight shrink-0 tabular-nums">
          <div className="font-extrabold text-base leading-none text-[#18181B]">
            ₱{trip.fare_regular_php ?? "—"}
          </div>
          {trip.fare_discounted_php != null && (
            <div className="text-[10px] font-medium text-[#047857] mt-0.5">
              ₱{trip.fare_discounted_php} disc.
            </div>
          )}
        </div>
      </div>

      {/* Middle row: Departure -> Arrival + Crowd pill */}
      <div className="flex items-center justify-between gap-2">
        <div>
          <div className="text-lg font-extrabold tracking-tight font-mono tabular-nums text-[#18181B]">
            {trip.time_12h} <span className="text-[#9CA3AF]">→</span> {trip.arrival_12h}
          </div>
          <div className="text-xs text-[#6B7280] mt-0.5">
            {formatDuration(trip.road_minutes)} ride
          </div>
        </div>
        <span
          className={`text-[11px] font-semibold px-2.5 py-1 rounded-full shrink-0 ${crowdStyle(trip.crowd_level)}`}
        >
          {crowdText}
        </span>
      </div>

      {/* Scannable SHAP tags */}
      <div className="flex flex-wrap gap-1.5">
        {(trip.tags || []).map((tag, idx) => (
          <span
            key={idx}
            className={`text-[11px] font-medium px-2 py-0.5 rounded-md ${tagStyle(tag.tone)}`}
          >
            {tag.text}
          </span>
        ))}
      </div>

      {/* Expanded 1-line Head Out breakdown */}
      {isExpanded && (
        <div className="pt-2.5 border-t border-[#F3F4F6] flex items-center justify-between gap-2 text-xs">
          <span className="font-semibold text-[#18181B]">
            Head out <span className="text-[#D93829] font-mono">{headOut}</span>
          </span>
          <span className="text-[11px] text-[#6B7280] text-right">
            {hasCustomLocation
              ? `${travelMins}m travel + ${trip.early_buffer_minutes}m early`
              : `Est. 15m travel + ${trip.early_buffer_minutes}m early`}
          </span>
        </div>
      )}
    </div>
  );
}
