# Klasyfikator G1+ `kp-g1-v3`

Model zwraca prawdopodobieństwo, że ostateczny Kp GFZ osiągnie co najmniej 14 trzecich (5−) w bloku `[t, t + 3 h)`. Cechy liczy z pomiarów wiatru słonecznego przy L1 z okna `[t − 3 h, t)`. Model uczy się na NASA OMNI 1-min z lat 1998–2025, a aplikacja ma go zasilać danymi SOLAR1 z NOAA. To prognoza modelu, a nie obserwacja ani alert NOAA. Poprzednią wersję opisuje [kp-classifier.md](kp-classifier.md), wybór cech [kp-feature-importance.md](kp-feature-importance.md) (#45).

## Cechy i reguła pokrycia

Zestaw `kp-features-v3` to 8 cech wybranych w #45 i dwa liczniki minut. Kod cech jest wspólny dla treningu i prognozy na żywo ([packages/features/src/kp.py](../../packages/features/src/kp.py)), a kolejność kolumn zapisuje kontrakt [packages/contracts/src/kp.py](../../packages/contracts/src/kp.py).

| Cecha | Opis | Jednostka |
|---|---|---|
| `newell_mean`, `newell_last60_mean` | średnia sprzężenia Newella z okna i z jego ostatnich 60 minut | — |
| `ey_mean_mv_m`, `ey_max_mv_m` | średnie i największe pole elektryczne v·max(0, −Bz) | mV/m |
| `pressure_max_npa` | największe ciśnienie dynamiczne | nPa |
| `speed_max_km_s` | największa prędkość protonów | km/s |
| `doy_cos`, `ut_cos` | pora roku i godzina UTC czasu prognozy `t` | — |
| `bz_minutes`, `plasma_minutes` | minuty z poprawnym Bz i z poprawną prędkością | min |

Prognoza powstaje tylko dla bloku, w którym jest co najmniej 60 minut z Bz, By i prędkością razem (`newell_minutes`) oraz 60 minut z gęstością i prędkością razem (`pressure_minutes`). Pozostałe bloki dostają status `insufficient_data`. Regułę wspólnych minut przyjęto 2026-12-14 po review #45.

## Wybór modelu

Plan [kp_model_plan_v3.json](../../ml/training/kp_model_plan_v3.json) ustalono przed treningiem. Poprawka z 2026-12-14 zmieniła tylko metodę przesunięcia czasu OMNI (mediana wsteczna) i regułę pokrycia. Foldy rosną do przodu z 24-godzinną przerwą: walidacja A to 12.2008–2013, B 2014–11.2019, C 12.2019–2025. Porównano 7 kandydatów w Spark MLlib 4.0.5 (średnia PR-AUC z foldów):

| Kandydat | A | B | C | Średnia |
|---|---:|---:|---:|---:|
| **regresja logistyczna, regParam 0** | 0,685 | 0,688 | 0,717 | **0,696** |
| regresja logistyczna, regParam 0,01 | 0,685 | 0,684 | 0,713 | 0,694 |
| regresja logistyczna, regParam 0,1 | 0,684 | 0,677 | 0,707 | 0,689 |
| GBT, głębokość 3, 50 drzew | 0,691 | 0,682 | 0,706 | 0,693 |
| GBT, głębokość 3, 100 drzew | 0,695 | 0,686 | 0,708 | 0,697 |
| GBT, głębokość 4, 50 drzew | 0,679 | 0,677 | 0,704 | 0,687 |
| GBT, głębokość 4, 100 drzew | 0,672 | 0,681 | 0,701 | 0,685 |

Reguła planu wybiera najprostszy model w granicy 0,01 od najlepszej średniej i 0,02 w każdym foldzie, więc wygrała regresja logistyczna bez regularyzacji. Próg 0,11 wybrano na połączonych predykcjach walidacyjnych. Ostateczny model nauczono na 78 740 blokach z lat 1998–2025, w tym 3244 G1+.

Współczynniki (skala oryginalnych jednostek): `ey_mean_mv_m` 1,153, `ey_max_mv_m` 0,346, `ut_cos` 0,301, `pressure_max_npa` 0,239, `doy_cos` −0,222, `speed_max_km_s` 0,0058 na km/s, liczniki minut ok. ±0,01, wyraz wolny −9,94. Współczynniki Newella na jednostkę są małe (−0,0001 i 0,0002), ale wartości Newella sięgają tysięcy, więc ich wkładu nie można z tego ocenić.

## Walidacja 1998–2025

| Miara | A | B | C | Razem | Kryterium |
|---|---:|---:|---:|---:|---|
| PR-AUC (bez umiejętności) | 0,685 (0,020) | 0,688 (0,033) | 0,717 (0,036) | 0,695 (0,030) | — |
| Fałszywe bloki na 30 dni | 4,9 | 7,0 | 9,8 | 7,35 | ≤ 8 |
| Czułość epizodów | 0,84 | 0,79 | 0,79 | 0,80 | ≥ 0,4 |
| Czułość początków | 0,69 | 0,66 | 0,69 | 0,68 | ≥ 0,25 |
| Pokrycie prognozą | 0,97 | 0,96 | 0,95 | 0,96 | ≥ 0,6 |
| Precyzja / czułość / F1 | 0,43 / 0,79 / 0,56 | 0,46 / 0,79 / 0,59 | 0,41 / 0,80 / 0,55 | 0,44 / 0,80 / 0,56 | — |

Połączona walidacja spełnia kryteria. Fold C (cykl 25) sam przekracza limit fałszywych alarmów.

## Test styczeń–październik 2026

Test uruchomiono raz, 2026-12-14, według planu [kp_test_plan_v3_2026.json](../../ml/evaluation/kp_test_plan_v3_2026.json). Plan ustalono przed odczytem etykiet Kp z 2026 roku i zapisano w nim sumy kontrolne modelu. Poprawka planu sprzed testu dodała dane SWiPS L2 bez korekty tam, gdzie SWiPS L3 jest pusty (od 19 lipca). Brak L3 wykrył przebieg próbny na losowych etykietach. Wynik testu nie zmienia modelu, progu ani reguły pokrycia.

### OMNI (źródło treningu)

Prognozy na 1.01–28.10.2026: 2408 bloków, 117 G1+ w 55 epizodach, żaden blok bez etykiety.

| Miara | Test 2026 | Walidacja | Kryterium |
|---|---:|---:|---|
| PR-AUC (bez umiejętności 0,051) | **0,709** | 0,695 | — |
| Brier | 0,026 | 0,015 | — |
| Fałszywe bloki na 30 dni | **10,9** | 7,35 | ≤ 8 ✗ |
| Czułość epizodów | 0,80 | 0,80 | ≥ 0,4 ✓ |
| Czułość początków | 0,65 | 0,68 | ≥ 0,25 ✓ |
| Pokrycie prognozą | 0,93 | 0,96 | ≥ 0,6 ✓ |
| Precyzja / czułość / F1 | 0,46 / 0,78 / 0,57 | 0,44 / 0,80 / 0,56 | — |

- Ranking zdarzeń jest tak dobry jak w walidacji. Do prawdopodobieństwa ok. 0,5 prognoza zgadza się z częstością zdarzeń. Powyżej model jest zbyt pewny: w blokach z p ≥ 0,9 G1+ wystąpiło w 85%.
- Model **nie spełnia kryterium fałszywych alarmów**: 10,9 bloku na 30 dni przy limicie 8. Podobnie było w foldzie C (9,8), więc przy aktywnym Słońcu próg 0,11 daje za dużo alarmów.
- 11 z 55 epizodów nie dostało alarmu. Prawie wszystkie to pojedyncze bloki z Kp 5− do 5+. Jeden (18.08, 03:00) nie miał danych.
- Duże burze wykryto, ale zwykle dopiero od drugiego bloku. Pierwszy blok miał niskie prawdopodobieństwo, gdy zaburzenie dotarło do L1 w trakcie bloku:

| Początek epizodu (UTC) | Bloki | Największy Kp | p pierwszego bloku | Największe p |
|---|---:|---|---:|---:|
| 19.01 18:00 | 14 | 9− | 0,06 | 1,00 |
| 13.03 21:00 | 4 | 6o | 0,05 | 0,97 |
| 20.03 18:00 | 5 | 7o | 0,02 | 1,00 |
| 22.03 03:00 | 8 | 7o | 0,108 | 0,99 |
| 2.04 06:00 | 5 | 6o | 0,88 | 0,98 |
| 3.04 15:00 | 3 | 6+ | 0,88 | 1,00 |
| 4.05 18:00 | 1 | 6o | 0,55 | 0,55 |
| 15.05 21:00 | 3 | 6o | 0,99 | 0,99 |
| 5.06 12:00 | 5 | 6o | 0,83 | 0,86 |
| 4.07 00:00 | 7 | 7o | 0,07 | 1,00 |
| 8.08 12:00 | 1 | 6o | 0,80 | 0,80 |
| 10.10 15:00 | 3 | 7+ | 0,95 | 1,00 |

### SOLAR1 (źródło aplikacji)

Prognozy na 9.06–28.10.2026 z plików naukowych MAG L3 i SWiPS L3, a od 19.07 SWiPS L2 bez korekty: 1135 bloków, 30 G1+ w 18 epizodach.

| Miara | Cały okres | L3 (do 18.07) | L2 bez korekty (od 19.07) |
|---|---:|---:|---:|
| PR-AUC | **0,32** | 0,29 | 0,35 |
| Fałszywe bloki na 30 dni | **17,6** | 25,6 | 14,4 |
| Czułość epizodów | 0,94 | 0,75 | 1,00 |
| Czułość początków | 0,89 | 0,50 | 1,00 |
| Pokrycie prognozą | 0,96 | 0,91 | 0,99 |

Na tych samych 962 blokach, w których oba źródła mają prognozę, OMNI ma PR-AUC 0,61 i 8,9 fałszywego bloku na 30 dni, a SOLAR1 0,33 i 15,9. Różnica wynika więc ze źródła, a nie z okresu. W blokach z p ≥ 0,9 G1+ wystąpiło tylko w 36%.

Zgodność cech SOLAR1 z OMNI na tych samych blokach:

| Cecha | Korelacja | Mediana SOLAR1 / OMNI |
|---|---:|---:|
| `newell_mean` | 0,94 | 1,02 |
| `newell_last60_mean` | 0,83 | 1,03 |
| `ey_mean_mv_m` | 0,95 | 1,10 |
| `ey_max_mv_m` | 0,40 | 1,08 |
| `pressure_max_npa` | 0,76 | 0,87 |
| `speed_max_km_s` | **0,10** | 0,98 |

Średnie się zgadzają, a maksima nie. Pojedyncze skoki prędkości SWiPS podnoszą `speed_max_km_s` i `ey_max_mv_m`. Przy współczynniku 0,0058 na km/s skok z 450 do 900 km/s dodaje ok. 2,6 do logitu, czyli zamienia p ≈ 0,02 w p ≈ 0,2, powyżej progu. Nawet skorygowane dane L3 dają wynik gorszy niż OMNI w tym samym okresie, więc nie chodzi tylko o brak korekty w L2.

## Wnioski

- Na danych OMNI `kp-g1-v3` dobrze wykrywa burze, ale przekracza limit fałszywych alarmów. Proponujemy uruchamiać go w trybie cichym, bez powiadomień, jak `kp-g1-v1`.
- Z danymi SOLAR1 model wymaga przed użyciem na żywo usunięcia skoków plazmy albo cech mniej wrażliwych na pojedyncze wartości, np. percentyla zamiast maksimum. Taka zmiana to nowa wersja modelu oceniana na danych po październiku 2026. Danych z 2026 roku nie można już traktować jako testu.
- Pierwszy blok dużej burzy pozostaje trudny: model widzi tylko okno przed `t`, więc nie zna zaburzenia, które dotrze do L1 w trakcie prognozowanego bloku.

## Zastrzeżenia

- OMNI 2026 to dane ostateczne, więc test mierzy model, a nie system na żywo z jego opóźnieniami i brakami.
- Pliki naukowe SOLAR1 to nie strumień NOAA RTSW, z którego korzysta aplikacja. SWiPS ma status „provisional”, a L2 bez korekty ma gęstość ok. 22% niższą niż Wind ([przegląd źródeł](kp-source-survey.md)).
- 2026 to ok. 10 miesięcy jednej fazy cyklu. 55 epizodów w OMNI i 18 w SOLAR1 to mało, więc wyniki mają szeroką niepewność.
- Cykl 25 widziano przy wyborze cech w #45. Roku 2026 nie widziano przed testem.

## Odtworzenie

Polecenia uruchamiamy z katalogu głównego repozytorium. Trening i test wymagają kontenera ML, bo zapis i odczyt modelu Spark używa Parquet.

```powershell
docker compose -f infrastructure/compose/compose.ml.yaml run --rm kp-v3
python -m ml.training.omni_sources --test-period --first-year 2025 --last-year 2026 --output data/processed/omni-1min-test
docker compose -f infrastructure/compose/compose.ml.yaml run --rm --no-deps pipeline python -m ml.evaluation.kp_test_2026
```

Pierwsze polecenie buduje cache OMNI, tabelę `kp-training-v3`, raport walidacji i model w `models/kp-g1-v3/` (pomija kroki, których wynik już istnieje). Drugie przygotowuje osobny cache z 2026 rokiem. Trzecie odmawia pracy, gdy model różni się od zapisanego w planie testu albo gdy raport `data/processed/kp-test-2026/report.json` już istnieje. Wyniki pierwszego przebiegu treningu sprzed poprawki planu leżą lokalnie w `data/archive/kp-v3-run1/`.
