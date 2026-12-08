# Space weather dashboard

This React and TypeScript dashboard uses Vite for development and builds, and Oxlint for linting. The offline demo starts with the three [shared API v1 JSON examples](../../packages/contracts/examples/api) and also offers simulated scenarios. See the [design system](design.md).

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

The sidebar opens the overview, measurements, and forecast history. The header labels every scenario as **Dane demo**. Simulated records also show their provenance.

- In **Przykładowe odpowiedzi API**, the overview shows fresh Bz and stale plasma. Open the 12:00 UTC forecast in **Historia** and follow **Zobacz pomiary z tego okresu**. The forecast input window excludes the Bz readings received after 12:00 UTC. Change the range to **Ostatnie 3 godziny** to see those readings in measurement history.
- In **Brak świeżego Bz**, history shows an unavailable current forecast and a historical result of 0%. **Brak danych** shows the empty states for measurements and forecasts.
- In **Przerwa i wznowienie strumienia**, playback advances the demo UTC clock by one minute per second. Restart returns to 12:05 UTC. The first resumed Bz reading arrives at 12:21 UTC.

## Source layout

- `src/app/` assembles the dashboard and handles navigation. It calls the demo data hook once for all views.
- `src/views/` contains the overview, measurements, and history. Filters and sample selection stay within their respective views.
- `src/components/` holds reusable UI, including charts, forecast tables, and demo controls.
- `src/data/` holds the API types, local scenarios, playback, adapter, and selectors.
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

The adapter in `src/data/dashboardAdapter.ts` consumes the three typed responses, keeps their records intact, and adds numeric timestamps for filtering and plotting. Each stream has its own times and freshness. A null value or rejected quality flag breaks the chart line. The line also breaks when consecutive samples are farther apart than the latest response's freshness window. The forecast window includes only records received by the block start. The views format probabilities and thresholds as percentages. `npm run build` checks the API type cases in `tests/api-v1.types.ts` against representative examples.
