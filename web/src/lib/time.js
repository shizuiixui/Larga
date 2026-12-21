/**
 * Format total minutes into "4h 52m"
 */
export function formatDuration(totalMinutes) {
  const mins = Math.max(0, Math.round(totalMinutes || 0));
  const h = Math.floor(mins / 60);
  const m = mins % 60;
  return h > 0 ? `${h}h ${m}m` : `${m}m`;
}

/**
 * Subtract (travelToTerminal + earlyBuffer) from a "6:00 PM" departure string.
 * Returns e.g. "5:23 PM".
 */
export function computeHeadOutTime(time12h, travelToTerminalMins, earlyBufferMins = 15) {
  if (!time12h) return "";
  const [hm, ampm] = time12h.trim().split(" ");
  let [h, m] = hm.split(":").map(Number);
  if (ampm === "PM" && h !== 12) h += 12;
  if (ampm === "AM" && h === 12) h = 0;

  let total = h * 60 + m - (travelToTerminalMins + earlyBufferMins);
  if (total < 0) total += 24 * 60;
  const nh = Math.floor(total / 60) % 24;
  const nm = total % 60;
  const suffix = nh >= 12 ? "PM" : "AM";
  const h12 = nh % 12 === 0 ? 12 : nh % 12;
  return `${h12}:${String(nm).padStart(2, "0")} ${suffix}`;
}

/**
 * Generate the next 7 dates in Philippine Standard Time (UTC+8).
 */
export function getNext7DaysPH() {
  const nowUtcMs = Date.now();
  const phOffsetMs = 8 * 60 * 60 * 1000;
  const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const weekdays = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

  const days = [];
  for (let i = 0; i < 7; i++) {
    const d = new Date(nowUtcMs + phOffsetMs + i * 24 * 60 * 60 * 1000);
    const yyyy = d.getUTCFullYear();
    const mm = String(d.getUTCMonth() + 1).padStart(2, "0");
    const dd = String(d.getUTCDate()).padStart(2, "0");
    const value = `${yyyy}-${mm}-${dd}`;
    const shortDate = `${months[d.getUTCMonth()]} ${d.getUTCDate()}`;
    const label =
      i === 0
        ? `Today, ${shortDate}`
        : i === 1
          ? `Tomorrow, ${shortDate}`
          : `${weekdays[d.getUTCDay()]}, ${shortDate}`;
    days.push({ value, label });
  }
  return days;
}
