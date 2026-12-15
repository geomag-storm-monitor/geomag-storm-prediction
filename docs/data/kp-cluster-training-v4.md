# Trening `kp-g1-v4` na klastrze Spark Standalone

Raport z jednego pełnego uruchomienia treningu `kp-g1-v4` na klastrze Spark Standalone (#57). Wymagania projektu ([punkt 3](../wymagania-projektu.md)) zakładają trening i porównanie modeli MLlib na klastrze Apache Spark. Standardowy pipeline działa w trybie lokalnym `local[4]`. To uruchomienie powtarza na klastrze tę samą walidację i to samo dopasowanie. Nie jest to niezależny test modelu.

## Co uruchomiono

- **Dane:** istniejąca tabela `data/processed/kp-table-v4/`, czyli NASA OMNI 1-min i ostateczny Kp GFZ z lat 1998–2025, łącznie 81 815 bloków 3-godzinnych.
- **Plan:** [kp_model_plan_v4.json](../../ml/training/kp_model_plan_v4.json). Cechy, etykieta G1+ dla bloku `[t, t + 3 h)`, foldy A/B/C, kandydaci i reguła progu są takie same jak w [dokumentacji v4](kp-classifier-v4.md).
- **Klaster:** Spark 4.0.5 w Docker Compose ([compose.ml-cluster.yaml](../../infrastructure/compose/compose.ml-cluster.yaml)):
  - master,
  - dwa workery, każdy z 2 rdzeniami i 1 GiB pamięci executora,
  - osobny kontener z driverem (2 GiB).

  Wszystkie kontenery działały na jednym komputerze z Docker Desktop (12 logicznych CPU, ok. 7,7 GiB RAM dla Dockera). `default_parallelism` i `spark.sql.shuffle.partitions` wynoszą 4.
- **Kod:** commit `d4ab207`. Polecenia do uruchomienia opisuje [instrukcja](../../infrastructure/docker/README.md#train-v4-on-spark-standalone).
- **Data:** 2026-12-15, 08:07–08:13 UTC.

Wyniki zapisują się w `data/processed/kp-cluster/v4-<id>/`. Katalog ten nie jest commitowany. Zawiera:
- `runtime.json` z pomiarami klastra,
- `model/selection.json` z wyborem modelu i metrykami walidacji,
- `model/pipeline/` z dopasowanym modelem.

Model z tego uruchomienia nie zastępuje `models/kp-g1-v4/`, z którego korzysta streaming.

## Pomiary klastra

| Miara | Wartość |
|---|---|
| Czas całego joba (ze startem i zamknięciem Sparka) | 338,8 s |
| Udane taski fit: `spark-worker-1` | 13 247 |
| Udane taski fit: `spark-worker-2` | 13 257 |
| Ukończone stage'e fit według liczby tasków | 6 601 × 4, 22 × 3, 34 × 1 |
| Stage'e fit z taskami na obu workerach | 6 623 |

Liczone są tylko joby dopasowania modelu (grupa `kp-model-fit`). Predykcje walidacyjne i zapis modelu nie są uwzględnione. Oba workery wykonały zbliżoną liczbę tasków, więc praca rzeczywiście była dzielona między nie.

## Wyniki modelu

Wybór i metryki są takie same jak w lokalnym raporcie v4. PR-AUC kandydatów zgadza się z dokładnością do 0,0001.

| Kandydat | Średnie PR-AUC | Czas walidacji: klaster | Czas walidacji: lokalnie |
|---|---:|---:|---:|
| **regresja logistyczna, regParam 0** | **0,690** | 30,8 s | 22,6 s |
| regresja logistyczna, regParam 0,01 | 0,688 | 18,0 s | 14,2 s |
| regresja logistyczna, regParam 0,1 | 0,683 | 15,2 s | 12,3 s |
| GBT, głębokość 3, 50 drzew | 0,686 | 46,1 s | 31,5 s |
| GBT, głębokość 3, 100 drzew | 0,689 | 71,3 s | 55,3 s |
| GBT, głębokość 4, 50 drzew | 0,681 | 46,1 s | 34,1 s |
| GBT, głębokość 4, 100 drzew | 0,681 | 87,3 s | 67,4 s |
| **Razem** | | **314,8 s** | **237,4 s** |

Na połączonych foldach walidacyjnych, przy wybranym progu p ≥ 0,14:
- precyzja 0,475,
- czułość 0,751,
- F1 0,582,
- 5,9 fałszywego bloku alarmowego na 30 dni,
- czułość epizodów 0,755,
- czułość początków 0,612,
- pokrycie prognozą 95,9%.

Finalny model dopasowano na 78 740 blokach (3 244 G1+) z prognozami od 1998-01-01 03:00 UTC do 2025-12-31 21:00 UTC.

## Wnioski

- Trening działa na klastrze Spark Standalone i daje ten sam model co tryb lokalny. Wyniki nie zależą więc od trybu uruchomienia.
- Klaster był ok. 33% wolniejszy niż `local[4]`. Tabela jest mała (ok. 7 MB w Parquet), a oba workery dzielą jeden komputer. Narzut na komunikację i planowanie tasków przeważa nad zyskiem z równoległości. Przyspieszenia można się spodziewać dopiero przy większych danych albo na kilku fizycznych maszynach.
- Wcześniejsza próba (14–15.12.2026) przerwała się przez brak miejsca na dysku C:, a nie przez błąd w kodzie. Przy 16 GB wolnego miejsca pełne uruchomienie przeszło bez błędów.
- Wyniki pochodzą z walidacji na latach 1998–2025, na których wybierano cechy, model i próg. To prognoza modelu, a nie obserwacja ani alert NOAA.
