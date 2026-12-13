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
| [SOLAR-1 w NOAA NCEI](https://www.ncei.noaa.gov/products/space-weather/swfo): MAG `mag-l3_science`, SWiPS `swips-l3` i `swips-l2` | MAG od 16.01.2026, plazma od 09.06.2026 (sprawdzono do 12.2026) | pliki dzienne NetCDF; plazma ma status „provisional”; SWiPS L3 bez jednostek i flag jakości, braki zapisane jako 0; L3 pusty od 19.07 do 06.11.2026, a L2 ma wtedy tylko wartości bez korekty; licencja w plikach: „may be redistributed and used without restriction” |
| [IMAP w NASA SPDF](https://spdf.gsfc.nasa.gov/pub/data/imap/): MAG `l2/norm-gsm`, SWAPI `l3a/proton-sw` | MAG od 01.11.2025, SWAPI od 08.11.2025, oba do 31.07.2026 (sprawdzono 13.12.2026) | pliki dzienne CDF z jednostkami i flagami jakości (`quality_flags`, `swp_flags`); licencja nieopisana na sprawdzonych stronach |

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

### Zgodność SOLAR1 i IMAP z OMNI

Nowy model uczy się na OMNI (od 2022 r. tylko Wind), a aplikacja czyta na żywo SOLAR1, z ACE i IMAP jako zapasowymi źródłami. Skrypt [`compare_l1_sources.py`](../../ml/evaluation/compare_l1_sources.py) porównuje średnie godzinowe w czasie pomiaru przy L1 dla okresu 01.11.2025–28.10.2026. OMNI czytamy z plików 1-min, odejmując przesunięcie podane w rekordzie. Godzina jest ważna przy co najmniej 30 minutach z danymi w każdym źródle. Reguły jakości:

- **SOLAR1 MAG:** średnie minutowe `b_gsm_min`. Odrzucamy minutę, w której choć jedna sekunda ma `data_quality_summary` = 2 (zła).
- **SOLAR1 SWiPS L3:** `speed_proton`, `n_proton`, `T_proton`. Plik nie ma flag jakości, więc odrzucamy tylko wartości ≤ 0, którymi zapisane są braki.
- **SOLAR1 SWiPS L2 bez korekty:** pola `proton_*_uncorr`, użyte tam, gdzie L3 jest pusty. Pola skorygowane są w tych plikach puste. Flagi L2 nie mają opisanego znaczenia, więc ich nie stosujemy.
- **IMAP:** MAG `b_gsm` z `quality_flags` = 0, SWAPI z `swp_flags` = 0.
- **Ciśnienie dynamiczne** liczymy z gęstości i prędkości każdego źródła: 1,6726·10⁻⁶·n·v² nPa.

**Okres testowy 2026:** dane SOLAR1 istnieją dopiero od 2026 r., czyli w okresie testowym nowego modelu (#44). Zasadę ustalono przed obejrzeniem wyników:
- porównujemy tylko pomiary wiatru i nie czytamy żadnej etykiety Kp,
- na podstawie tych wyników nie zmieniamy modelu; ewentualny przelicznik między instrumentami byłby osobną, opisaną decyzją, a test 2026 dostałby wtedy adnotację,
- wyniki IMAP sprzed 2026 r. podajemy osobno jako niezależne od okresu testowego.

| Para (godziny) | Bz GSM: r; różnica p5…p95 | By GSM r | Bt iloraz | Prędkość: mediana różnicy; p5…p95 | Gęstość: iloraz; p5…p95; r | Ciśnienie: iloraz; p5…p95 |
|---|---|---:|---:|---|---|---|
| SOLAR1 L3 wobec OMNI, 09.06–18.07.2026 (pole 2527, plazma 752) | 0,93; −2,2…1,7 nT | 0,96 | 1,01 | −12 km/s; −24…3 | 1,08; 0,51…2,09; 0,68 | 1,02; 0,48…2,00 |
| SOLAR1 L2 bez korekty wobec OMNI, 19.07–28.10.2026 (1359) | — | — | — | −10 km/s; −23…6 | 0,78; 0,33…1,75; 0,60 | 0,75; 0,31…1,71 |
| IMAP wobec OMNI, 11–12.2025 (pole 984, plazma 812) | 0,87; −3,0…3,0 nT | 0,93 | 1,00 | −15 km/s; −37…0 | 0,86; 0,69…1,23; 0,91 | 0,81; 0,65…1,17 |
| IMAP wobec OMNI, 2026 (pole 572, plazma 3046) | 0,97; −2,2…1,9 nT | 0,99 | 1,00 | −13 km/s; −29…0 | 0,86; 0,72…1,15; 0,95 | 0,81; 0,67…1,09 |

**Co z tego wynika:**
- **Pole magnetyczne** SOLAR1 i IMAP zgadza się z OMNI tak dobrze jak DSCOVR: Bt praktycznie 1:1, By i Bz z korelacją 0,93–0,99. Cechy liczone z pola nie wymagają przeliczania.
- **Prędkość** wszystkich źródeł jest o 10–15 km/s (ok. 3%) niższa niż w Wind. Korelacja SOLAR1 L3 z OMNI wynosi tylko 0,83 przez pojedyncze skoki, np. 1860 km/s przy 391 km/s w OMNI. Dotyczą one 0,4% godzin, których L3 bez flag jakości nie pozwala odfiltrować.
- **Gęstość** to główne ryzyko. SOLAR1 L3 ma medianę ilorazu bliską Wind (1,08), ale bardzo duży rozrzut: 90% godzin mieści się w zakresie 0,51–2,09, a korelacja to 0,68. L2 bez korekty jest średnio o 22% niżej. IMAP jest stabilny, ale systematycznie o ok. 14% niżej niż Wind. Ciśnienie dynamiczne dziedziczy ten rozrzut.
- **Temperatura** SOLAR1 jest ok. 1,6–1,8 razy wyższa niż w Wind i w IMAP, co potwierdza decyzję o odrzuceniu temperatury.
- **Okres jest krótki:** plazmę SOLAR1 porównano w 2111 godzinach (ok. 88 dni), w tym 1359 z wersji L2 bez korekty. SWiPS ma status „provisional”, więc NOAA może jeszcze zmienić kalibrację.

## Wnioski

- Pole magnetyczne (Bt, By, Bz) zgadza się między DSCOVR a OMNI w całym okresie. Historię pola można brać z obu źródeł.
- Plazma DSCOVR od 2022 r. jest niewiarygodna, a flagi jakości tego nie wykrywają. Proponowane główne źródło historii plazmy to OMNI (Wind). Plazmy DSCOVR używamy tylko tam, gdzie zgadza się z drugim satelitą.
- Gęstość różni się także między sprawnymi instrumentami. Wind podaje ok. 1,4–1,6 razy więcej niż ACE real-time. ACE jest zapasowym źródłem RTSW, więc gęstość i ciśnienie dynamiczne wymagają kalibracji między źródłami. Temperatura ma ten sam problem w większej skali.
- SOLAR1 i IMAP mierzą pole magnetyczne i prędkość zgodnie z OMNI. Gęstość SOLAR1 ma w 2026 r. medianę zbliżoną do Wind, ale rozrzut do dwóch razy w obie strony, a IMAP jest o ok. 14% niżej. Model uczony na OMNI dostanie więc na żywo gęstość i ciśnienie z inną dokładnością niż w treningu. Jakość modelu na SOLAR1 trzeba osobno ocenić w #44.
- Walidacja (2023–2024) i test (2025) modelu `kp-g1-v1` korzystają z plazmy DSCOVR z najbardziej dotkniętych lat. Wpływ na wyniki modelu ocenimy w #41.

## Inwentarz pól

Pola potrzebne do puli cech. Kolumny OMNI liczone od 0 dotyczą plików HRO 1 i 5 min; OMNI nie ma flag jakości dla pojedynczych rekordów, tylko wartości wypełnienia i numer satelity. RTSW to pliki minutowe NOAA SWPC, które czyta kolektor. Status: „zbierane” oznacza pole już w kontrakcie `measurement-v1`, „do dodania” pole dostępne na żywo, ale jeszcze nie zbierane, „brak na żywo” pole tylko historyczne.

| Pole | Jednostka | Historia | Na żywo (RTSW) | Archiwum SOLAR1 / IMAP | Jakość | Status |
|---|---|---|---|---|---|---|
| Bz GSM | nT | OMNI kol. 18 (wypełnienie 9999.99) | `bz_gsm` (mag) | `b_gsm_min[:, 2]` / `b_gsm[:, 2]` | RTSW `overall_quality`, SOLAR1 `flags_summary`, IMAP `quality_flags` | zbierane (`bz_gsm_nt`) |
| By GSM | nT | OMNI kol. 17 | `by_gsm` | `b_gsm_min[:, 1]` / `b_gsm[:, 1]` | jak wyżej | do dodania |
| Bt | nT | OMNI kol. 13 | `bt` | moduł `b_gsm_min` / `magnitude` | jak wyżej | do dodania |
| Prędkość protonów | km/s | OMNI kol. 21 (99999.9) | `proton_speed` (plazma) | `speed_proton` / `proton_sw_speed` | RTSW `overall_quality`, IMAP `swp_flags`; SWiPS L3 bez flag | zbierane (`speed_km_s`) |
| Gęstość protonów | cm⁻³ | OMNI kol. 25 (999.99) | `proton_density` | `n_proton` / `proton_sw_density` | jak wyżej; wymaga kalibracji między instrumentami | zbierane (`density_cm3`) |
| Temperatura protonów | K | OMNI kol. 26 (9999999.) | `proton_temperature` | `T_proton` / `proton_sw_temperature` | jak wyżej; relacja między instrumentami niestała | do dodania, odrzucona z puli |
| Składowe prędkości | km/s | OMNI kol. 22–24 (GSE) | `proton_vx_gsm` … (tylko SOLAR1) | `v_proton_gsm` / `proton_sw_velocity_rtn` | — | odrzucone |
| Pozycja satelity | Rz | OMNI kol. 31–33 (GSE) | efemerydy RTSW, co 1 h | — | — | do dodania |
| Przesunięcie do fali uderzeniowej | s | OMNI kol. 9 (999999) | brak | — | — | brak na żywo; tylko do usunięcia przesunięcia |
| Kp poprzedniego bloku | trzecie | ostateczny Kp GFZ | szacowany Kp NOAA | — | wersja na żywo różni się od ostatecznej | do dodania |
| Dst | nT | OMNI2 godzinowe, kol. 40 (99999) | Dst quicklook przez SWPC | — | wersja na żywo różni się od ostatecznej | do dodania |
| F10.7 | sfu | OMNI2 godzinowe, kol. 50 (999.9) | F10.7 SWPC | — | nie sprawdzono, czy OMNI2 podaje wartość obserwowaną | do dodania |
| Czas prognozy (dzień roku, godzina UT) | — | z czasu bloku | z czasu bloku | — | — | dostępne |

Liczba ważnych minut w oknie jest regułą pokrycia, a nie polem źródła.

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
- Kalibracja gęstości między Wind, ACE i SOLAR1. Porównanie z 2026 r. pokazuje rozrzut gęstości SOLAR1 do dwóch razy; decyzja o przeliczniku należy do #44 i musi uwzględniać, że dane pochodzą z okresu testowego.
- Znaczenie flag SWiPS L2 i brak L3 od 19.07 do 06.11.2026. Warto sprawdzić, czy NOAA uzupełni L3 i czy plazma SOLAR1 w RTSW pochodzi z wersji skorygowanej.
- Reguła maskowania plazmy DSCOVR na podstawie zgodności z drugim satelitą.
- Wartości na żywo (szacowany Kp, Dst quicklook, Hp30) różnią się od ostatecznych. Archiwizacja wartości na żywo pozwoli porównać je później z wersjami ostatecznymi.

## Odtworzenie porównania

Pliki OMNI 5 min za lata 2018–2025 pobieramy do ignorowanego katalogu `data/raw/omni/` z `https://spdf.gsfc.nasa.gov/pub/data/omni/high_res_omni/omni_5min{rok}.asc` (8 plików, ok. 33 MB każdy). Opcjonalne pliki ACE pochodzą z `https://sohoftp.nascom.nasa.gov/sdb/goes/ace/daily/{RRRRMMDD}_ace_swepam_1m.txt`. W porównaniu użyto plików dla 10–13.05.2024, 27–29.03.2023 i 4–9.09.2022. Z katalogu głównego repozytorium, w środowisku z `ml/training/requirements-kp.txt`:

```sh
python -m ml.evaluation.compare_wind_sources --ace-dir data/raw/ace-rtsw
python -m unittest ml.tests.test_compare_wind_sources
```

Porównanie SOLAR1 i IMAP wymaga plików OMNI 1 min `omni_min2025.asc` i `omni_min2026.asc` z `https://spdf.gsfc.nasa.gov/pub/data/omni/high_res_omni/` w `data/raw/omni/` oraz plików dziennych w ignorowanych katalogach:

- `data/raw/solar1/mag-l3_science/` i `data/raw/solar1/swips-l3/` za 09.06–28.10.2026 oraz `data/raw/solar1/swips-l2/` za 19.07–28.10.2026, z `https://archive.data.noaa.gov/satellite-spaceweather/SWFO/SOLAR-1/`. Listę plików zwraca zapytanie S3 `?list-type=2&prefix=SWFO/SOLAR-1/...`. Dla każdego dnia bierzemy plik `_pub` o najpóźniejszym czasie przetworzenia. Razem ok. 600 MB.
- `data/raw/imap/swapi-l3a-proton-sw/` za 08.11.2025–31.07.2026 i `data/raw/imap/mag-l2-norm-gsm/` za 11.2025–01.2026, z `https://spdf.gsfc.nasa.gov/pub/data/imap/`, w najwyższej wersji dla każdego dnia. Razem ok. 400 MB.

Katalogi mają pliki `SHA256SUMS` i `downloaded_utc.txt`. Pliki CDF czyta pakiet `cdflib` z `ml/notebooks/requirements-kp-eda.txt`:

```sh
python -m ml.evaluation.compare_l1_sources
python -m unittest ml.tests.test_compare_l1_sources
```

Raport JSON trafia do `data/processed/source-comparison/report.json`. Zawiera sumy SHA-256 plików OMNI, reguły jakości, pokrycie, statystyki dla każdego roku, epizody niezgodności i kontrole z ACE. Wyniki porównania DSCOVR pochodzą z uruchomienia 12 grudnia 2026 r. na plikach OMNI pobranych tego dnia, a porównania SOLAR1 i IMAP (`l1_sources.json`) z 13 grudnia 2026 r. NASA zastrzega, że źródła w OMNI mogą się zmieniać przy ponownym przetwarzaniu.
