---
description: "Ultra-minimalistyczny, monochromatyczny system projektowy trybu ciemnego dla centrum monitorowania pogody kosmicznej."
---

## Overview

System projektowy stworzony dla aplikacji monitorującej pogodę kosmiczną w estetyce technicznego, surowego i precyzyjnego centrum operacyjnego (inspirowanego narzędziami Vercel / Linear / HUD). Interfejs opiera się wyłącznie na skali szarości od głębokiej czerni po czystą biel, z mikro-akcentami semantycznymi stosowanymi oszczędnie wyłącznie dla wskaźników trendu. Wysoka gęstość informacji jest porządkowana przez wyraźną hierarchię typograficzną, siatkę Bento Grid, cienkie obramowania 1px oraz akcenty narożne (corner ticks).

## Colors

Wyłącznie tryb ciemny (Dark Mode First). Głębia budowana jest poprzez kontrast między tłem głównym (`canvas`), powierzchniami kart (`surface`) i stanami podniesionymi (`surface-elevated`), bez użycia cieni ani gradientów.

```yaml
colors:
  canvas: "#050505"
  on-canvas: "#FAFAFA"
  surface: "#0A0A0A"
  on-surface: "#FAFAFA"
  surface-elevated: "#121212"
  on-surface-elevated: "#FAFAFA"
  surface-subtle: "#1A1A1A"
  on-surface-subtle: "#FAFAFA"
  border-subtle: "#1C1C1C"
  border-default: "#2A2A2A"
  border-highlight: "#404040"
  text-primary: "#FAFAFA"
  text-secondary: "#888888"
  text-muted: "#525252"
  text-inverted: "#050505"
  accent-positive: "#34D399"
  on-accent-positive: "#050505"
  accent-negative: "#F87171"
  on-accent-negative: "#050505"
  accent-white: "#FFFFFF"
  on-accent-white: "#050505"
```

## Typography

Krój pisma to geometryczny bezszeryfowy **Inter** dla całego interfejsu. Wszystkie wartości liczbowe, statystyki, procenty, znaczniki czasu UTC i tabele muszą używać `tabular-nums` (`font-variant-numeric: tabular-nums`), aby cyfry równały się w pionie.

Ikony: wyłącznie inline SVG w stylu Lucide (`stroke-width: 1.5`, 16px w nawigacji, 14px w nagłówkach kart i przyciskach), bez czcionek ikonowych Material Symbols.

Icons: inline SVG

```yaml
typography:
  kpi-lg:
    fontFamily: "Inter"
    fontSize: 28px
    fontWeight: 600
    lineHeight: 34px
    letterSpacing: -0.5px
    fontFeature: "'tnum' 1, 'cv02' 1"
  kpi-md:
    fontFamily: "Inter"
    fontSize: 24px
    fontWeight: 600
    lineHeight: 30px
    letterSpacing: -0.4px
    fontFeature: "'tnum' 1"
  topbar-title:
    fontFamily: "Inter"
    fontSize: 14px
    fontWeight: 500
    lineHeight: 20px
    letterSpacing: 0px
  card-title:
    fontFamily: "Inter"
    fontSize: 13px
    fontWeight: 500
    lineHeight: 18px
    letterSpacing: 0px
  body-sm:
    fontFamily: "Inter"
    fontSize: 13px
    fontWeight: 400
    lineHeight: 18px
    letterSpacing: 0px
    fontFeature: "'tnum' 1"
  label-md:
    fontFamily: "Inter"
    fontSize: 12px
    fontWeight: 500
    lineHeight: 16px
    letterSpacing: 0px
    fontFeature: "'tnum' 1"
  micro-sm:
    fontFamily: "Inter"
    fontSize: 11px
    fontWeight: 400
    lineHeight: 15px
    letterSpacing: 0.1px
    fontFeature: "'tnum' 1"
```

## Layout & Spacing

Aplikacja korzysta ze sztywnego, responsywnego szkieletu (App Shell):
- **Pasek boczny (Left Sidebar)**: szerokość 52px na desktopie (tylko ikony z tooltipami, oddzielone poziomym separatorem 1px), na urządzeniach mobilnych zwijany do dolnego lub górnego paska nawigacji.
- **Górny pasek (Topbar)**: wysokość 52px, po lewej ikona modułu i tytuł widoku, po prawej oznaczenie `DEMO · dane symulowane` oraz zegar symulacji UTC.
- **Obszar roboczy (Bento Grid)**: siatka CSS Grid z równym odstępem `12px` lub `16px` oraz paddingiem zewnętrznym `16px`. Padding wewnątrz kart wynosi `16px` – `20px`.

```yaml
spacing:
  gutter-xs: 4px
  gutter-sm: 8px
  gutter-md: 12px
  gutter-lg: 16px
  gutter-xl: 20px
  section: 24px
  sidebar-w: 52px
  topbar-h: 52px
```

## Elevation & Depth

Brak cieni (`box-shadow`) i brak rozmyć tła (`backdrop-blur`). Głębię buduje się wyłącznie poprzez kontrast warstw (`canvas` #050505 → `surface` #0A0A0A → `surface-elevated` #121212), cienkie obramowania `1px solid` (`border-subtle` #1C1C1C), akcenty narożne w kształcie litery L (6px w kolorze `border-highlight` #404040) oraz wzory kreskowania SVG w wykresach.

## Shapes

Subtelne, techniczne zaokrąglenia rogów (`6px` dla kart i przycisków, `2px` dla komórek heatmapy i segmentów pasków postępu, `9999px` dla pigułek wartości). Unikać dużych zaokrągleń (`16px+`).

```yaml
rounded:
  xs: 2px
  sm: 4px
  DEFAULT: 6px
  md: 8px
  full: 9999px
```

## Motion & Micro-interaction

Ruch jest natychmiastowy i mechaniczny: zmiana stanu przycisków i wierszy trwa `100ms`, przejścia paneli `150ms`. Animowane są wyłącznie `opacity`, `transform` oraz kolory obramowań i tła.

```yaml
motion:
  state-change:
    duration: 100ms
    delay: 0ms
    timingFunction: ease-out
  surface-enter:
    duration: 150ms
    delay: 0ms
    timingFunction: cubic-bezier(0.2, 0, 0, 1)
```

## Voice & Content Strategy

Język interfejsu: **polski**. Ton techniczny, zwięzły, operacyjny — statusy opisywane tekstem (np. „Spokojne warunki”, „Przekroczenie progu”, „Brak świeżego Bz”, „Brak prognozy — brak świeżego pomiaru Bz”), bez ozdobników marketingowych. Wszystkie czasy podawane w formacie **UTC** (`HH:MM:SS UTC` lub `HH:MM UTC`), jednostki w nawiasach kwadratowych (`[nT]`, `[km/s]`, `[cm⁻³]`).

## Components

Component implementations live as individual HTML sticker sheet files in
`components/`. Each file contains the canonical, styled HTML components with
`<!-- COMPONENT: name -->` comment markers. Read each file before use.

- **Badge** → `@components/badge.html` — `badge-numeric`, `badge-dot`
- **Button** → `@components/button.html` — `button-primary`, `button-icon`, `button-with-icon`
- **Card** → `@components/card.html` — `card-elevated`, `card-action`, `card-interactive`, `card-interactive-2`
- **Table** → `@components/table.html` — `table-standard`, `table-interactive`, `table-selectable`

## Do's and Don'ts

- **Zawsze** stosuj `tabular-nums` dla każdej liczby, procentu i czasu UTC.
- **Zawsze** używaj cienkich obramowań 1px i technicznych znaczników narożnych (corner ticks) zamiast cieni.
- **Zawsze** opisuj statusy tekstem; kolory semantyczne (`accent-positive`, `accent-negative`) rezerwuj wyłącznie dla małych wskaźników trendu lub progu, nigdy na dużych powierzchniach.
- **Nigdy** nie używaj dużych zaokrągleń rogów (`rounded-2xl` / `rounded-3xl`) na kartach.
- **Nigdy** nie przeładowuj paska bocznego tekstem — utrzymuj go jako wąski pasek ikon.
- **Nigdy** nie używaj kolorowych palet w wykresach — stosuj skalę szarości, linie przerywane, wypełnienia wzorami SVG oraz wysokokontrastowe białe pigułki wartości.
