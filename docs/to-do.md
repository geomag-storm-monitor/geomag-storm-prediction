# Kolejne kroki

## Status modelu

**Aplikacja używa modelu `kp-g1-v4` (#48).** To `kp-g1-v3` z percentylem 0,95 zamiast maksimum prędkości, Ey i ciśnienia, odpornym na pojedyncze skoki plazmy SWiPS, oraz z progiem 0,14, który spełnia kryteria akceptacji w każdym foldzie walidacji. Na OMNI przewiduje tak samo jak v3 (PR-AUC walidacji 0,691 wobec 0,695), a zgodność jego cech SOLAR1 z OMNI wzrosła dla prędkości z 0,10 do 0,99 i dla Ey z 0,40 do 0,94. **Nie ma jeszcze niezależnego testu**: uczciwy test będzie na danych po październiku 2026. [Wyniki v4](data/kp-classifier-v4.md)

Poprzedni model `kp-g1-v3` (#44) to regresja logistyczna Spark MLlib na 8 cechach sprzężenia wiatru słonecznego wybranych w #45, uczona na NASA OMNI 1-min i ostatecznym Kp GFZ z lat 1998–2025. Wybrano ją spośród 7 kandydatów w trzech foldach do przodu (średnia PR-AUC 0,696). W jednorazowym teście na styczniu–październiku 2026 r. osiągnęła na OMNI PR-AUC **0,709** wobec **0,051** dla prognozy opartej na częstości G1+ i wykryła 80% epizodów G1+. [Wyniki, test 2026 i odtworzenie modelu](data/kp-classifier-v3.md) · [Wybór cech](data/kp-feature-importance.md)

Ograniczenia `kp-g1-v3` z testu 2026 (wynik testu pozostaje bez zmian):

- Przy zamrożonym progu 0,11 model dał **10,9 fałszywego bloku alarmowego na 30 dni przy limicie 8**. Progu nie zmieniamy po teście.
- Z danymi SOLAR1, z których aplikacja korzysta na żywo, wynik jest wyraźnie słabszy (PR-AUC 0,32, 17,6 fałszywego bloku na 30 dni). Przyczyną są pojedyncze skoki prędkości w danych plazmy SWiPS, które podnoszą cechy maksymalne.
- Pierwszy blok dużej burzy ma zwykle niskie prawdopodobieństwo, bo zaburzenie dociera do L1 w trakcie prognozowanego bloku.

Lokalny stos Compose (Kafka, kolektor NOAA, Spark Structured Streaming, PostgreSQL, konsument, API) liczy prognozy `kp-g1-v4`. 2026-12-14 sprawdziliśmy go od symulatora do API dla scenariuszy `quiet`, `storm` i `gap` z `kp-g1-v3`; z `kp-g1-v4` działają testy streamingu, ale przebiegu całego stosu jeszcze nie powtórzyliśmy. Model nie jest w repozytorium: każdy buduje `models/kp-g1-v4/` zadaniem `kp-v4` z lokalnych danych źródłowych ([instrukcja](../infrastructure/docker/README.md#kp-g1-v4)). Poprzednie modele `kp-g1-v3` i `kp-g1-v1` można uruchomić zmienną `MODEL_PATH` ([opis v3](data/kp-classifier-v3.md), [opis v1](data/kp-classifier.md)). [Architektura aplikacji](../ARCHITECTURE.md) · [Zasady współpracy](../CONTRIBUTING.md)

## Otwarte zadania

- **Dashboard:** poszerzyć typ `ForecastFeatures` w `apps/dashboard/src/data/api-v1.ts` o pola `kp-features-v3` i `kp-features-v4`. Dashboard korzysta tylko z `bz_minutes`, które jest we wszystkich wersjach, więc działa bez tej zmiany. [Pola cech według `feature_version`](../packages/contracts/README.md)
- **Test `kp-g1-v4`:** ustalić plan testu przed odczytem etykiet i ocenić v4 na danych po październiku 2026 (OMNI i SOLAR1 z ostatecznym Kp GFZ), gdy zostaną opublikowane. Skoki plazmy SOLAR1 obsługuje już percentyl 0,95 (#48); ciśnienie z SOLAR1 nadal różni się od OMNI przez gęstość SWiPS.
- **Pełny stos z `kp-g1-v4`:** powtórzyć przebieg od symulatora do API i przeliczyć prognozy scenariuszy symulatora.
- **Ocena na żywo:** porównać zapisane prognozy ze strumienia NOAA z później opublikowanym ostatecznym Kp GFZ, zanim włączymy powiadomienia.

## Podział prac

| Kolejność | Obszar | Zadanie | Jak sprawdzimy wykonanie |
|---|---|---|---|
| 1 | Uzgodnić tematy Kafki i wersjonowane kontrakty pomiaru, prognozy oraz odpowiedzi API. Ustalić przykładowe komunikaty dla danych rzeczywistych, symulacji i braku prognozy. | Producent, Spark, backend i dashboard używają tych samych pól, typów i jednostek. |
| 2 | Infrastruktura i kolektor | Uruchomić Kafkę lokalnie. Podłączyć NOAA SWPC i symulator. Zapisywać źródło, czas pomiaru, czas pierwszego odbioru i `is_simulated`. | Do Kafki trafia bieżący pomiar NOAA oraz oznaczone zdarzenie syntetyczne. Zachowujemy osobne czasy dla pola magnetycznego i plazmy. |
| 3 | Spark i ML | Odczytać pomiary z Kafki, wyliczyć wspólne cechy, uruchomić zapisany pipeline MLlib i opublikować wynik w Kafce. | Te same dane dają zgodne cechy i prawdopodobieństwo w trybie wsadowym i strumieniowym. Test obejmuje też granicę okna, duplikat, spóźnioną próbkę i brak świeżego Bz. |
| 4 | Backend | Odbierać wyniki z Kafki, zapisywać historię i wystawiać pomiary oraz prognozy przez API. | API zwraca wersję modelu, blok prognozy, prawdopodobieństwo, pokrycie, źródło i tryb. Ponowne dostarczenie komunikatu nie tworzy drugiego rekordu. |
| 5 | Frontend | Podłączyć dashboard do API. Pokazać trzygodzinny blok UTC, prawdopodobieństwo, źródło, świeżość i oznaczenie symulacji. | Dashboard pokazuje prognozę aplikacji i czytelny stan braku prognozy. Po przerwie w połączeniu pokazuje stan połączenia i wraca do pobierania danych. |

kolektor, Spark, backend i dashboard można rozwijać równolegle na tych samych przykładach komunikatów. Po stronie modelu korzystamy ze wspólnych definicji cech i kolejności kolumn zapisanej w `selection.json`. W chwili `t` cechy obejmują pomiary z `[t − 3 h, t)` odebrane do `t`, a prognoza dotyczy `[t, t + 3 h)`. Dla `kp-g1-v3` blok potrzebuje co najmniej 60 minut z Bz, By i prędkością razem oraz 60 minut z gęstością i prędkością razem; inaczej prawdopodobieństwo pozostaje puste ze statusem `insufficient_data`. [Źródła i okna UTC](data/kp-data-sources.md) · [Wspólne cechy Spark](../packages/features/src/kp.py)

## Kryteria wspólnego demo

- Każdy członek zespołu może uruchomić całość według jednej instrukcji. Instrukcja wskazuje także, jak uzyskać zamrożony artefakt modelu.
- Pokazujemy rzeczywisty pomiar z NOAA oraz jedną oznaczoną symulację przechodzącą przez Kafkę, Spark, API i dashboard. Symulacja pozwala przewidywalnie pokazać także zachowanie przy braku danych.
- W prezentacji wykorzystujemy notatnik EDA z wykresami, opis ETL i podziału danych, wybór cech, porównanie modeli MLlib, wynik testu 2026 i demonstrację działającej aplikacji. [Notatnik EDA (`kp-training-v4`)](../ml/notebooks/kp_training_eda.ipynb) · [Notatnik wyników `kp-g1-v4`](../ml/notebooks/kp_model_v4_results.ipynb) · [Ważność cech (#45)](../ml/notebooks/kp_feature_importance.ipynb) · [Model `kp-g1-v4`](data/kp-classifier-v4.md) · [Wymagania zaliczeniowe](wymagania-projektu.md)

Demo uruchamiamy **w trybie cichym**: prognoza i przekroczenie progu są widoczne, ale bez powiadomień. W teście 2026 `kp-g1-v3` przekroczył limit fałszywych bloków alarmowych na 30 dni (**10,9 przy limicie 8** na OMNI, 17,6 na SOLAR1), podobnie jak `kp-g1-v1` w teście 2025 (11,42). `kp-g1-v4` nie ma jeszcze niezależnego testu. Przed uruchomieniem powiadomień porównujemy zapisane prognozy z rzeczywistego strumienia NOAA z później opublikowanym ostatecznym Kp z GFZ. [Ocena `kp-g1-v3`](data/kp-classifier-v3.md) · [Ocena `kp-g1-v4`](data/kp-classifier-v4.md)
