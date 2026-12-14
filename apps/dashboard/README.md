# Space weather dashboard

This React and TypeScript dashboard uses Vite for development and builds, and Oxlint for linting. The offline demo starts with the three [shared API v1 JSON examples](../../packages/contracts/examples/api) and also offers simulated scenarios. See the [design system](design.md).

## Run with Docker Compose

Follow the [Compose setup](../../infrastructure/compose/README.md#dashboard) to start the dashboard and local data services. Open [the dashboard](http://127.0.0.1:8080/) and select **API** from **Tryb**. Docker builds the frontend and serves it with a proxy to the API.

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

Run `npm test` to check the demo scenarios, API integration, UTC display, and forecast links.

## Read measurements and forecasts from the local API

Select **API** from **Tryb** in the header. When developing the frontend with Vite, start the data services as described in the [Compose setup](../../infrastructure/compose/README.md). Vite forwards relative `/api` requests to `http://127.0.0.1:8000`. Keep the development server on loopback because it proxies the local unauthenticated API.

- **Przegląd** shows the current application forecast, three recent blocks, the latest readings and three hours of measurements. The forecast and measurement requests report their status and response times independently.
- **Historia** lists the eight most recent forecast blocks served by the API in its original order. Filter them by time or model result, then select a row for the UTC issue time and target window, model version, and provenance. The list is empty until a forecast reaches storage. Check that the local model is installed and the streaming producer and consumer are running. A stored block can report insufficient data and have no probability.
- The current forecast and history details show how many of the 180 input minutes contained Bz, By and speed together, and how many contained density and speed together. Both `kp-g1-v3` and `kp-g1-v4` require at least 60 minutes in each group. The panel uses the counts stored with the forecast and shows the deficit for each group when inputs are insufficient. Older v1 records show Bz coverage. For an unfamiliar feature version, the panel shows the forecast result and marks coverage unavailable.
- Use **Zobacz pomiary w oknie wejściowym** in the current forecast or history details to open the three-hour measurement window ending at that block's start in UTC. The link carries the simulation run when applicable. The view excludes measurements at the block start and measurements received after it. These readings describe the available input window. They may differ from the samples used by the model.
- **Pomiary** shows a configurable window from 1 to 24 hours. To select a historical window, enter its exclusive end in **Koniec okna (UTC, opcjonalny)** and select **Zastosuj**. Clear the end field and apply again to resume the rolling window.
- The applied measurements window stays selected when you navigate between views within the same data source.
- Forecasts, rolling measurement windows, and latest readings refresh every 60 seconds. A request times out after 10 seconds. If a request fails, **Ponów** requests the same data again. Retained results show the time of the last successful response. A retained forecast expires when its target window ends.
- Select **Demo** to play local scenarios and inspect example forecasts offline.

## View a simulation run

With the local stack and streaming model running, publish a scenario from the repository root:

```powershell
docker compose -f infrastructure/compose/compose.yaml run --rm simulator storm --run-id dashboard-storm
```

In **Tryb**, select **Symulacja**, enter the printed `run_id` (here `dashboard-storm`), and click **Pokaż symulację**. You can also open [the run directly](http://127.0.0.1:8080/#/historia?run_id=dashboard-storm). The URL keeps the run ID across views and all three API endpoints receive it. Use **API** to return to real data or **Demo** to play offline scenarios.

The simulator publishes measurements for the hours leading into its printed forecast block. In **Historia**, open a forecast and follow **Zobacz pomiary w oknie wejściowym** to see those hours even after the rolling window has passed. You can also set the block start as **Koniec okna** in **Pomiary**. The forecast usually appears within two minutes. These results come from synthetic inputs and are labeled as simulated.

## Walk through the demo

The sidebar opens the overview, measurements, and forecast history. The header labels every scenario as **Dane demo**. The offline examples use synthetic data, with a separate run ID for each scenario.

- In **Przykładowe odpowiedzi API**, the overview shows fresh Bz and stale plasma. Open the 12:00 UTC forecast in **Historia** and follow **Zobacz pomiary z tego okresu**. The forecast input window excludes the Bz readings received after 12:00 UTC. Change the range to **Ostatnie 3 godziny** to see those readings in measurement history.
- In **Przekroczenie progu**, the v4 forecast is above the threshold in its record. In **Brak świeżego Bz**, the current forecast shows a deficit for Bz, By and speed. History also shows a separate result of 0%.
- In **Brak części pomiarów gęstości**, the current forecast shows a deficit for density and speed. **Brak danych** shows the empty states for measurements and forecasts.
- In **Przerwa i wznowienie strumienia**, the current forecast shows deficits for both groups. Playback advances the demo UTC clock by one minute per second. Restart returns to 12:05 UTC. The first resumed Bz reading arrives at 12:21 UTC. The stored coverage for the existing forecast stays fixed during playback.

## Source layout

- `src/app/` assembles the dashboard and handles navigation and mode selection.
- `src/views/` contains the overview, measurements, and history. The measurements view keeps sample selection local and uses the selected time window to request data in API mode.
- `src/components/` holds reusable UI, including charts, forecast tables, and demo controls.
- `src/data/` holds the API types, HTTP client, request lifecycle, adapter, local scenarios, playback, and selectors.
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

`hours` accepts whole numbers from 1 to 24 and defaults to 3. `end_utc` is exclusive and defaults to the server's response time. The forecast contract defines a `limit` from 1 to 100 with a default of 8. Omit `run_id` for real data or supply a simulation run ID. [API specification](../../packages/contracts/api.md)

The adapter in `src/data/dashboardAdapter.ts` consumes the three typed responses, keeps their records intact, and adds numeric timestamps for filtering and plotting. Each stream has its own times and freshness. A null value or rejected quality flag breaks the chart line. The line also breaks when consecutive samples are farther apart than the latest response's freshness window. The forecast window includes only records received by the block start. The views format probabilities and thresholds as percentages. `npm run build` checks the API type cases in `tests/api-v1.types.ts` against representative examples.
