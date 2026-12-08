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
- `src/data/` holds the view-facing types, selectors, fixtures, playback, and TypeScript definitions for the API payloads.
- `src/lib/` and `src/styles/` contain formatting, forecast links, and dashboard styling.

## API v1 types

Import query and response types from `src/data/api-v1.ts`. For example, from a file in `src/`:

```ts
import type { MeasurementsQuery, MeasurementsResponse } from './data/api-v1'

const query: MeasurementsQuery = { hours: 3, end_utc: '2026-12-08T12:00:00Z' }

function magneticSeries(response: MeasurementsResponse) {
  return response.mag
}
```

`hours` accepts whole numbers from 1 to 24 and defaults to 3. `end_utc` is exclusive and defaults to the server's response time. `limit` accepts whole numbers from 1 to 100 and defaults to 8. Omit `run_id` for real data or supply a simulation run ID. These types describe payloads at compile time. The documented ranges and timestamp validity are rules for the future API integration. [API specification](../../packages/contracts/api.md)

The API types preserve snake_case fields, UTC timestamps, independently timed measurement series, and probabilities on the 0–1 scale. The demo view models in `src/data/types.ts` use epoch minutes, combined samples, and percentages. A future adapter can translate between them. `npm run build` checks the API type cases in `tests/api-v1.types.ts` against representative examples.
