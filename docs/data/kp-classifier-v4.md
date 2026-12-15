# Klasyfikator G1+ `kp-g1-v4`

Model zwraca prawdopodobieństwo, że ostateczny Kp GFZ osiągnie co najmniej 14 trzecich (5−) w bloku `[t, t + 3 h)`. G1+ to próg skali NOAA opartej na Kp; nie jest równoważny Dst ≤ −50 nT. Cechy liczy z pomiarów wiatru słonecznego przy L1 z okna `[t − 3 h, t)`, w czasie pomiaru UTC. Model uczy się na NASA OMNI 1-min z lat 1998–2025, a aplikacja zasila go danymi SOLAR1 z NOAA. To prognoza modelu, a nie obserwacja ani alert NOAA.

`kp-g1-v4` (#48) to następca [`kp-g1-v3`](kp-classifier-v3.md) przygotowany po jego jednorazowym teście na styczniu–październiku 2026. **Nie ma jeszcze niezależnego testu.** Wyniki poniżej pochodzą z walidacji na latach 1998–2025, na których wybierano cechy, model i próg, oraz z porównania cech SOLAR1 i OMNI bez etykiet. Wynik testu `kp-g1-v3` z 2026 roku pozostaje bez zmian.

## Dlaczego v4

Test `kp-g1-v3` na 2026 roku dał dobry ranking (OMNI: PR-AUC 0,709), ale za dużo fałszywych alarmów: 10,9 bloku na 30 dni na OMNI i 17,6 na SOLAR1 przy limicie 8. Na SOLAR1 przyczyną były pojedyncze skoki prędkości SWiPS. Maksima `speed_max_km_s` i `ey_max_mv_m` zgadzały się z OMNI słabo (korelacja 0,10 i 0,40), choć średnie zgadzały się dobrze (0,94–0,95). Przy współczynniku 0,0058 na km/s jedna minuta 900 km/s zamiast 450 km/s podnosiła p z ok. 0,02 do ok. 0,2, czyli powyżej progu 0,11. W walidacji v3 fold C (cykl 25) też przekraczał limit fałszywych alarmów (9,8), ale próg wybrano na połączonych foldach.

## Co się zmieniło

Plan [kp_model_plan_v4.json](../../ml/training/kp_model_plan_v4.json) ustalono 2026-12-14, zanim policzono jakikolwiek wynik v4. Względem [planu v3](../../ml/training/kp_model_plan_v3.json) zmienia tylko dwie rzeczy:

1. **Percentyl 0,95 zamiast maksimum** (`kp-features-v4`). Maksima ciśnienia, prędkości i Ey zastępuje dokładny percentyl 0,95 tych samych wartości minutowych okna, z interpolacją liniową. Minuty bez wartości są pomijane.

   | v3 | v4 | Jednostka |
   |---|---|---|
   | `pressure_max_npa` | `pressure_p95_npa` | nPa |
   | `speed_max_km_s` | `speed_p95_km_s` | km/s |
   | `ey_max_mv_m` | `ey_p95_mv_m` | mV/m |

   Prawdziwy wzrost prędkości, Ey lub ciśnienia (fala uderzeniowa, szybki strumień) trwa dziesiątki minut lub dłużej, a magnetosfera reaguje na wymuszenie podtrzymane. Pojedyncze minuty SWiPS daleko od sąsiednich to artefakty pomiaru, które maksimum przyjmuje w całości. Percentyl 0,95 pomija ok. 9 ze 180 minut (3 z 60 przy minimum pokrycia), ale podąża za poziomem trwającym dłużej. Ciśnienie objęto zmianą, bo rośnie z v². Koszt: fala uderzeniowa w ostatnich ok. 9 minutach okna nie podnosi percentyla, więc widzi ją dopiero następny blok. Parametr 0,95 wybrano z tego rozumowania, a nie przez dopasowanie do danych.

2. **Próg spełniający kryteria w każdym foldzie.** Próg kwalifikuje się tylko wtedy, gdy w foldzie A, B i C osobno daje ≤ 8 fałszywych bloków na 30 dni, czułość epizodów ≥ 0,4, czułość początków ≥ 0,25 i pokrycie ≥ 0,6. Spośród takich progów wygrywa najwyższa czułość początków na połączonych foldach, potem czułość epizodów, potem F1. Gdyby żaden próg nie spełniał kryteriów, plan bierze najniższy próg z ≤ 8 fałszywymi blokami w każdym foldzie.

Bez zmian pozostają: etykieta, źródło OMNI z wsteczną medianą przesunięcia, pozostałe 5 cech (`newell_mean`, `newell_last60_mean`, `ey_mean_mv_m`, `doy_cos`, `ut_cos`), liczniki minut, reguła pokrycia (60 minut z Bz, By i prędkością razem oraz 60 z gęstością i prędkością razem), foldy, kandydaci, reguła wyboru modelu i logika alertu (alert to p ≥ próg w bloku z prognozą). Kod cech jest wspólny dla treningu i prognozy na żywo ([packages/features/src/kp.py](../../packages/features/src/kp.py)), a kontrakt opisuje [packages/contracts/src/kp.py](../../packages/contracts/src/kp.py).

## Wybór modelu

Te same foldy co w v3: walidacja A to 12.2008–2013, B 2014–11.2019, C 12.2019–2025, z 24-godzinną przerwą przed walidacją. PR-AUC kandydatów (Spark MLlib 4.0.5):

| Kandydat | A | B | C | Średnia |
|---|---:|---:|---:|---:|
| **regresja logistyczna, regParam 0** | 0,675 | 0,681 | 0,714 | **0,690** |
| regresja logistyczna, regParam 0,01 | 0,677 | 0,678 | 0,711 | 0,688 |
| regresja logistyczna, regParam 0,1 | 0,675 | 0,670 | 0,703 | 0,683 |
| GBT, głębokość 3, 50 drzew | 0,681 | 0,675 | 0,701 | 0,686 |
| GBT, głębokość 3, 100 drzew | 0,684 | 0,677 | 0,706 | 0,689 |
| GBT, głębokość 4, 50 drzew | 0,674 | 0,673 | 0,697 | 0,681 |
| GBT, głębokość 4, 100 drzew | 0,670 | 0,675 | 0,700 | 0,681 |

Jak w v3 wygrała regresja logistyczna bez regularyzacji. Reguła progu dała **0,14**; spełnia on kryteria w każdym foldzie, więc fallback nie był potrzebny. Ostateczny model nauczono na 78 740 blokach z lat 1998–2025, w tym 3244 G1+ (te same bloki co v3).

Współczynniki (skala oryginalnych jednostek): `ey_mean_mv_m` 1,003, `ey_p95_mv_m` 0,395, `ut_cos` 0,298, `pressure_p95_npa` 0,290, `doy_cos` −0,227, `speed_p95_km_s` 0,0063 na km/s, liczniki minut ok. ±0,01, wyraz wolny −10,26. Newell: −0,0001 i 0,0002 na jednostkę.

## Walidacja 1998–2025 i porównanie z v3

| Miara | A | B | C | Razem | Kryterium |
|---|---:|---:|---:|---:|---|
| PR-AUC (bez umiejętności) | 0,675 (0,020) | 0,681 (0,033) | 0,714 (0,036) | 0,691 (0,030) | — |
| Fałszywe bloki na 30 dni | 4,1 | 5,5 | 7,7 | 5,9 | ≤ 8 |
| Czułość epizodów | 0,79 | 0,74 | 0,76 | 0,75 | ≥ 0,4 |
| Czułość początków | 0,64 | 0,59 | 0,62 | 0,61 | ≥ 0,25 |
| Pokrycie prognozą | 0,97 | 0,96 | 0,95 | 0,96 | ≥ 0,6 |
| Precyzja / czułość / F1 | 0,46 / 0,76 / 0,57 | 0,51 / 0,74 / 0,60 | 0,46 / 0,76 / 0,57 | 0,48 / 0,75 / 0,58 | — |

Porównanie na tych samych foldach (`v3 z regułą v4` służy tylko do odniesienia; v3 i jego próg pozostają zamrożone):

| Model | Próg | PR-AUC razem | Fałszywe bloki na 30 dni A / B / C | Czułość epizodów | Czułość początków |
|---|---:|---:|---|---:|---:|
| `kp-g1-v3` | 0,11 | 0,695 | 4,9 / 7,0 / **9,8** | 0,80 | 0,68 |
| `kp-g1-v3` z regułą v4 | 0,14 | 0,695 | 3,9 / 5,2 / 7,6 | 0,76 | 0,62 |
| **`kp-g1-v4`** | 0,14 | 0,691 | 4,1 / 5,5 / 7,7 | 0,75 | 0,61 |

- Na OMNI v4 nie przewiduje lepiej niż v3: PR-AUC jest o 0,004 niższe. OMNI jest oczyszczone ze skoków, więc percentyl 0,95 jest tam prawie równy maksimum.
- Mniej fałszywych alarmów w foldzie C daje wyższy próg, a nie nowe cechy: v3 z tą samą regułą progu ma prawie takie same wyniki. Kosztem jest niższa czułość, o 0,05 dla epizodów i 0,07 dla początków.
- Fold C ma 7,7 fałszywego bloku na 30 dni przy limicie 8, czyli mały zapas. Cykl 25 był widziany przy wyborze cech w #45 i przy progu v3, więc ten wynik jest raczej optymistyczny.
- Ponownie dopasowany v3 dał dokładnie te same PR-AUC foldów co zapisany raport v3, co potwierdza, że porównanie dotyczy tego samego modelu.

## SOLAR1 a OMNI bez etykiet

Kontrola z planu v4 (`solar1_agreement`) liczy cechy v3 i v4 z OMNI 1-min oraz z plików naukowych SOLAR1 (MAG L3, SWiPS L3, a gdzie L3 jest puste, SWiPS L2 bez korekty) dla prognoz 9.06–29.10.2026. Porównuje 962 bloki, w których oba źródła spełniają regułę pokrycia. **Nie otwiera żadnego pliku Kp**: w kontenerze były tylko dane SOLAR1 i cache OMNI. Wynik tylko raportujemy, niczego na jego podstawie nie wybieraliśmy.

| Cecha | Korelacja max (v3) | Korelacja p95 (v4) | Mediana SOLAR1/OMNI max → p95 |
|---|---:|---:|---|
| prędkość | 0,10 | **0,99** | 0,98 → 0,97 |
| Ey | 0,40 | **0,94** | 1,08 → 1,07 |
| ciśnienie | 0,76 | 0,71 | 0,88 → 0,84 |

Dla porównania `ey_mean_mv_m` ma korelację 0,95, a `newell_mean` 0,94. W okresach SWiPS L3 (282 bloki) i L2 bez korekty (680 bloków) obraz jest ten sam: prędkość 0,07 → 0,995 i 0,11 → 0,99, Ey 0,45 → 0,96 i 0,38 → 0,93.

- Percentyl usuwa wpływ skoków na prędkość i Ey: ich zgodność z OMNI jest teraz taka jak zgodność średnich.
- Ciśnienie się nie poprawiło. Jego rozbieżność wynika z gęstości, a nie ze skoków prędkości: SWiPS L2 bez korekty ma gęstość ok. 22% niższą niż Wind ([przegląd źródeł](kp-source-survey.md)), co widać w medianie 0,84. Ciśnienie z SOLAR1 pozostaje mniej wiarygodne niż z OMNI.
- To zgodność wejść, a nie jakość prognozy. Ile fałszywych alarmów da v4 na SOLAR1, pokaże dopiero test.

## Ograniczenia

- **Brak niezależnego testu.** Styczeń–październik 2026 został zużyty na test v3, a v4 powstał z tego, co ten test pokazał, więc nie może go testować. Plan v4 zabrania czytania etykiet Kp z 2026 roku.
- Uczciwy test v4 będzie na danych po październiku 2026, z planem ustalonym przed odczytem etykiet, gdy NASA OMNI i ostateczny Kp GFZ zostaną opublikowane. Prawdopodobnie nastąpi to po prezentacji projektu.
- Wynik walidacji jest optymistyczny, szczególnie dla foldu C, a zapas do limitu fałszywych alarmów jest mały.
- Fala uderzeniowa w ostatnich ok. 9 minutach okna nie podnosi percentyla. Pierwszy blok dużych burz był słabym punktem już w v3, bo okno `[t − 3 h, t)` widzi zaburzenie dopiero, gdy dotrze ono do L1.
- Pliki naukowe SOLAR1 to nie strumień NOAA RTSW, z którego korzysta aplikacja. SWiPS ma status „provisional”.
- Aplikacja pokazuje `above_threshold`, ale nie wysyła powiadomień (tryb cichy).

## Odtworzenie

```powershell
docker compose -f infrastructure/compose/compose.ml.yaml run --rm pipeline
docker compose -f infrastructure/compose/compose.ml.yaml run --rm --no-deps pipeline python -m ml.evaluation.compare_kp_v3_v4
```

Job `pipeline` buduje tabelę `data/processed/kp-table-v4/`, porównuje kandydatów (`data/processed/kp-model-v4-validation/report.json`), zapisuje `models/kp-g1-v4/` i wykonuje [notatnik EDA](../../ml/notebooks/kp_training_eda.ipynb) oraz [notatnik wyników](../../ml/notebooks/kp_model_v4_results.ipynb). Ten drugi pokazuje porównanie kandydatów, PR-AUC na tle samej częstości G1+, miary przy progu, kalibrację, krzywe precyzja–czułość, wybór progu i wagi modelu. Drugie polecenie porównuje v4 z v3 (`comparison_v3.json`). Potrzebuje tych samych plików źródłowych co `kp-v3`, a do porównania także tabeli i raportu walidacji v3 ([instrukcja](../../infrastructure/docker/README.md#start)). Kontrolę SOLAR1 uruchamia `python -m ml.evaluation.kp_solar1_agreement_v4` (raport w `data/processed/kp-solar1-agreement-v4/`). Streaming ładuje `models/kp-g1-v4/` domyślnie; `MODEL_PATH=models/kp-g1-v3` uruchamia poprzedni model.

Pełną walidację i dopasowanie na tej samej tabeli można również uruchomić na dwóch workerach Spark Standalone. Konfigurację i polecenia opisuje [instrukcja treningu na klastrze](../../infrastructure/docker/README.md#train-v4-on-spark-standalone), a zmierzony wynik pełnego uruchomienia [raport z klastra](kp-cluster-training-v4.md).
