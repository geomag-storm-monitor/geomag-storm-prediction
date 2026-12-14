# Klasyfikator G1+ w Spark MLlib

> **Historia.** Ten dokument opisuje `kp-g1-v1` na danych NOAA DSCOVR (tabela `kp-training-v1`, cechy `kp-features-v2`). Kod tego przepływu usunięto w #50; jest w commicie `9767d3e`, a polecenia poniżej działają tylko w tej wersji. Aktualny model `kp-g1-v4` opisuje [kp-classifier-v4.md](kp-classifier-v4.md).

Model `kp-g1-v3` uczony na NASA OMNI 1998–2025 i jego test na 2026 roku opisuje [kp-classifier-v3.md](kp-classifier-v3.md). Ten dokument dotyczy `kp-g1-v1` i eksperymentu `kp-g1-v2`.

Model zwraca prawdopodobieństwo, że ostateczny Kp GFZ osiągnie co najmniej 14 trzecich w nadchodzącym trzygodzinnym bloku UTC. Dane historyczne korzystają z czasu pomiaru DSCOVR. Weryfikacja dostępności przy odbiorze i porównanie wsadu ze strumieniem należą do integracji aplikacji. [Dane i podział chronologiczny](kp-evaluation-data.md)

## Dobór cech i modelu

- Punkt odniesienia to stałe prawdopodobieństwo równe częstości G1+ w blokach treningowych dopuszczonych przez regułę danych.
- Zestaw podstawowy zawiera średnie Bz, prędkości i gęstości oraz liczniki ważnych minut. Porównujemy dodatkowo minimum Bz, liczbę minut z ważnym Bz < 0 i średnie Bz wraz z pokryciem w ostatniej godzinie. Liczymy tylko minuty sprzed początku prognozowanego bloku. Zero minut z ujemnym Bz oznacza, że dostępny pomiar wystąpił; całkowity brak pomiarów Bz daje pustą wartość.
- Regresję logistyczną porównujemy dla kilku zestawów cech i sił regularyzacji L2, a GBT dla dwóch głębokości i liczby iteracji. Medianę do uzupełniania braków wyznaczamy z danych treningowych każdej próby. Liczniki zachowują informację o brakach. Regresja logistyczna używa standardyzacji wewnętrznej Spark.
- Pierwsza próba uczy się na latach 2018–2022 i ocenia rok 2023. Druga korzysta też z dostępnej części 2023 roku i ocenia rok 2024. Na wewnętrznej granicy stosujemy po 24 godziny przerwy z obu stron i wyłączamy dotknięte epizody. Średnia AP z obu prób określa jakość porównania. AP to niezinterpolowane pole pod krzywą precyzja–czułość. Prostszą regresję preferujemy przy różnicy do 0,01 AP średnio i do 0,02 w każdej próbie.
- Po wyborze dopasowujemy pipeline na latach 2018–2022. Próg alarmu i minimalne pokrycie dobieramy na całej wydzielonej walidacji 2023–2024. Zamrożony pipeline i regułę stosujemy na odłożonym 2025 roku.

## Kryteria zastosowania

Przed oceną testu przyjęto kandydackie kryteria projektu. Dopuszczamy do 8 fałszywych bloków alarmowych na 30 dni kalendarzowych. Wymagana czułość epizodów wynosi co najmniej 40%, czułość ich pierwszych bloków co najmniej 25%, a odsetek bloków z prognozą co najmniej 60%. Wymagamy także poprawy AP względem punktu odniesienia. Fałszywe alarmy liczymy w pojedynczych blokach, a sąsiadujące alarmy mogą później wymagać odrębnej obsługi powiadomień.

Prognoza wymaga co najmniej jednej poprawnej minuty Bz w ostatniej godzinie. Walidacja wybiera minimalną liczbę poprawnych minut Bz w trzygodzinnym oknie i próg prawdopodobieństwa. Wśród dopuszczalnych par reguł preferujemy wykrywalność początku epizodu, potem wykrywalność całych epizodów i F1. Czułość dla pełnego okresu uwzględnia pominięte bloki. AP, Brier i porównanie prawdopodobieństwa z obserwowaną częstością zdarzeń raportujemy dla bloków z prognozą.

## Porównanie i wybrana wersja

Trening wykonano w Spark 4.0.5 na lokalnym klastrze z dwoma executorami. Porównano 12 konfiguracji. Poniżej pokazano oba wyniki AP dla reprezentatywnych konfiguracji.

| Model i cechy | AP 2023 | AP 2024 | Średnia AP |
|---|---:|---:|---:|
| Stała częstość z treningu | 0,041 | 0,038 | 0,040 |
| Regresja, cechy podstawowe, L2 = 0,01 | 0,566 | 0,702 | 0,634 |
| Regresja, dodatkowo minimum Bz, L2 = 0,01 | 0,648 | 0,783 | 0,716 |
| Regresja, dodatkowo minuty z Bz < 0, L2 = 0,01 | 0,565 | 0,698 | 0,631 |
| Regresja, dodatkowo ostatnia godzina Bz, L2 = 0,01 | 0,590 | 0,713 | 0,651 |
| **Regresja, pełny zestaw, L2 = 0,01** | **0,662** | **0,796** | **0,729** |
| Najlepszy GBT, pełny zestaw, głębokość 3 i 24 iteracje | 0,581 | 0,692 | 0,637 |

Wybrana wersja `kp-g1-v1` to regresja logistyczna z pełnym zestawem cech. Minimum Bz poprawiło AP względem podstawowych średnich i pokrycia. Dodanie samego licznika minut z ujemnym Bz dało zbliżony wynik do zestawu podstawowego. Porównanie pełnego zestawu mierzy efekt wszystkich rozszerzeń łącznie.

Na pełnej walidacji zamrożono próg alarmu 0,081113 oraz regułę co najmniej jednej prawidłowej minuty Bz w ostatniej godzinie. Reguła dała 98,76% pokrycia prognoz, 75,00% czułości epizodów, 61,46% czułości ich pierwszych bloków i 7,63 fałszywego bloku alarmowego na 30 dni. Precyzja wyniosła 48,90%, czułość bloków 78,76%, F1 0,603, AP 0,725, a Brier 0,01985. Punkt odniesienia uzyskał Brier 0,03844.

## Zamrożony test 2025

| Metryka | Wynik |
|---|---:|
| AP modelu / punktu odniesienia | 0,618 / 0,086 |
| Brier modelu / punktu odniesienia | 0,05519 / 0,08364 |
| Precyzja alertów | 47,15% |
| Czułość bloków, łącznie z blokami bez prognozy | 53,22% |
| Czułość bloków z prognozą | 67,76% |
| F1 | 0,500 |
| Wykryte epizody | 57 z 108 |
| Wykryte pierwsze bloki epizodów | 44 z 108 |
| Pokrycie prognoz | 2 123 z 2 912 bloków (72,91%) |
| Bloki G1+ bez prognozy | 50 z 233 |
| Fałszywe bloki alarmowe | 139 (11,42 na 30 dni) |

Model przekroczył ustalony limit 8 fałszywych bloków alarmowych na 30 dni. `kp-g1-v1` pozostaje kandydatem do integracji i oceny na strumieniu bez powiadomień. Próg pozostaje zamrożony po teście. Przykład niedoszacowania prawdopodobieństwa to 105 bloków z prognozą w przedziale 10–20%. Średnia prognoza wyniosła 14,08%, a G1+ wystąpiło w 28,57% tych bloków.

Zapisane prognozy zweryfikowano względem progu, statusu braków oraz zliczeń bloków i epizodów. Lokalny wykres precyzji i czułości oraz kalibracji zapisano jako `data/processed/kp-model-v1-test/kp_model_diagnostics.png`.

[Notatnik demonstracyjny](https://github.com/geomag-storm-monitor/geomag-storm-prediction/blob/9767d3ed02824da405779794c0ca9d653e24a48b/ml/notebooks/kp_model_evaluation.ipynb) odczytuje zapisane wyniki wyboru i testu. Pokazuje porównanie kandydatów, kryteria alarmu, macierz pomyłek z osobną kolumną dla bloków bez prognozy oraz wykresy precyzja–czułość i kalibracji.

[Notatnik analizy jakości](https://github.com/geomag-storm-monitor/geomag-storm-prediction/blob/9767d3ed02824da405779794c0ca9d653e24a48b/ml/notebooks/kp_model_analysis.ipynb) pokazuje wyniki testu w kolejnych miesiącach, częstość G1+ w kolejnych latach, zapisane wyniki dodatkowych eksperymentów i przyczyny słabszych wyników. Poza wynikami wyboru i testu odczytuje `audit.json` oraz `training.parquet`.

## Eksperyment walidacyjny `kp-g1-v2`

Plan [kp_model_plan_v2.json](https://github.com/geomag-storm-monitor/geomag-storm-prediction/blob/9767d3ed02824da405779794c0ca9d653e24a48b/ml/training/kp_model_plan_v2.json) dodaje GBT z pełnym zestawem cech, maksymalną głębokością 4 i 48 iteracjami. Porównanie korzysta z tych samych dwóch prób walidacyjnych z lat 2023 i 2024 oraz tej samej reguły wyboru według AP co eksperyment `v1`. Rok 2025 wykorzystano wcześniej do testu `v1`. Oznaczenie `v2` identyfikuje plan eksperymentu.

```sh
python -m ml.training.train_kp_model --plan ml/training/kp_model_plan_v2.json --validation-report data/processed/kp-model-v2-validation/comparison.json
```

Tryb `--validation-report` zapisuje AP obu prób, średnie AP każdego kandydata i wybór według reguły walidacyjnej. Kończy działanie po zapisaniu raportu, przed dopasowaniem końcowego modelu i doborem progu alarmu.

[Notatnik walidacji](https://github.com/geomag-storm-monitor/geomag-storm-prediction/blob/9767d3ed02824da405779794c0ca9d653e24a48b/ml/notebooks/kp_model_validation.ipynb) odczytuje `comparison.json` i pokazuje ranking kandydatów oraz wyniki obu prób. Po zainstalowaniu zależności z `ml/notebooks/requirements-kp-eda.txt` otwórz go poleceniem `jupyter notebook ml/notebooks/kp_model_validation.ipynb` uruchomionym z katalogu głównego repozytorium.

W lokalnym porównaniu 13 konfiguracji (Spark 4.0.5, `local[2]`) GBT 4/48 poprawił wynik względem GBT 3/24 w obu próbach. Wybrana pozostała regresja logistyczna. Na Windowsie do tego uruchomienia pliki Parquet wczytano przez PyArrow i przekazano do Sparka z czasami UTC.

| Model z pełnym zestawem cech | AP 2023 | AP 2024 | Średnie AP |
|---|---:|---:|---:|
| Regresja logistyczna, L2 = 0,01 | 0,662 | 0,796 | 0,729 |
| GBT 4/48 | 0,609 | 0,725 | 0,667 |
| GBT 3/24 | 0,594 | 0,687 | 0,641 |

## Porównanie zestawów cech

Skrypt [compare_kp_features.py](https://github.com/geomag-storm-monitor/geomag-storm-prediction/blob/9767d3ed02824da405779794c0ca9d653e24a48b/ml/evaluation/compare_kp_features.py) porównuje zestawy cech z Bz, prędkością, gęstością i v·Bs na tych samych dwóch próbach walidacyjnych. Nie czyta testu z 2025 r. i nie zmienia zapisanego modelu. Wynik zapisuje w `data/processed/kp-feature-comparison/comparison.json`.

```sh
python -m ml.evaluation.compare_kp_features
```

Tabelę wyników i decyzję o pozostawieniu `kp-g1-v1` opisuje sekcja 3.5 [notatnika analizy](https://github.com/geomag-storm-monitor/geomag-storm-prediction/blob/9767d3ed02824da405779794c0ca9d653e24a48b/ml/notebooks/kp_model_analysis.ipynb).

Przy obliczaniu przedziału 95% różnicy AP pomijane jest całe losowanie, jeśli choć w jednej z prób walidacyjnych wylosowane bloki nie zawierają G1+. Raport JSON podaje liczbę zaplanowanych losowań w `bootstrap_draws` i liczbę wykorzystanych w `bootstrap_draws_used` dla każdego wyniku. Jeśli nie ma żadnego poprawnego losowania, `difference_interval_95` ma wartość `null` (`n/a` w tabeli wyjściowej).

## Odtworzenie

Po zbudowaniu ośmioletniej tabeli i podziału, z katalogu głównego repozytorium i w środowisku Spark, uruchom polecenia poniżej. Do lokalnego uruchomienia wystarczy Linux lub kontener z Pythonem 3.12 i Javą 17.

```sh
python -m ml.training.build_kp_features
python -m ml.training.train_kp_model
python -m ml.evaluation.evaluate_kp_model
```

Trening korzysta z konfiguracji mastera podanej przez Spark. W lokalnym klastrze z dwoma executorami można ustawić `PYSPARK_SUBMIT_ARGS='--master local-cluster[2,1,1024] --executor-memory 768m --driver-memory 1g pyspark-shell'`. Katalog roboczy dystrybucji Spark i dane muszą być dostępne dla procesów executora. [Regresja logistyczna w Spark 4.0.5](https://spark.apache.org/docs/4.0.5/api/python/reference/api/pyspark.ml.classification.LogisticRegression.html) · [GBT w Spark 4.0.5](https://spark.apache.org/docs/4.0.5/api/scala/org/apache/spark/ml/classification/GBTClassifier.html)

`models/kp-g1-v1/pipeline/` zawiera pipeline Spark ML. `selection.json` w tym katalogu rejestruje reguły oceny, źródła, kolejność cech, metryki porównania, parametry modelu i próg. `data/processed/kp-model-v1-test/` zawiera osobny raport oraz prognozy w Parquet. W przypadku braku prognozy prawdopodobieństwo oraz pole alarmu pozostają puste, a status informuje o braku danych. Dane, modele i wyniki są przechowywane lokalnie.

Gdy zapisane wyniki są dostępne, uruchom notatnik demonstracyjny poleceniami poniżej z katalogu głównego repozytorium. Do wyświetlenia wyników wystarczą zależności notatnika.

```sh
python -m pip install -r ml/notebooks/requirements-kp-eda.txt
jupyter notebook ml/notebooks/kp_model_evaluation.ipynb
```
