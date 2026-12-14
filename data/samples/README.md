# Próbki danych

## NOAA SWPC: wiatr słoneczny w czasie rzeczywistym

Wycinek dwóch publicznych plików, na których będzie działać kolektor. To **rzeczywiste pomiary**, nie symulacja.

| Plik | Źródło | Rekordy | Pola |
|---|---|---|---|
| [noaa_rtsw_mag_1m_sample.json](noaa_rtsw_mag_1m_sample.json) | [rtsw_mag_1m.json](https://services.swpc.noaa.gov/json/rtsw/rtsw_mag_1m.json) | 15 | 22 |
| [noaa_rtsw_wind_1m_sample.json](noaa_rtsw_wind_1m_sample.json) | [rtsw_wind_1m.json](https://services.swpc.noaa.gov/json/rtsw/rtsw_wind_1m.json) | 15 | 31 |

- **Pobrano:** 8 grudnia 2026 r., około 16:02 UTC.
- **Zakres pomiarów:** 15:52–15:56 UTC, źródła `SOLAR1`, `ACE` i `IMAP`.
- **Przetworzenie:** wybrano rekordy z tego zakresu. Nazwy pól, wartości i kolejność rekordów pozostały bez zmian; zmieniono układ tekstu na jeden rekord w wierszu.
- **Warunki użycia:** informacje amerykańskiej służby pogodowej są w domenie publicznej, o ile nie zaznaczono inaczej ([zastrzeżenia NWS](https://www.weather.gov/disclaimer)).

Pełne pliki obejmują mniej więcej ostatnią dobę i mają około 1,6 MB oraz 2,8 MB, dlatego nie trafiają do repozytorium.

## Pola używane w projekcie

| Pole NOAA | Pole w [`measurement-v1`](../../packages/contracts/README.md) | Znaczenie |
|---|---|---|
| `time_tag` | `measurement_time_utc` | czas pomiaru; bez oznaczenia strefy, przyjmujemy UTC |
| `source` | `source` | satelita |
| `active` | — | publikujemy tylko `true` |
| `overall_quality` | `quality` | ocena jakości; do cech wchodzi `0` |
| `bz_gsm` | `bz_gsm_nt` | składowa Bz w układzie GSM, nT |
| `by_gsm` | `by_gsm_nt` | składowa By w układzie GSM, nT |
| `proton_speed` | `speed_km_s` | prędkość protonów, km/s |
| `proton_density` | `density_cm3` | gęstość protonów, cm⁻³ |

Pozostałych pól projekt nie używa. Obejmują m.in. całkowite natężenie pola i jego pozostałe składowe, temperaturę i składowe prędkości protonów, pola dla cząstek alfa oraz flagi jakości.

## Wczytanie w notatniku

Z katalogu głównego repozytorium:

```python
import pandas as pd

mag = pd.read_json("data/samples/noaa_rtsw_mag_1m_sample.json")
wind = pd.read_json("data/samples/noaa_rtsw_wind_1m_sample.json")
mag[mag["active"]][["time_tag", "source", "bz_gsm", "overall_quality"]]
```
