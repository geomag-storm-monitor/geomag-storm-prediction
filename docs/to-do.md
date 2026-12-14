# Kolejne kroki

## Status modelu

**Aplikacja używa modelu `kp-g1-v3` (#44).** To regresja logistyczna Spark MLlib na 8 cechach sprzężenia wiatru słonecznego wybranych w #45, uczona na NASA OMNI 1-min i ostatecznym Kp GFZ z lat 1998–2025. Wybrano ją spośród 7 kandydatów w trzech foldach do przodu (średnia PR-AUC 0,696). W jednorazowym teście na styczniu–październiku 2026 r. osiągnęła na OMNI PR-AUC **0,709** wobec **0,051** dla prognozy opartej na częstości G1+ i wykryła 80% epizodów G1+. [Wyniki, test 2026 i odtworzenie modelu](data/kp-classifier-v3.md) · [Wybór cech](data/kp-feature-importance.md)

Ograniczenia z testu 2026:

- Przy zamrożonym progu 0,11 model dał **10,9 fałszywego bloku alarmowego na 30 dni przy limicie 8**. Progu nie zmieniamy po teście.
- Z danymi SOLAR1, z których aplikacja korzysta na żywo, wynik jest wyraźnie słabszy (PR-AUC 0,32, 17,6 fałszywego bloku na 30 dni). Przyczyną są pojedyncze skoki prędkości w danych plazmy SWiPS, które podnoszą cechy maksymalne.
- Pierwszy blok dużej burzy ma zwykle niskie prawdopodobieństwo, bo zaburzenie dociera do L1 w trakcie prognozowanego bloku.

Lokalny stos Compose (Kafka, kolektor NOAA, Spark Structured Streaming, PostgreSQL, konsument, API) liczy prognozy `kp-g1-v3`. 2026-12-14 sprawdziliśmy go od symulatora do API dla scenariuszy `quiet`, `storm` i `gap`. Model nie jest w repozytorium: każdy buduje `models/kp-g1-v3/` zadaniem `kp-v3` z lokalnych danych źródłowych ([instrukcja](../infrastructure/docker/README.md#kp-g1-v3)). Poprzedni model `kp-g1-v1` można uruchomić zmienną `MODEL_PATH` ([opis](data/kp-classifier.md)). [Architektura aplikacji](../ARCHITECTURE.md) · [Zasady współpracy](../CONTRIBUTING.md)

## Otwarte zadania

- **Dashboard:** poszerzyć typ `ForecastFeatures` w `apps/dashboard/src/data/api-v1.ts` o pola `kp-features-v3`. Dashboard korzysta tylko z `bz_minutes`, które jest w obu wersjach, więc działa bez tej zmiany. [Pola cech według `feature_version`](../packages/contracts/README.md)
- **Skoki plazmy SOLAR1:** sprawdzić odfiltrowanie pojedynczych skoków prędkości albo cechy mniej wrażliwe na pojedyncze wartości, np. percentyl zamiast maksimum. To nowa wersja modelu, oceniana na danych po październiku 2026.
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
- W prezentacji wykorzystujemy notatnik EDA z wykresami, opis ETL i podziału danych, wybór cech, porównanie modeli MLlib, wynik testu 2026 i demonstrację działającej aplikacji. [Notatnik EDA](../ml/notebooks/kp_training_eda.ipynb) · [Dane do oceny](data/kp-evaluation-data.md) · [Wymagania zaliczeniowe](wymagania-projektu.md)

Demo uruchamiamy **w trybie cichym**: prognoza i przekroczenie progu są widoczne, ale bez powiadomień. W teście 2026 `kp-g1-v3` przekroczył limit fałszywych bloków alarmowych na 30 dni (**10,9 przy limicie 8** na OMNI, 17,6 na SOLAR1), podobnie jak `kp-g1-v1` w teście 2025 (11,42). Przed uruchomieniem powiadomień porównujemy zapisane prognozy z rzeczywistego strumienia NOAA z później opublikowanym ostatecznym Kp z GFZ. [Ocena `kp-g1-v3`](data/kp-classifier-v3.md)
