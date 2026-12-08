# Space weather dashboard

This React and TypeScript dashboard uses Vite for development and builds, and Oxlint for linting. The demo uses local synthetic fixtures. See the [design system](design.md) and [issue #9](https://github.com/geomag-storm-monitor/geomag-storm-prediction/issues/9).

## Local development

Use Node.js 20.19+ on the Node 20 line or Node.js 22.12 or later, with npm.
From the repository root, run:

```sh
cd apps/dashboard
npm ci
npm run dev
```

Open the localhost URL printed by Vite.

Run `npm run lint` to check the source and `npm run build` to type-check and create the production bundle in `dist/`. Run `npm run preview` to serve that bundle locally.

Run `npm test` to check the synthetic scenarios, measurement windows and freshness, UTC display, and forecast links.

## Walk through the demo

The sidebar opens the overview, measurements, and forecast history. Use the scenario selector on any screen to switch between quiet conditions, an alert threshold crossing, missing fresh Bz, and a simulated stream interruption. Playback advances the simulated UTC clock by one minute per second. Restart returns to 12:05 UTC. The interrupted stream resumes at 12:21 UTC in the playback.

In the missing-Bz scenario, open the first forecast in history and follow **Zobacz pomiary z tego okresu** to inspect the gap in its input window.

## Source layout

- `src/app/` assembles the dashboard and handles navigation. It calls the demo data hook once for all views.
- `src/views/` contains the overview, measurements, and history. Filters and sample selection stay within their respective views.
- `src/components/` holds reusable UI, including charts, forecast tables, and demo controls.
- `src/data/` holds the view-facing data types, selectors, fixtures, and playback. A future API client can map shared contracts to these view-facing types.
- `src/lib/` and `src/styles/` contain formatting, forecast links, and dashboard styling.
