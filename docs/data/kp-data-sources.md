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

W wycinku z maja 2024 korzystamy z `bz_gsm` z produktu `m1m` oraz `proton_speed` i `proton_density` z `f1m`. Uwzględniamy maski i zakresy ważności NetCDF. Wymagamy normalnej jakości oraz wykluczamy wypełnienia, dane uzupełnione po czasie oraz pakiety oznaczone jako zbyt stare lub z czasem w przyszłości. Identyczny pomiar danej cechy w tej samej minucie liczymy raz. Jeśli poprawne wartości się różnią, pomijamy tę minutę dla danej cechy i raportujemy konflikt. Te reguły ograniczają wykorzystanie problematycznych próbek. Rzeczywisty czas pierwszego odbioru pozostaje nieznany.

| Kolumna | Znaczenie |
|---|---|
| `forecast_time_utc` | Początek bloku Kp i nominalna chwila prognozy. |
| `input_start_utc`, `target_end_utc` | Odpowiednio początek okna wejścia i wyłączny koniec bloku Kp. Okno wejścia kończy się w `forecast_time_utc`. |
| `bz_gsm_mean_nt`, `speed_mean_km_s`, `density_mean_cm3` | Średnie z ważnych pomiarów minutowych każdego pola w oknie wejściowym. Puste pole pozostaje puste, gdy w oknie brakuje wszystkich jego pomiarów. |
| `bz_minutes`, `speed_minutes`, `density_minutes` | Liczba unikalnych minut z ważnym pomiarem dla każdego pola (0–180). Luki pozostają widoczne w licznikach. |
| `kp_thirds`, `label_g1_plus` | Ostateczny Kp w trzecich jednostki oraz etykieta `1` dla `kp_thirds >= 14`, w przeciwnym razie `0`. Przy braku Kp oba pola są puste. |
| `wind_source`, `kp_source`, `availability_basis`, `is_simulated` | Pochodzenie, podstawa wyrównania czasu i informacja o symulacji. Pierwsza tabela używa produktu DSCOVR, ostatecznego Kp GFZ i czasu pomiaru. |

Wiersze kontrolne z ostatecznymi etykietami GFZ. Cechy i liczniki przeliczono niezależnie z plików DSCOVR. [Wartości Kp za 2024 r.](https://datapub.gfz.de/download/10.5880.Kp.0001/Kp_definitive/Kp_def2024.wdc) · [Format WDC](https://datapub.gfz.de/download/10.5880.Kp.0001/kp_index_data_description_20210311.pdf)

| Początek bloku UTC | Kp | Etykieta | Średnie Bz [nT] | Średnia prędkość [km/s] | Średnia gęstość [cm⁻³] | Ważne minuty Bz / prędkości / gęstości |
|---|---:|---:|---:|---:|---:|---:|
| 9 maja, 00:00 | 0,667 | 0 | 1,017 | 468,342 | 6,0255 | 180 / 180 / 180 |
| 11 maja, 00:00 | 9,000 | 1 | −15,449 | 726,483 | 27,7287 | 176 / 176 / 176 |

W tabeli mamy 32 bloki, w tym 18 bloków klasy 0 i 14 bloków G1+. Każdy blok ma etykietę. W najsłabiej pokrytych blokach było 137 ważnych minut Bz i 112 ważnych minut plazmy z 180 możliwych. Po odczycie Parquet porównano cechy, liczniki i etykiety wszystkich 32 wierszy z plikami źródłowymi. Testy obejmują granice okien, duplikaty, braki i wartości na granicy progu G1+. Ten wycinek służy do sprawdzenia tabeli. Do treningu i oceny użyjemy dłuższej historii z chronologicznym podziałem. Próg pokrycia wejść i próg prawdopodobieństwa dla powiadomień ustalimy na danych walidacyjnych.

Źródło Kp to zbiór Matzki i współautorów z 2021 r. oraz towarzysząca publikacja opisująca wyznaczanie indeksu. [Zbiór GFZ](https://doi.org/10.5880/Kp.0001) · [Publikacja](https://doi.org/10.1029/2020SW002641)

## Uruchomienie lokalne

> **Historia.** Tabelę kontrolną z maja 2024 i tabelę `kp-training-v1` budował kod usunięty w #50 (commit `9767d3e`); polecenia poniżej działają tylko w tej wersji. Definicja celu i etykiety powyżej obowiązuje nadal. Aktualny przepływ: [infrastructure/docker/README.md](../../infrastructure/docker/README.md).

Z katalogu głównego repozytorium, w środowisku z Pythonem 3.12 i Javą 17, uruchom poniższe polecenia. Na Windowsie można użyć WSL lub lokalnego kontenera Linux. Zapis Parquet zweryfikowano w kontenerze, ponieważ Hadoop uruchomiony bezpośrednio w Windows wymaga dodatkowych bibliotek.

```sh
python -m pip install -r ml/training/requirements-kp.txt
python -m ml.training.build_kp_table
python -m unittest ml.tests.test_kp_table
```

Polecenie weryfikuje sumy SHA-256 z [manifestu źródeł](https://github.com/geomag-storm-monitor/geomag-storm-prediction/blob/9767d3ed02824da405779794c0ca9d653e24a48b/ml/training/kp_may_2024.json), pobiera brakujące pliki do `data/raw/kp-may-2024/` i zapisuje wynik w `data/processed/kp-may-2024/`. Dane są ignorowane przez Git. Jeśli katalog wynikowy już istnieje, podaj nową ścieżkę przez `--output`.

- `training.parquet/` zawiera tabelę, którą można odczytać w PySpark przez `spark.read.parquet(...)`.
- `provenance.json` zawiera wersję schematu i Spark, zakres UTC, wersje źródeł, sumy SHA-256, warunki użycia, czas zapisu w lokalnej pamięci podręcznej oraz statystyki braków i duplikatów. Zakres wejściowy kończy się 12 maja o 21:00 UTC, kiedy zaczyna się ostatni prognozowany blok.

Podział wieloletniej historii i analiza części treningowej są opisane w [dokumentacji danych do oceny](kp-evaluation-data.md).

Porównanie z NASA OMNI i ACE pokazało, że plazma DSCOVR od 2022 r. bywa błędna przy normalnych flagach jakości. Dotyczy to także wycinka z maja 2024: od 11 maja ok. 14:00 UTC prędkość DSCOVR jest zaniżona. Przegląd źródeł i proponowana pula cech są opisane w [przeglądzie źródeł](kp-source-survey.md).
