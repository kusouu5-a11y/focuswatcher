# FocusWatcher — Design System (`Impeccable`)

## Color Tokens (Botanical-Tinted Warm Obsidian)
- Canvas: `#0D110F` (warm obsidian with subtle botanical-green tint — never pure `#000000` or cold `#0F172A`)
- Surface: `#131916` (elevated containers, context strip, telemetry strip)
- Elevated Control: `#1A221E` (inputs, secondary buttons, segmented switcher pill)
- Hover Surface: `#212B26`
- Hairline Border: `#242F29` (`1px` structural dividers; no `2px` heavy neon borders)
- Strong Border: `#33433B`
- Primary Ink: `#EDF2EF` (>15:1 contrast on canvas)
- Secondary Ink: `#9AA8A0` (>7:1 contrast on canvas)
- Muted Ink: `#6E7E75` (overline labels & timestamps)
- Emerald Accent: `#34D399` (brand, focus state, active eye iris)
- Emerald Fill / Ink: `#10B981` fill with `#042419` dark ink on primary CTA
- Amber Alert: `#FBBF24` (debouncing & AI checking)
- Coral Danger: `#F87171` (warning countdown, muted coral surface `#241415`, border `#562628`)
- Info Accent: `#7DD3FC` (self-corrected events)

## Typography
- Primary UI: `Segoe UI Variable Text`, `Segoe UI`
- Monospace: `Cascadia Mono`, `Consolas` (timers, process chips, URLs, timestamps)
- Hierarchy: App Title `18px` SemiBold, Hero Timer `24px` SemiBold Mono, Section Overlines `10.5px` Bold uppercase (`1px` tracking), Body/Inputs `13.5px`, Metadata `12px`.

## Layout Rules
- Borderless `QStackedWidget` controlled by a top bar segmented pill (`Fokus` | `Einstellungen`) — no `QTabWidget` nested boxes.
- Single horizontal Telemetry Strip divided by `1px` vertical hairlines instead of 4 equal metric cards.
- Editorial section dividers in Settings inside a borderless `QScrollArea`.
- Minimum interactive control height `38px–42px`, generous `12px–18px` padding.
