# Źródła danych i pierwsza tabela treningowa Kp

## Cel prognozy

Aplikacja ma co trzy godziny szacować prawdopodobieństwo poziomu G1 lub wyższego w nadchodzącym trzygodzinnym bloku UTC. Klasę `1` przypisujemy, gdy ostateczny Kp wynosi co najmniej `5−` (14 trzecich jednostki Kp). Klasę `0` przypisujemy, gdy Kp jest niższy. NOAA oznacza wartość 4,67 jako G1 w prognozie trzygodzinnej. Dashboard opisuje wynik jako prognozę aplikacji. [Przykład prognozy NOAA](https://www.ngdc.noaa.gov/stp/space-weather/swpc-products/daily_reports/3day_forecast/2026/11/202611160030three_day_forecast.txt)

## Źródła danych

| Źródło | Dane i zastosowanie |
|---|---|
| NOAA SWPC Real-Time Solar Wind | Dane na żywo z satelitów w pobliżu L1. Pole magnetyczne dostarcza `Bz` w GSM [nT], a dane plazmy dostarczają prędkość [km/s] i gęstość protonów [cm⁻³]. Pobieramy minutowe rekordy oznaczone przez NOAA jako `active` i zachowujemy `source` osobno dla obu strumieni. Zapisujemy też czas pomiaru i rzeczywisty czas pierwszego odbioru. [Pole magnetyczne](https://services.swpc.noaa.gov/json/rtsw/rtsw_mag_1m.json) · [Plazma](https://services.swpc.noaa.gov/json/rtsw/rtsw_wind_1m.json) · [Opis pól](https://www.weather.gov/media/notification/pdf_2026/scn26-21_Data_Format_Changes_Impacting_SWPC_Products.pdf#page=2) |
| NOAA NCEI — DSCOVR | Historia treningowa. Używamy minutowych produktów NetCDF `m1m` dla pola magnetycznego i `f1m` dla plazmy, w czasie pomiaru przy satelicie. Prędkość wyrażamy jako moduł wektora prędkości protonów, gdy plik podaje składowe. Zachowujemy wersję produktu i rozpoznajemy jego znaczniki braków oraz jakości. [Magnetometr m1m](https://www.ncei.noaa.gov/access/metadata/landing-page/bin/iso?id=gov.noaa.ncei.swx%3Adscovr_m1m) · [Faraday Cup f1m](https://www.ncei.noaa.gov/access/metadata/landing-page/bin/iso?id=gov.noaa.ncei.swx%3Adscovr_f1m) |
| NOAA NCEI — SOLAR-1 i własne archiwum SWPC | Opublikowane produkty operacyjne MAG i SWiPS oraz zapis oryginalnego strumienia SWPC. Służą do oceny modelu na aktualnym źródle. Własne archiwum pozwala sprawdzić, które rekordy były faktycznie odebrane przed prognozą. [Archiwum SOLAR-1](https://www.ncei.noaa.gov/products/space-weather/swfo) |
| GFZ Potsdam | Źródło etykiet. Pobieramy trzygodzinny Kp z `index=Kp&status=def` lub z archiwum WDC. Znacznik czasu wskazuje początek bloku. Kp zapisujemy jako całkowitą liczbę trzecich jednostki, żeby dokładnie obsłużyć granicę `5−`. Brak ostatecznego Kp daje pustą etykietę. Dane mają licencję CC BY 4.0. [Archiwum i API](https://kp.gfz.de/en/data) · [Zbiór i warunki użycia](https://dataservices.gfz.de/10.5880/kp.0001/geomagnetic-kp-index) |
| Symulator projektu | Syntetyczne pomiary do testów przepływu, w tym luk, opóźnień i zmiany źródła. Znacznik `is_simulated=true` przechodzi przez cały pipeline. Tabela treningowa Kp korzysta z obserwacji historycznych i ma `is_simulated=false`. |
| NASA OMNI 2 i Dst z WDC Kyoto | Źródło wcześniejszego eksperymentu godzinowego z `Dst ≤ −50 nT`. Dane OMNI 2 przesuwają część pomiarów wiatru do przewidywanej chwili dotarcia w pobliże Ziemi. Eksperyment Dst ma własną etykietę i własną ocenę. [NASA OMNI 2](https://omniweb.gsfc.nasa.gov/html/ow_data.html) · [WDC Kyoto](https://wdc.kugi.kyoto-u.ac.jp/dstdir/) |

Dla pobranych danych zapiszemy identyfikator i wersję produktu, datę pobrania, zakres UTC, warunki użycia wskazane w katalogu i sumę SHA-256 plików. Pełne dane wejściowe i wygenerowane tabele trzymamy w ignorowanych katalogach `data/raw/` i `data/processed/`.

## Pierwsza tabela treningowa

Budujemy po jednym wierszu na każdy blok od **9 maja 2024, 00:00 UTC** do **13 maja 2024, 00:00 UTC** (koniec wyłączny). Daje to 32 oczekiwane wiersze. Pobieranie pomiarów zaczynamy **8 maja o 21:00 UTC**, żeby uwzględnić trzy godziny wejścia dla pierwszego wiersza.

Dla granicy bloku `t` cechy obejmują poprzednie trzy godziny `[t − 3 h, t)`, a etykieta pochodzi z GFZ dla `[t, t + 3 h)`. Próbka z czasem pomiaru równym `t` należy już do kolejnego okna wejściowego. Dla strumienia na żywo do prognozy wliczamy próbki odebrane do `t` włącznie. W archiwum zapisujemy czas odbioru jako brak, jeżeli źródło go nie udostępnia. Taki wiersz dokumentuje wyrównanie według czasu pomiaru.

| Kolumna | Znaczenie |
|---|---|
| `forecast_time_utc` | Początek bloku Kp i nominalna chwila prognozy. |
| `input_start_utc`, `target_end_utc` | Odpowiednio początek okna wejścia i wyłączny koniec bloku Kp. Okno wejścia kończy się w `forecast_time_utc`. |
| `bz_gsm_mean_nt`, `speed_mean_km_s`, `density_mean_cm3` | Średnie z ważnych pomiarów minutowych każdego pola w oknie wejściowym. Puste pole pozostaje puste, gdy w oknie brakuje wszystkich jego pomiarów. |
| `bz_minutes`, `speed_minutes`, `density_minutes` | Liczba unikalnych minut z ważnym pomiarem dla każdego pola (0–180). Luki pozostają widoczne w licznikach. |
| `kp_thirds`, `label_g1_plus` | Ostateczny Kp w trzecich jednostki oraz etykieta `1` dla `kp_thirds >= 14`, w przeciwnym razie `0`. Przy braku Kp oba pola są puste. |
| `wind_source`, `kp_source`, `availability_basis`, `is_simulated` | Pochodzenie, podstawa wyrównania czasu i informacja o symulacji. Pierwsza tabela używa produktu DSCOVR, ostatecznego Kp GFZ i czasu pomiaru. |

Przykładowe wiersze z ostatecznymi etykietami GFZ. Cechy minutowe i pokrycie wyliczymy z plików DSCOVR. [Wartości Kp za 2024 r.](https://datapub.gfz.de/download/10.5880.Kp.0001/Kp_definitive/Kp_def2024.wdc) · [Format WDC](https://datapub.gfz.de/download/10.5880.Kp.0001/kp_index_data_description_20210311.pdf)

| Chwila prognozy UTC | Okno wejścia UTC | Blok etykiety UTC | Kp | Etykieta |
|---|---|---|---|---|
| 9 maja, 00:00 | 8 maja, 21:00 – 9 maja, 00:00 | 9 maja, 00:00–03:00 | 0,667 | 0 |
| 11 maja, 00:00 | 10 maja, 21:00 – 11 maja, 00:00 | 11 maja, 00:00–03:00 | 9,000 | 1 |

Przy pierwszym uruchomieniu sprawdzimy oba przykłady, przypadek z brakującym pomiarem oraz granicę okna. Porównamy liczby ważnych minut z rekordami źródłowymi i sprawdzimy, że brak etykiety pozostaje widoczny. Ten wycinek służy do sprawdzenia tabeli. Do treningu i oceny użyjemy dłuższej historii z chronologicznym podziałem. Próg pokrycia wejść i próg prawdopodobieństwa dla powiadomień ustalimy na danych walidacyjnych.
