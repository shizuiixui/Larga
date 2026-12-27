import { useEffect, useMemo, useState } from "react";
import { Loader2, Plus, RefreshCw, Users } from "lucide-react";
import DatePickerPill from "./components/DatePickerPill";
import LocationBar from "./components/LocationBar";
import ReportSheet from "./components/ReportSheet";
import RouteCard from "./components/RouteCard";
import TripCard from "./components/TripCard";
import {
  fetchLocationEta,
  fetchRecentReports,
  fetchTripForecasts,
} from "./lib/api";
import { getNext7DaysPH } from "./lib/time";

const ROUTE_LABELS = {
  "lingayen-to-pasay": {
    origin: "Lingayen Terminal",
    destination: "Pasay Rotonda",
  },
  "pasay-to-lingayen": {
    origin: "Pasay Rotonda",
    destination: "Lingayen Terminal",
  },
  "lingayen-to-cubao": {
    origin: "Lingayen Terminal",
    destination: "Cubao, Quezon City",
  },
  "cubao-to-lingayen": {
    origin: "Cubao, Quezon City",
    destination: "Lingayen Terminal",
  },
};

export default function App() {
  const days = useMemo(() => getNext7DaysPH(), []);

  // Persist user's last selected corridor locally (no login needed!)
  const [hub, setHub] = useState(() => localStorage.getItem("larga_hub") || "pasay");
  const [fromLingayen, setFromLingayen] = useState(
    () => localStorage.getItem("larga_dir") !== "from_manila"
  );
  const [selectedDate, setSelectedDate] = useState(days[0].value);
  const [expressOnly, setExpressOnly] = useState(false);
  const [expandedIdx, setExpandedIdx] = useState(0);

  const [forecast, setForecast] = useState(null);
  const [loading, setLoading] = useState(true);
  const [slowLoad, setSlowLoad] = useState(false);
  const [error, setError] = useState("");

  const [locationInfo, setLocationInfo] = useState(null);
  const [locLoading, setLocLoading] = useState(false);
  const [locError, setLocError] = useState("");

  const [recentReports, setRecentReports] = useState([]);
  const [reportOpen, setReportOpen] = useState(false);
  const [toast, setToast] = useState("");

  const routeId = fromLingayen ? `lingayen-to-${hub}` : `${hub}-to-lingayen`;
  const fallbackNames = ROUTE_LABELS[routeId];

  useEffect(() => {
    localStorage.setItem("larga_hub", hub);
    localStorage.setItem("larga_dir", fromLingayen ? "from_lingayen" : "from_manila");
  }, [hub, fromLingayen]);

  async function loadForecast(signal) {
    setLoading(true);
    setError("");
    try {
      const data = await fetchTripForecasts(routeId, selectedDate, signal);
      if (signal?.aborted) return;
      setForecast(data);
      const bestIdx = (data.trips || []).findIndex((t) => t.is_best);
      setExpandedIdx(bestIdx >= 0 ? bestIdx : 0);
    } catch (err) {
      if (err.name === "AbortError") return;
      setError(err.message || "Unable to reach Larga API.");
    } finally {
      if (!signal?.aborted) {
        setLoading(false);
      }
    }
  }

  async function loadReports(signal) {
    try {
      const res = await fetchRecentReports(routeId, 3, signal);
      if (signal?.aborted) return;
      setRecentReports(res.reports || []);
    } catch (err) {
      if (err.name === "AbortError") return;
      setRecentReports([]);
    }
  }

  useEffect(() => {
    const controller = new AbortController();
    loadForecast(controller.signal);
    loadReports(controller.signal);
    // Re-calculate location ETA if user already set a location
    if (locationInfo?.lastQuery || locationInfo?.lastCoords) {
      refreshLocationForRoute(routeId, locationInfo);
    }
    return () => controller.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [routeId, selectedDate]);

  async function refreshLocationForRoute(targetRouteId, prevInfo) {
    setLocLoading(true);
    setLocError("");
    try {
      const res = await fetchLocationEta({
        routeId: targetRouteId,
        lat: prevInfo.lastCoords?.lat,
        lon: prevInfo.lastCoords?.lon,
        query: prevInfo.lastQuery,
      });
      setLocationInfo({
        ...res,
        lastQuery: prevInfo.lastQuery,
        lastCoords: prevInfo.lastCoords,
      });
    } catch (err) {
      setLocError(err.message);
    } finally {
      setLocLoading(false);
    }
  }

  async function handleSearchAddress(query) {
    setLocLoading(true);
    setLocError("");
    try {
      const res = await fetchLocationEta({ routeId, query });
      setLocationInfo({ ...res, lastQuery: query, lastCoords: null });
    } catch (err) {
      setLocError(err.message);
    } finally {
      setLocLoading(false);
    }
  }

  function handleUseGps() {
    if (!navigator.geolocation) {
      setLocError("GPS is not supported in this browser.");
      return;
    }
    setLocLoading(true);
    setLocError("");
    navigator.geolocation.getCurrentPosition(
      async (pos) => {
        try {
          const coords = {
            lat: pos.coords.latitude,
            lon: pos.coords.longitude,
          };
          const res = await fetchLocationEta({
            routeId,
            lat: coords.lat,
            lon: coords.lon,
          });
          setLocationInfo({ ...res, lastQuery: null, lastCoords: coords });
        } catch (err) {
          setLocError(err.message);
        } finally {
          setLocLoading(false);
        }
      },
      () => {
        setLocLoading(false);
        setLocError("Location permission denied. Type your town name instead.");
      },
      { enableHighAccuracy: false, timeout: 8000 }
    );
  }

  useEffect(() => {
    if (!loading) {
      setSlowLoad(false);
      return;
    }
    const timer = setTimeout(() => setSlowLoad(true), 3500);
    return () => clearTimeout(timer);
  }, [loading]);

  const allTrips = forecast?.trips || [];
  const visibleTrips = expressOnly
    ? allTrips.filter((t) => t.service_type === "Express")
    : allTrips;

  const isLiveModel = forecast?.model_info?.data_source === "mongodb_atlas";
  const modelLabel = isLiveModel ? "AI Forecast · Live" : "AI Forecast · Beta";

  return (
    <div className="min-h-screen bg-[#FAF8F5] text-[#18181B] flex flex-col">
      {/* Responsive Header */}
      <header className="sticky top-0 z-30 bg-[#FAF8F5]/90 backdrop-blur-md border-b border-[#EFEAE0]">
        <div className="max-w-5xl mx-auto px-4 sm:px-6 py-3.5 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <img
              src="/icon.svg"
              alt="Larga logo"
              className="w-9 h-9 rounded-xl shadow-sm shrink-0"
            />
            <div>
              <div className="font-extrabold text-xl leading-none tracking-[-0.03em]">
                larga<span className="text-[#D93829]">.</span>
              </div>
              <div className="text-[11px] text-[#6B7280] mt-0.5">
                Pangasinan ↔ Metro Manila
              </div>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <span className="inline-flex items-center gap-1.5 text-[11px] font-semibold px-3 py-1.5 rounded-full bg-white border border-[#E5E7EB] text-[#52525B]">
              <span className="w-1.5 h-1.5 rounded-full bg-[#10B981]" />
              Victory Liner
            </span>
            <button
              type="button"
              onClick={() => setReportOpen(true)}
              className="hidden md:inline-flex items-center gap-1.5 text-xs font-semibold px-3.5 py-2 rounded-xl bg-[#18181B] text-white hover:opacity-90 transition cursor-pointer"
            >
              <Plus className="w-3.5 h-3.5" />
              1-Tap Report
            </button>
          </div>
        </div>
      </header>

      {/* Main Content: 1-col Mobile -> 2-col Editorial Desktop */}
      <main className="flex-1 w-full max-w-5xl mx-auto px-4 sm:px-6 py-5 pb-24 md:pb-10">
        <div className="grid grid-cols-1 md:grid-cols-12 gap-5 md:gap-6 items-start">
          {/* LEFT COLUMN (Mobile top, Desktop sticky sidebar) */}
          <div className="md:col-span-5 md:sticky md:top-20 space-y-3.5">
            <LocationBar
              locationInfo={locationInfo}
              loading={locLoading}
              error={locError}
              onSearchAddress={handleSearchAddress}
              onUseGps={handleUseGps}
              onClear={() => {
                setLocationInfo(null);
                setLocError("");
              }}
            />

            <RouteCard
              origin={fallbackNames.origin}
              destination={fallbackNames.destination}
              originWeather={forecast?.weather?.origin}
              destWeather={forecast?.weather?.destination}
              hub={hub}
              onSelectHub={(h) => {
                setHub(h);
                setExpressOnly(false);
              }}
              onSwap={() => setFromLingayen((prev) => !prev)}
            />

            {/* Mobile-only compact live terminal report pulse */}
            {recentReports.length > 0 && (
              <div className="md:hidden rounded-2xl bg-white border border-[#E5E7EB] px-3.5 py-2.5 shadow-[0_2px_8px_rgba(0,0,0,0.03)] flex items-center justify-between gap-2 text-xs">
                <div className="flex items-center gap-2 min-w-0">
                  <Users className="w-3.5 h-3.5 text-[#D93829] shrink-0" strokeWidth={2.2} />
                  <span className="truncate text-[#52525B]">
                    <strong className="text-[#18181B]">Terminal pulse:</strong> Wait{" "}
                    {recentReports[0].terminal_wait_minutes}m · Crowd{" "}
                    {recentReports[0].crowd_level}/5
                  </span>
                </div>
                <span className="text-[10px] text-[#9CA3AF] shrink-0">
                  {recentReports[0].timestamp_ph}
                </span>
              </div>
            )}

            {/* Desktop-only Live Corridor Conditions & Recent Commuter Reports */}
            <div className="hidden md:block rounded-2xl bg-white border border-[#E5E7EB] p-4 shadow-[0_2px_8px_rgba(0,0,0,0.03)] space-y-3">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-bold text-[#18181B]">
                  Live Corridor Conditions
                </span>
                <span
                  className={`text-[10px] font-mono font-semibold px-2 py-0.5 rounded-full ${
                    isLiveModel
                      ? "bg-[#DCFCE7] text-[#15803D]"
                      : "bg-[#FAF8F5] text-[#52525B] border border-[#E5E7EB]"
                  }`}
                >
                  {modelLabel}
                </span>
              </div>

              <div className="grid grid-cols-2 gap-2 text-xs">
                <div className="p-2.5 rounded-xl bg-[#FAF8F5]">
                  <div className="text-[11px] text-[#6B7280] truncate">
                    {fallbackNames.origin}
                  </div>
                  <div className="font-bold mt-0.5">
                    {forecast?.weather?.origin?.label || "—"}
                  </div>
                </div>
                <div className="p-2.5 rounded-xl bg-[#FAF8F5]">
                  <div className="text-[11px] text-[#6B7280] truncate">
                    {fallbackNames.destination}
                  </div>
                  <div className="font-bold mt-0.5">
                    {forecast?.weather?.destination?.label || "—"}
                  </div>
                </div>
              </div>

              {recentReports.length > 0 && (
                <div className="pt-2.5 border-t border-[#F3F4F6] space-y-1.5">
                  <div className="text-[11px] font-semibold text-[#6B7280]">
                    Recent Commuter Reports
                  </div>
                  {recentReports.map((rep, i) => (
                    <div
                      key={i}
                      className="text-[11px] flex items-center justify-between text-[#52525B]"
                    >
                      <span className="truncate">
                        Wait {rep.terminal_wait_minutes}m · Crowd {rep.crowd_level}/5
                        {rep.note ? ` — ${rep.note}` : ""}
                      </span>
                      <span className="text-[10px] text-[#9CA3AF] shrink-0 ml-2">
                        {rep.timestamp_ph}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>

          {/* RIGHT COLUMN: Upcoming Victory Liner Trips */}
          <div className="md:col-span-7 space-y-3">
            {/* Date Picker Pill + All | Express Segmented Control */}
            <div className="flex items-center justify-between gap-2">
              <div className="inline-flex items-center gap-2">
                <DatePickerPill
                  days={days}
                  value={selectedDate}
                  onChange={setSelectedDate}
                />
                {!loading && (
                  <span className="text-xs font-medium text-[#6B7280]">
                    ({visibleTrips.length})
                  </span>
                )}
              </div>

              <div className="inline-flex p-0.5 rounded-full bg-[#E5E7EB]">
                <button
                  type="button"
                  onClick={() => {
                    setExpressOnly(false);
                    const bestIdx = allTrips.findIndex((t) => t.is_best);
                    setExpandedIdx(bestIdx >= 0 ? bestIdx : 0);
                  }}
                  className={`text-[11px] font-semibold px-3.5 py-1 rounded-full transition cursor-pointer ${
                    !expressOnly
                      ? "bg-[#18181B] text-white"
                      : "text-[#52525B] hover:text-[#18181B]"
                  }`}
                >
                  All
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setExpressOnly(true);
                    const expTrips = allTrips.filter((t) => t.service_type === "Express");
                    const bestIdx = expTrips.findIndex((t) => t.is_best);
                    setExpandedIdx(bestIdx >= 0 ? bestIdx : 0);
                  }}
                  className={`text-[11px] font-semibold px-3.5 py-1 rounded-full transition cursor-pointer ${
                    expressOnly
                      ? "bg-[#18181B] text-white"
                      : "text-[#52525B] hover:text-[#18181B]"
                  }`}
                >
                  Express
                </button>
              </div>
            </div>

            {/* Loading / Error / Empty / Trip List */}
            {loading ? (
              <div className="space-y-3">
                {slowLoad && (
                  <div className="rounded-2xl bg-white border border-[#E5E7EB] px-4 py-3 flex items-center gap-2.5 text-xs text-[#52525B] shadow-[0_2px_8px_rgba(0,0,0,0.03)]">
                    <Loader2 className="w-4 h-4 text-[#D93829] animate-spin shrink-0" />
                    <span>
                      Waking up Larga&apos;s forecast server (~25s on first visit)...
                    </span>
                  </div>
                )}
                {[0, 1, 2].map((n) => (
                  <div
                    key={n}
                    className="h-32 rounded-2xl bg-white border border-[#E5E7EB] animate-pulse p-4 space-y-3"
                  >
                    <div className="h-4 w-32 bg-[#F3F4F6] rounded-full" />
                    <div className="h-6 w-48 bg-[#F3F4F6] rounded-lg" />
                    <div className="h-4 w-40 bg-[#FAF8F5] rounded-md" />
                  </div>
                ))}
              </div>
            ) : error ? (
              <div className="rounded-2xl bg-white border border-[#FEE2E2] p-5 text-center space-y-3">
                <p className="text-sm font-semibold text-[#B91C1C]">
                  Could not load live forecasts
                </p>
                <p className="text-xs text-[#6B7280]">{error}</p>
                <button
                  type="button"
                  onClick={loadForecast}
                  className="inline-flex items-center gap-1.5 text-xs font-semibold px-4 py-2 rounded-xl bg-[#18181B] text-white cursor-pointer"
                >
                  <RefreshCw className="w-3.5 h-3.5" />
                  Retry
                </button>
              </div>
            ) : visibleTrips.length === 0 ? (
              <div className="rounded-2xl bg-white border border-[#E5E7EB] p-6 text-center space-y-2">
                <p className="text-sm font-bold text-[#18181B]">
                  {expressOnly
                    ? "No Express trips remaining on this corridor"
                    : "No more scheduled trips left today"}
                </p>
                <p className="text-xs text-[#6B7280]">
                  {expressOnly
                    ? "Switch back to All to see 2x2 Inner Cities departures."
                    : "Select Tomorrow in the date picker above to view early morning buses."}
                </p>
                {!expressOnly && days[1] && (
                  <button
                    type="button"
                    onClick={() => setSelectedDate(days[1].value)}
                    className="mt-1 text-xs font-semibold px-4 py-2 rounded-xl bg-[#D93829] text-white cursor-pointer"
                  >
                    View {days[1].label}
                  </button>
                )}
              </div>
            ) : (
              <div className="space-y-3">
                {visibleTrips.map((trip, idx) => (
                  <TripCard
                    key={`${trip.time_24h}-${trip.bus_class}`}
                    trip={trip}
                    isExpanded={idx === expandedIdx}
                    onToggle={() => setExpandedIdx(idx === expandedIdx ? -1 : idx)}
                    minutesToTerminal={locationInfo?.minutes_to_terminal ?? null}
                  />
                ))}
              </div>
            )}

            {/* Disclaimer Footer */}
            <p className="text-[11px] text-center text-[#9CA3AF] pt-2 leading-relaxed">
              Independent commute forecaster · Not affiliated with Victory Liner, Inc.
              <br className="sm:hidden" /> Fares &amp; schedules may vary by stop and operator.
            </p>
          </div>
        </div>
      </main>

      {/* Mobile Sticky 1-Tap Report CTA */}
      <div className="md:hidden fixed bottom-0 inset-x-0 z-30 bg-[#FAF8F5]/95 backdrop-blur-md border-t border-[#EFEAE0] px-4 py-3">
        <button
          type="button"
          onClick={() => setReportOpen(true)}
          className="w-full max-w-md mx-auto py-3 px-4 rounded-2xl bg-[#18181B] text-white font-bold text-xs flex items-center justify-between active:scale-[0.99] transition cursor-pointer"
        >
          <span>At the terminal right now?</span>
          <span className="px-2.5 py-0.5 rounded-lg bg-[#D93829] text-white">
            + 1-Tap Report
          </span>
        </button>
      </div>

      {/* 1-Tap Report Bottom Sheet / Modal */}
      <ReportSheet
        open={reportOpen}
        routeId={routeId}
        routeLabel={`${fallbackNames.origin} → ${fallbackNames.destination}`}
        onClose={() => setReportOpen(false)}
        onSubmitted={() => {
          setToast("Salamat! Terminal report saved.");
          loadReports();
          setTimeout(() => setToast(""), 3000);
        }}
      />

      {/* Success Toast */}
      {toast && (
        <div className="fixed bottom-20 md:bottom-6 right-4 left-4 md:left-auto z-50 max-w-sm mx-auto rounded-xl bg-[#10B981] text-white text-xs font-semibold px-4 py-3 shadow-lg text-center">
          {toast}
        </div>
      )}
    </div>
  );
}
