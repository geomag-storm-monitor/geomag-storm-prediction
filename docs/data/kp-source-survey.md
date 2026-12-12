# Przegląd źródeł i pula cech modelu Kp

Dokument zbiera wynik przeglądu źródeł z [#42](https://github.com/geomag-storm-monitor/geomag-storm-prediction/issues/42). Opisuje, które dane są dostępne na żywo, skąd można wziąć ich historię, jak zgadzają się różne instrumenty i które cechy trafiają do puli kandydatów. Wybór końcowego zestawu cech, nowa wersja cech i trening należą do [#41](https://github.com/geomag-storm-monitor/geomag-storm-prediction/issues/41). Cel prognozy się nie zmienia: G1+ (ostateczny Kp GFZ ≥ 14 trzecich) w następnym trzygodzinnym bloku UTC. Nie utożsamiamy go z Dst ≤ −50 nT. Dostępność źródeł sprawdzono 12 grudnia 2026 r.

## Reguła dla wejść modelu

Wejściem modelu może być tylko pole dostępne w chwili prognozy ze źródła na żywo albo takie, które kolektor może pobierać z tą samą definicją. Pola dostępne tylko historycznie lub z opóźnieniem służą do analizy, etykiet i walidacji. Ostateczny Kp z GFZ jest etykietą i nie może być cechą.

## Źródła na żywo

| Źródło | Zawartość | Rola |
|---|---|---|
| NOAA SWPC RTSW: [pole magnetyczne](https://services.swpc.noaa.gov/json/rtsw/rtsw_mag_1m.json), [plazma](https://services.swpc.noaa.gov/json/rtsw/rtsw_wind_1m.json) | rekordy minutowe z SOLAR1 (aktywny), ACE i IMAP z ostatnich 7 dni; Bt, Bx/By/Bz i kąty w GSE i GSM; prędkość, gęstość i temperatura protonów; flagi jakości | główne wejście |
| [Efemerydy RTSW](https://services.swpc.noaa.gov/json/rtsw/rtsw_ephemerides_1h.json) | pozycja satelitów co godzinę; GSE u wszystkich, GSM bez ACE, GCI bez IMAP | cechy pochodne z pozycji |
| [Wiatr przesunięty do Ziemi](https://services.swpc.noaa.gov/products/geospace/propagated-solar-wind-1-hour.json) | pomiary z przewidywaną chwilą dotarcia (`propagated_time_tag`) | pomoc przy porównaniu z OMNI; algorytm i satelita nieopisane |
| Szacowany Kp NOAA: [3 h](https://services.swpc.noaa.gov/products/noaa-planetary-k-index.json), [1 min](https://services.swpc.noaa.gov/json/planetary_k_index_1m.json) | estymata z 8 stacji | cecha poprzedniego bloku |
| [Dst z Kioto przez SWPC](https://services.swpc.noaa.gov/products/kyoto-dst.json) | wartości godzinowe, wersja quicklook | kandydat |
| [F10.7](https://services.swpc.noaa.gov/json/f107_cm_flux.json) | strumień radiowy 10,7 cm z Penticton, 3 razy dziennie, wartość obserwowana | kandydat o niskim priorytecie |
| [Kp i Hp30 nowcast GFZ](https://kp.gfz.de/en/data) | wartości wstępne, CC BY 4.0 | alternatywa dla estymaty NOAA |
| [Model Geospace](https://services.swpc.noaa.gov/json/geospace/), [prognoza Kp NOAA](https://services.swpc.noaa.gov/products/noaa-planetary-k-index-forecast.json) | prognozy innych modeli | tylko benchmark |

W próbce RTSW z 11–12 grudnia 2026 r. składowe prędkości miał tylko SOLAR1. ACE i IMAP podawały w tych polach `null`. Pola cząstek alfa były puste u wszystkich satelitów.

## Źródła historyczne

| Źródło | Zakres | Uwagi |
|---|---|---|
| DSCOVR `m1m` i `f1m` z NOAA NCEI | 2018–2025, lokalnie w `data/raw/kp-history` | te same nazwy i jednostki pól co RTSW; brak pozycji satelity; plazma od 2022 r. niewiarygodna (niżej) |
| [NASA OMNI HRO 1 i 5 min](https://omniweb.gsfc.nasa.gov/html/omni_min_data.html) | 1995 – 28.10.2026 (wersja ostateczna) | Wind i ACE przesunięte do nosa fali uderzeniowej; znacznik czasu to chwila dotarcia, przesunięcie podane w każdym rekordzie; jedno źródło na odcinek 3 h; gęstość i temperatura ACE przeliczane do skali Wind; zawiera pozycję satelity oraz AE, SYM/H, ASY i PCN |
| [Archiwum NOAA real-time ACE](https://sohoftp.nascom.nasa.gov/sdb/goes/ace/daily/) | sprawdzone dla 2022–2024 | pliki dzienne SWEPAM 1 min; ten sam typ danych co ACE w RTSW; kontrola krzyżowa |
| [Dzienne indeksy SWPC w NCEI](https://www.ngdc.noaa.gov/stp/space-weather/swpc-products/daily_reports/space_weather_indices/) | od 05.2011 | szacowany Kp planetarny dla bloków 3 h, F10.7 |
| [Kp GFZ](https://kp.gfz.de/en/data) | 1932 – 31.10.2026 | etykieta |
| Dst Kioto: [ostateczny](https://wdc.kugi.kyoto-u.ac.jp/dst_final/index.html), [wstępny](https://wdc.kugi.kyoto-u.ac.jp/dst_provisional/index.html) | 1957–2020 i 2021–2026 | archiwum wersji quicklook nie zostało sprawdzone |
| [F10.7 Penticton](https://www.spaceweather.gc.ca/solar_flux_data/daily_flux_values/fluxtable.txt), [OMNI2 godzinowe](https://spdf.gsfc.nasa.gov/pub/data/omni/low_res_omni/) | od 2004 i od 1963 | Penticton podaje wartość obserwowaną i przeliczoną na 1 j.a. |
| [SOLAR-1 w NCEI](https://www.ncei.noaa.gov/products/space-weather/swfo) | od 2025–2026 | zawartość nieprzejrzana; do testu na docelowym instrumencie |

W OMNI w latach 2018–2021 dominuje Wind, a ACE dostarcza 17–32% godzin. Od 2022 r. OMNI zawiera tylko dane Wind.

## Porównanie źródeł

### Metoda

Skrypt [`compare_wind_sources.py`](../../ml/evaluation/compare_wind_sources.py) porównuje średnie godzinowe w czasie pomiaru w pobliżu L1. DSCOVR czytamy z regułami jakości tabeli treningowej. Są to `overall_quality`, `fill_flag`, `backfill_flag` oraz flagi zbyt starego pakietu i pakietu z przyszłości. Z OMNI 5 min odejmujemy przesunięcie podane w rekordzie, licząc od środka pięciominutowej średniej. Godzina jest ważna, gdy ma co najmniej 30 minut DSCOVR, 6 rekordów OMNI albo 30 minut ACE. Po odjęciu przesunięcia korelacja godzinowa Bz z DSCOVR w maju 2024 r. wzrosła z 0,84 do 0,96.

### Pokrycie DSCOVR

Procent minut z wartością przyjętą według tych reguł.

| Rok | Bt | Prędkość | Gęstość |
|---|---:|---:|---:|
| 2018 | 85,6 | 87,3 | 87,2 |
| 2019 | 46,9 | 46,8 | 46,3 |
| 2020 | 81,7 | 80,3 | 79,9 |
| 2021 | 97,1 | 96,3 | 96,3 |
| 2022 | 94,6 | 93,7 | 93,7 |
| 2023 | 97,6 | 91,9 | 91,9 |
| 2024 | 93,2 | 90,7 | 90,7 |
| 2025 | 67,5 | 59,4 | 59,4 |

Lata 2019–2020 mają długą przerwę w danych. Za 2025 r. brakuje 46 dni plików. Udział minut plazmy z `overall_quality` równym 1 lub 2 rośnie od 0% w 2018 r. do 6,5% w 2025 r.

### Zgodność DSCOVR z OMNI

Korelacja średnich godzinowych i mediana ilorazu OMNI/DSCOVR, łącznie ok. 55–57 tys. par godzin.

| Pole | 2018–2021 | 2022 | 2023 | 2024 | 2025 | Iloraz |
|---|---|---:|---:|---:|---:|---|
| Bt | 0,97–0,99 | 0,99 | 0,99 | 0,99 | 0,99 | 0,99–1,00 |
| By GSM | 0,92–0,96 | 0,96 | 0,96 | 0,96 | 0,95 | — |
| Bz GSM | 0,83–0,93 | 0,91 | 0,92 | 0,92 | 0,89 | — |
| Prędkość | 0,95–0,99 | 0,91 | 0,79 | 0,73 | 0,62 | 0,96–1,00 |
| Gęstość | 0,76–0,88 | 0,70 | 0,68 | 0,72 | 0,69 | 0,63–1,05, zmienny w latach |
| Temperatura | 0,68–0,76 | 0,58 | 0,38 | 0,29 | 0,33 | 0,59–1,10 |

### Okresy niezgodności

Godzinę prędkości uznajemy za niezgodną, gdy różnica przekracza 100 km/s i 15% większej wartości. Godzina gęstości jest niezgodna, gdy iloraz wychodzi poza zakres 0,5–2. Epizod obejmuje co najmniej 3 niezgodne godziny. Przerwy do 2 h łączymy w jeden epizod. Epizody burzowe mają minimum SYM/H z OMNI ≤ −50 nT. To wskaźnik pomocniczy, nie etykieta.

| Rok | Niezgodne godziny prędkości | Epizody prędkości (burzowe) | Niezgodne godziny gęstości |
|---|---:|---:|---:|
| 2018 | 1,2% | 11 (0) | 11,3% |
| 2019 | 0,0% | 0 (0) | 8,9% |
| 2020 | 2,0% | 10 (0) | 16,9% |
| 2021 | 0,2% | 2 (1) | 15,0% |
| 2022 | 3,5% | 28 (1) | 39,1% |
| 2023 | 8,7% | 56 (8) | 34,6% |
| 2024 | 9,0% | 58 (5) | 28,5% |
| 2025 | 9,8% | 33 (12) | 40,5% |

W największych epizodach prędkości DSCOVR podaje ok. 450–540 km/s niezależnie od rzeczywistej prędkości. Przykłady to 29–31.05.2025 (475 km/s wobec 723 w OMNI), 27–29.03.2023 (540 wobec 382) i 11–13.05.2024 (484 wobec 863, SYM/H do −314 nT). Wartości DSCOVR nadal zmieniają się z minuty na minutę. W epizodach gęstości DSCOVR przez kilka dni podaje 7–15 cm⁻³, a OMNI 2–4 cm⁻³, np. 4–9.09.2022 i 31.03–5.04.2023. Pełna lista znajduje się w raporcie skryptu.

### Kontrola z ACE

| Okres | Pole | DSCOVR wobec ACE | OMNI (Wind) wobec ACE |
|---|---|---|---|
| 10–13.05.2024 (burza) | prędkość | korelacja 0,18 | korelacja 1,00, iloraz 1,01 |
| 27–29.03.2023 (spokój) | prędkość | korelacja 0,14, iloraz 1,41 | korelacja 0,98, iloraz 1,01 |
| 27–29.03.2023 | gęstość | korelacja −0,67, iloraz 18,2 | korelacja 0,88, iloraz 1,41 |
| 4–9.09.2022 | gęstość | korelacja 0,09, iloraz 5,9 | korelacja 0,86, iloraz 1,62 |

We wszystkich sprawdzonych epizodach błędne wartości podaje DSCOVR, a jego flagi jakości wskazują normalne dane. Pozostałych epizodów nie sprawdzano osobno z ACE.

## Wnioski

- Pole magnetyczne (Bt, By, Bz) zgadza się między DSCOVR a OMNI w całym okresie. Historię pola można brać z obu źródeł.
- Plazma DSCOVR od 2022 r. jest niewiarygodna, a flagi jakości tego nie wykrywają. Proponowane główne źródło historii plazmy to OMNI (Wind). Plazmy DSCOVR używamy tylko tam, gdzie zgadza się z drugim satelitą.
- Gęstość różni się także między sprawnymi instrumentami. Wind podaje ok. 1,4–1,6 razy więcej niż ACE real-time. ACE jest zapasowym źródłem RTSW, więc gęstość i ciśnienie dynamiczne wymagają kalibracji między źródłami. Temperatura ma ten sam problem w większej skali.
- Walidacja (2023–2024) i test (2025) modelu `kp-g1-v1` korzystają z plazmy DSCOVR z najbardziej dotkniętych lat. Wpływ na wyniki modelu ocenimy w #41.

## Pula cech kandydatów

Okno wejścia `[t − 3 h, t)` w czasie pomiaru przy L1 pozostaje bez zmian.

| Grupa | Cechy |
|---|---|
| Pole magnetyczne | Bz GSM: średnia, minimum, odchylenie standardowe, średnia z ostatniej godziny, minuty z Bz < 0, najdłuższy ciąg Bz < 0; By GSM: średnia; Bt: średnia i maksimum; kąt zegarowy atan2(By, Bz) |
| Plazma | prędkość: średnia i maksimum; gęstość: średnia (wymaga kalibracji) |
| Sprzężenie | ciśnienie dynamiczne n·v² (wymaga kalibracji gęstości); v·Bs; sprzężenie Newella v^(4/3)·Bt^(2/3)·sin^(8/3)(θ/2) |
| Okna | wybrane cechy dla 15, 30 i 60 min oraz dla poprzedniego bloku `[t − 6 h, t − 3 h)` |
| Propagacja | opóźnienie ≈ X / prędkość; odległość poprzeczna √(y² + z²) |
| Stan magnetosfery | szacowany Kp NOAA z poprzedniego bloku; Dst: ostatnia wartość i minimum z 3 h |
| Tło | F10.7 (obserwowany); dzień roku jako sin i cos |

| Odrzucone | Powód |
|---|---|
| cząstki alfa | brak w każdym źródle |
| składowe prędkości | na żywo tylko SOLAR1; w DSCOVR dopiero od końca 2019 r. |
| temperatura | relacja między instrumentami niestała; wróci do puli tylko po kalibracji |
| surowe współrzędne satelity | wskazują rok i instrument |
| liczniki ważnych minut jako cechy | odzwierciedlają stan instrumentu; zostają jako reguła pokrycia |
| gotowe pochodne z OMNI | liczymy je sami, z tą samą definicją w trybie wsadowym i w streamingu |
| AE, SYM/H, ASY, PCN | brak pewnej wersji na żywo; tylko analiza |
| prognozy Geospace i NOAA | prognozy innych modeli; tylko benchmark |
| ostateczny Kp GFZ | etykieta; jako cecha dawałby przeciek przyszłości |

## Sprawy otwarte

- Szacowany Kp NOAA przed 2011 r.: ograniczyć cechę do lat od 2011 albo użyć ostatecznego Kp GFZ jako przybliżenia i zaakceptować różnicę wersji.
- Pozycja DSCOVR: znaleźć produkt orbity albo liczyć cechy propagacji tylko w wariancie z OMNI.
- Kalibracja gęstości między Wind, ACE i SOLAR1. Porównanie SOLAR1 i IMAP z OMNI w 2025–2026 r.
- Reguła maskowania plazmy DSCOVR na podstawie zgodności z drugim satelitą.
- Wartości na żywo (szacowany Kp, Dst quicklook, Hp30) różnią się od ostatecznych. Archiwizacja wartości na żywo pozwoli porównać je później z wersjami ostatecznymi.

## Odtworzenie porównania

Pliki OMNI 5 min za lata 2018–2025 pobieramy do ignorowanego katalogu `data/raw/omni/` z `https://spdf.gsfc.nasa.gov/pub/data/omni/high_res_omni/omni_5min{rok}.asc` (8 plików, ok. 33 MB każdy). Opcjonalne pliki ACE pochodzą z `https://sohoftp.nascom.nasa.gov/sdb/goes/ace/daily/{RRRRMMDD}_ace_swepam_1m.txt`. W porównaniu użyto plików dla 10–13.05.2024, 27–29.03.2023 i 4–9.09.2022. Z katalogu głównego repozytorium, w środowisku z `ml/training/requirements-kp.txt`:

```sh
python -m ml.evaluation.compare_wind_sources --ace-dir data/raw/ace-rtsw
python -m unittest ml.tests.test_compare_wind_sources
```

Raport JSON trafia do `data/processed/source-comparison/report.json`. Zawiera sumy SHA-256 plików OMNI, reguły jakości, pokrycie, statystyki dla każdego roku, epizody niezgodności i kontrole z ACE. Wyniki w tym dokumencie pochodzą z uruchomienia 12 grudnia 2026 r. na plikach OMNI pobranych tego dnia. NASA zastrzega, że źródła w OMNI mogą się zmieniać przy ponownym przetwarzaniu.
