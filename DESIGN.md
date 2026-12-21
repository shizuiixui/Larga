---
name: Larga Design System
version: 1.0.0
description: Clean, playful, editorial mobile-first transit UI for Larga (Pangasinan <-> Metro Manila AI Commute Forecaster), structured in the VoltAgent/awesome-design-md format.
colors:
  canvas: "#FAF8F5"
  surface: "#FFFFFF"
  surface-subtle: "#F3F4F6"
  ink: "#18181B"
  ink-secondary: "#52525B"
  ink-muted: "#6B7280"
  ink-faint: "#9CA3AF"
  hairline: "#E5E7EB"
  hairline-warm: "#EFEAE0"
  primary: "#D93829"
  accent-dot: "#FBBF24"
  success-bg: "#DCFCE7"
  success-text: "#15803D"
  express-bg: "#ECFDF5"
  express-text: "#047857"
  warning-bg: "#FEF3C7"
  warning-text: "#B45309"
  danger-bg: "#FEE2E2"
  danger-text: "#B91C1C"
  rain-bg: "#EFF6FF"
  rain-text: "#1D4ED8"
typography:
  sans: "Plus Jakarta Sans"
  mono: "JetBrains Mono"
  wordmark: { family: "Plus Jakarta Sans", weight: 800, tracking: "-0.03em", transform: "lowercase" }
  departure-time: { family: "JetBrains Mono", size: "18px", weight: 800, tracking: "-0.02em", features: "tabular-nums" }
  fare-regular: { family: "Plus Jakarta Sans", size: "16px", weight: 800, features: "tabular-nums" }
  fare-discount: { family: "Plus Jakarta Sans", size: "10px", weight: 500, color: "#047857" }
  body: { family: "Plus Jakarta Sans", size: "14px", weight: 500 }
  micro: { family: "Plus Jakarta Sans", size: "11px", weight: 600 }
---

# Larga — `DESIGN.md`

## 1. Visual Theme & Atmosphere
Larga blends **editorial warmth** with **transit-board precision**. Think of a modern, approachable boarding pass designed for real Filipino provincial commuters checking Victory Liner trips on their phone before heading to Lingayen, Cubao, or Pasay terminal.

- **Mood:** Calm, trustworthy, scannable in 2 seconds, zero clutter.
- **Tactile contrast:** Warm off-white paper canvas (`#FAF8F5`) paired with crisp white cards (`#FFFFFF`) and delicate `1px` hairlines (`#E5E7EB`).
- **No AI slop:** Strictly zero emojis in UI chrome, zero neon gradients, and zero walls of prose.

## 2. Color Palette & Roles
- **Canvas (`#FAF8F5`):** Page background and recessed pills inside cards. Gives warmth without competing with data.
- **Surface (`#FFFFFF`):** Interactive cards (Location Bar, Route Card, Victory Liner Trip Cards, Report Sheet).
- **Primary Brand (`#D93829` — Victory Red):** Active corridor pill (`Pasay Corridor` / `Cubao Corridor`), `To` route dot, `Best` trip badge, selected card border (`2px`), `Head out` departure highlight, and the `larga.` wordmark period.
- **Editorial Ink (`#18181B`):** Primary headings, departure times, regular fares, active segmented tabs (`All | Express`), and primary dark CTA buttons.
- **Semantic Status Pills (soft tint + high-contrast text):**
  - **Light crowd:** `#DCFCE7` bg / `#15803D` text
  - **Moderate crowd:** `#FEF3C7` bg / `#B45309` text
  - **Packed:** `#FEE2E2` bg / `#B91C1C` text
  - **Express / 20% Discounted Fare:** `#ECFDF5` bg / `#047857` text
  - **Rain Indicator:** `#EFF6FF` bg / `#1D4ED8` text

## 3. Typography Rules
- **Wordmark (`larga.`):** `Plus Jakarta Sans` ExtraBold (800), lowercase, tight tracking (`-0.03em`), with the trailing period in `#D93829`.
- **Times & Schedules (`6:00 PM → 10:52 PM`):** `JetBrains Mono` Bold/ExtraBold with `tabular-nums` so departure columns align cleanly across stacked cards.
- **Fares (`₱611` / `₱489 disc.`):** `Plus Jakarta Sans` ExtraBold (`16px`, `tabular-nums`) for regular fare, stacked directly above `10px` Medium `#047857` discounted fare.
- **Micro-copy & Tags:** Keep SHAP tags to 2–3 words max (e.g., `-20m Express`, `+12m Rush`, `Dry roads`).

## 4. Component Stylings
- **Location Bar:** Rounded `16px` white card with a crisp Lucide `MapPin` (`#D93829`), editable town/city input, and a circular `32px` GPS `Crosshair` button (`#FAF8F5` fill).
- **Route Card (`From → To`):**
  - Left track: hollow `#18181B` origin circle → `1.5px` vertical dashed `#9CA3AF` line → solid `#D93829` destination circle.
  - Inline weather pills (`Dry` / `Light rain`) tucked cleanly on the right of each terminal row — never in a redundant floating bar.
  - Circular `36px` `ArrowUpDown` swap button on the right.
  - Bottom 2-column corridor pills (`rounded-full`): active in `#D93829` + white text, inactive in `#F3F4F6` + `#52525B` text.
- **Filter Row:** Compact `Today, Dec 21 ▾` 7-day date dropdown on the left + segmented `All | Express` pill (`#E5E7EB` track, `#18181B` active thumb) on the right.
- **Victory Liner Trip Card:**
  - `16px` padding, `16px` border-radius (`rounded-2xl`), `1px #E5E7EB` border (`2px #D93829` when expanded).
  - Top row: `Best` + `Deluxe · Express` / `2x2 · Inner Cities` badges on the left; dual fares (`₱611` + `₱489 disc.`) on the right.
  - Middle row: `6:00 PM → 10:52 PM` + `4h 52m ride` on the left; crowd pill (`Light crowd` / `Moderate crowd` / `Packed`) on the right.
  - Bottom row: 2–3 concise SHAP chips on `#FAF8F5` surface.
  - Expanded footer (1 clean line): `Head out 5:23 PM` on the left, `22m travel + 15m early` on the right.
- **1-Tap Report Sheet:** Mobile bottom sheet (`rounded-t-[28px]`) / desktop centered modal (`rounded-3xl`) with 4 wait-time chips (`~10m`, `~20m`, `~35m`, `60m+`), 1–5 crowd buttons, optional short note, and full-width `#D93829` submit button.

## 5. Layout Principles
- **Mobile-first base (`390px`):** `16px` horizontal padding, `12px–14px` vertical spacing between cards, sticky bottom `1-Tap Report` bar so primary content stays thumb-reachable.
- **Desktop container:** `max-w-5xl` (`1024px`) centered with `24px` gutter.
- **Zero login wall:** App opens directly into live forecasts; corridor preference persists in `localStorage`.

## 6. Depth & Elevation
- **Flat-editorial hierarchy:** Rely on canvas-vs-surface contrast (`#FAF8F5` vs `#FFFFFF`) and `1px` hairlines (`#E5E7EB`) instead of heavy shadows.
- **Card shadow (subtle only):** `0 2px 8px rgba(0, 0, 0, 0.03)` — barely visible lift, never dark grey drop shadows.

## 7. Do's and Don'ts
- **Do** use Lucide SVG icons (`strokeWidth={2.2}`) consistently across all controls.
- **Do** show both Regular and 20% discounted fares directly on every trip card (no extra discount toggle needed).
- **Do** include the independent forecaster disclaimer in the footer (`Not affiliated with Victory Liner, Inc. Fares & schedules may vary.`).
- **Don't** use emojis (`📍`, `🕒`, `⚡`, `🎓`, `✦`) in UI labels, buttons, or badges.
- **Don't** add generic date/passenger/transfer bars (`1 adult`, `Fewest transfers`) that don't fit direct provincial buses.
- **Don't** dump full paragraph explanations inside collapsed trip cards — keep cards scannable in 2 seconds.

## 8. Responsive Behavior
- **`< 768px` (Mobile PWA):** Single column (`LocationBar` → `RouteCard` → `Date + All/Express` → `TripCards` → sticky bottom `1-Tap Report` bar).
- **`>= 768px` (Desktop Web):** 12-column grid (`md:grid-cols-12`):
  - Left 5 columns (sticky): `LocationBar`, `RouteCard`, and `Live Corridor Conditions` (dual-city weather + ML model badge + recent commuter reports).
  - Right 7 columns: `Date + All/Express` filter row + stacked `TripCards` + footer disclaimer.
  - Sticky mobile CTA moves cleanly into the top navbar as `+ 1-Tap Report`.

## 9. Agent Prompt Guide
> When modifying or adding UI in `web/`, follow `DESIGN.md`: keep the `#FAF8F5` warm paper canvas, `#FFFFFF` `1px #E5E7EB` cards, `#D93829` Victory Red primary accents, `Plus Jakarta Sans` + `JetBrains Mono` (`tabular-nums`) typography, crisp Lucide SVG icons, zero emojis, concise 2-word SHAP chips, and responsive 1-col mobile to 2-col desktop layout.
