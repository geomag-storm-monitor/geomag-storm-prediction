# Kolejne kroki

## Status modelu

**Model `kp-g1-v1` jest gotowy do prezentacji.** To regresja logistyczna Spark MLlib wybrana po porównaniu 12 konfiguracji. Na odłożonym teście z 2025 r. osiągnęła AP **0,618** wobec **0,086** dla prognozy opartej na historycznej częstości G1+. Do integracji używamy zamrożonej wersji i dotychczasowego progu. [Wyniki i instrukcja odtworzenia modelu](data/kp-classifier.md)

Do ukończenia aplikacji pozostaje uruchomienie wspólnego przepływu od pomiarów NOAA i symulatora przez **Kafkę, Spark Structured Streaming, API i dashboard**. Integracja z czwartego etapu została cofnięta. Przed podziałem zadań porównajmy kod ML na `feature/2-kp-data-sources` z tym, co zespół ma już na `setup/frontend`, i ustalmy wspólną bazę pracy. Commit z treningiem i oceną to `4d26ac2`. Zespół potrzebuje także dostępu do lokalnego artefaktu `models/kp-g1-v1/` lub odtworzenia go według instrukcji. Artefakt obejmuje `pipeline/` i `selection.json`. [Architektura aplikacji](../ARCHITECTURE.md) · [Zasady współpracy](../CONTRIBUTING.md)

## Podział prac

| Kolejność | Obszar | Zadanie | Jak sprawdzimy wykonanie |
|---|---|---|---|
| 1 | Uzgodnić tematy Kafki i wersjonowane kontrakty pomiaru, prognozy oraz odpowiedzi API. Ustalić przykładowe komunikaty dla danych rzeczywistych, symulacji i braku prognozy. | Producent, Spark, backend i dashboard używają tych samych pól, typów i jednostek. |
| 2 | Infrastruktura i kolektor | Uruchomić Kafkę lokalnie. Podłączyć NOAA SWPC i symulator. Zapisywać źródło, czas pomiaru, czas pierwszego odbioru i `is_simulated`. | Do Kafki trafia bieżący pomiar NOAA oraz oznaczone zdarzenie syntetyczne. Zachowujemy osobne czasy dla pola magnetycznego i plazmy. |
| 3 | Spark i ML | Odczytać pomiary z Kafki, wyliczyć wspólne cechy, uruchomić zapisany pipeline MLlib i opublikować wynik w Kafce. | Te same dane dają zgodne cechy i prawdopodobieństwo w trybie wsadowym i strumieniowym. Test obejmuje też granicę okna, duplikat, spóźnioną próbkę i brak świeżego Bz. |
| 4 | Backend | Odbierać wyniki z Kafki, zapisywać historię i wystawiać pomiary oraz prognozy przez API. | API zwraca wersję modelu, blok prognozy, prawdopodobieństwo, pokrycie, źródło i tryb. Ponowne dostarczenie komunikatu nie tworzy drugiego rekordu. |
| 5 | Frontend | Podłączyć dashboard do API. Pokazać trzygodzinny blok UTC, prawdopodobieństwo, źródło, świeżość i oznaczenie symulacji. | Dashboard pokazuje prognozę aplikacji i czytelny stan braku prognozy. Po przerwie w połączeniu pokazuje stan połączenia i wraca do pobierania danych. |

kolektor, Spark, backend i dashboard można rozwijać równolegle na tych samych przykładach komunikatów. Po stronie modelu korzystamy ze wspólnych definicji cech i kolejności kolumn zapisanej w `selection.json`. W chwili `t` cechy obejmują pomiary z `[t − 3 h, t)` odebrane do `t`, a prognoza dotyczy `[t, t + 3 h)`. Brak ważnego Bz w ostatniej godzinie pozostawia prawdopodobieństwo puste. [Źródła i okna UTC](data/kp-data-sources.md) · [Wspólne cechy Spark](../packages/features/src/kp.py)

## Kryteria wspólnego demo

- Każdy członek zespołu może uruchomić całość według jednej instrukcji. Instrukcja wskazuje także, jak uzyskać zamrożony artefakt modelu.
- Pokazujemy rzeczywisty pomiar z NOAA oraz jedną oznaczoną symulację przechodzącą przez Kafkę, Spark, API i dashboard. Symulacja pozwala przewidywalnie pokazać także zachowanie przy braku danych.
- W prezentacji wykorzystujemy notatnik EDA z wykresami, opis ETL i podziału danych, porównanie modeli MLlib, wynik testu 2025 i demonstrację działającej aplikacji. [Notatnik EDA](../ml/notebooks/kp_training_eda.ipynb) · [Dane do oceny](data/kp-evaluation-data.md) · [Wymagania zaliczeniowe](wymagania-projektu.md)

Demo uruchamiamy **w trybie cichym**. W teście 2025 model przekroczył limit fałszywych bloków alarmowych na 30 dni (**11,42 przy limicie 8**). Przed uruchomieniem powiadomień porównujemy zapisane prognozy z rzeczywistego strumienia NOAA z później opublikowanym ostatecznym Kp z GFZ. To osobne zadanie po uzyskaniu działającej integracji. [Ocena zamrożonego modelu](data/kp-classifier.md)
