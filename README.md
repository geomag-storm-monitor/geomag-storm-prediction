# Monitoring geomagnetyczny

Szkielet systemu wczesnego wykrywania burz geomagnetycznych na podstawie telemetrii z punktu L1. FastAPI odpowiada za akwizycję danych, publikację w Kafce i transmisję rezultatów do dashboardu React przez Server-Sent Events (SSE). Trening i wnioskowanie są przewidziane w osobnym procesie Spark MLlib. Python pozwala utrzymać wspólny język dla backendu, ekstrakcji danych i części ML.

## Uruchomienie lokalne

Wymagania: Python 3.11+ i Node.js 20.19+ lub 22.12+. Polecenia poniżej są przeznaczone dla PowerShell i zaczynają się w katalogu projektu.

**Terminal 1 — backend FastAPI**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --port 8000
```

**Terminal 2 — frontend React**

```powershell
cd frontend
npm.cmd ci
npm.cmd run dev
```

Dashboard działa pod [localhost:5173](http://localhost:5173), a dokumentacja OpenAPI jest dostępna pod [127.0.0.1:8000/docs](http://127.0.0.1:8000/docs). W trybie domyślnym backend generuje telemetrię co 5 sekund i wylicza wynik demonstracyjny. Kliknięcie **Wyślij symulację** z wartościami startowymi generuje testowy alert G1+ widoczny w zakładce **Symulacja**. Wyniki demonstracyjne pochodzą z prostej reguły progowej.

## Tryb NOAA + Kafka

Po zatrzymaniu backendu demonstracyjnego uruchom w katalogu projektu:

```powershell
docker compose up -d kafka
docker compose run --rm kafka-topics
$env:APP_MODE = "kafka"
$env:ENABLE_SIMULATION = "true"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --port 8000
```

Backend łączy aktywne pomiary NOAA SWPC po czasie i satelicie. Publikuje kompletne rekordy z ostatnich 10 minut i przy kolejnych odczytach pomija już wysłane identyfikatory w tym okresie. Identyfikator NOAA jest deterministyczny, więc Spark może deduplikować zdarzenia również po restarcie backendu. Pole `source` pozwala grupować symulacje osobno i wykluczyć je z archiwum produkcyjnego.

| Zmienna | Ustawienie domyślne |
|---|---|
| `APP_MODE` | `demo`. Ustaw `kafka`, aby uruchomić integrację z NOAA i brokerem. |
| `KAFKA_BOOTSTRAP_SERVERS` | `127.0.0.1:9092`. Proces Spark w tej samej sieci Compose użyje `kafka:19092`. |
| `NOAA_POLL_SECONDS` | `60` |
| `ENABLE_SIMULATION` | `true` w trybie demo, `false` w trybie Kafka. |

Dashboard korzysta z lokalnej pamięci jednego procesu backendu. Po restarcie buduje historię z nowych zdarzeń. Backend przechowuje do 60 pomiarów i 20 predykcji na źródło. Ścieżki `/api/dashboard` i `/api/stream` zwracają ten sam format migawki. `POST /api/simulations` przyjmuje cztery wartości pomiarowe i zwraca przyjęty rekord.

## Kontrakt Kafka

**`solar-wind.telemetry.v1`** — backend publikuje, Spark odczytuje. Klucz Kafki ma postać `source:spacecraft` z wartością `local` dla danych symulowanych.

```json
{
  "schema_version": 1,
  "event_id": "noaa-example",
  "observed_at": "2026-12-02T10:00:00Z",
  "source": "noaa",
  "spacecraft": "DSCOVR",
  "speed_km_s": 720,
  "density_cm3": 14.2,
  "bt_nt": 19.5,
  "bz_gsm_nt": -13.1
}
```

**`solar-wind.predictions.v1`** — Spark publikuje, backend odczytuje i przekazuje wynik do React przez SSE. `telemetry_id` wskazuje pomiar, dla którego przygotowano klasyfikację, np. ostatni pomiar w oknie. `event_id` wyniku powinien być stabilny przy ponownym przetwarzaniu tego samego wyniku.

```json
{
  "schema_version": 1,
  "event_id": "prediction-example",
  "telemetry_id": "noaa-example",
  "evaluated_at": "2026-12-02T10:00:05Z",
  "source": "noaa",
  "classifier": "spark",
  "model_version": "rf-v1",
  "g1_or_higher": true,
  "probability": 0.81
}
```

Wiadomości mają format UTF-8 JSON. Czasy zawierają strefę (zalecane UTC). W trybie Kafka pola `source` przyjmują `noaa` lub `simulation`. `spacecraft` i `probability` mogą mieć wartość `null`.

## Integracja części Spark

- **Warstwa wsadowa** — przygotowanie `solar_wind.csv`, dołączenie historycznego indeksu Kp i trening modelu z etykietą G1+ (`Kp >= 5`). Przed treningiem trzeba ustalić horyzont predykcji i przesunięcie pomiarów z L1 względem etykiety, a podział treningu i walidacji wykonać chronologicznie. [Skala NOAA](https://www.swpc.noaa.gov/noaa-scales-explanation)
- **Warstwa strumieniowa** — odczyt telemetrii z Kafki, przetwarzanie według czasu pomiaru, agregacja okien i obliczenie tych samych cech co podczas treningu. Wynik zapisywany w Parquet i publikowany do tematu predykcji.
- **Dashboard** — aktywny odbiór predykcji z Kafki przez FastAPI i wyświetlanie wyników. Po uruchomieniu trybu Kafka widok czeka na pierwszą wiadomość z tematu predykcji.

Notebook, dane historyczne, trening, zadanie Spark Structured Streaming i zapis Parquet są doimplementowania. Adapter korzysta z plików `rtsw_wind_1m.json` i `rtsw_mag_1m.json`. [Zmiana formatu NOAA SWPC](https://www.weather.gov/media/notification/pdf_2026/scn26-21_Data_Format_Changes_Impacting_SWPC_Products.pdf)
