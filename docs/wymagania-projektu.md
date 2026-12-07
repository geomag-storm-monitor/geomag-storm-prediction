# Projekt Big Data — wymagania i sposób ich wykazania

## 1. Cel, tezy i metody

Chcemy sprawdzić, czy na podstawie ostatnich trzech godzin pomiarów wiatru słonecznego można oszacować prawdopodobieństwo G1+ w nadchodzącym trzygodzinnym bloku UTC. Użytkownik dashboardu ma widzieć prognozę aplikacji, okres jej ważności i jakość danych wejściowych. Poniższe tezy sprawdzimy po zbudowaniu wieloletniej tabeli treningowej.

| Teza do sprawdzenia | Metoda i podstawa wniosku |
|---|---|
| Pomiary pola magnetycznego i plazmy pozwalają lepiej wykrywać bloki G1+ niż prognoza oparta na samej częstości zdarzeń. | Porównamy regresję logistyczną Spark MLlib z prawdopodobieństwem równym częstości G1+ w zbiorze treningowym. Na tych samych późniejszych blokach podamy pole pod krzywą precyzja–czułość (PR-AUC) i liczbę zdarzeń. |
| Czas utrzymywania się ujemnego Bz wnosi informację ponad trzygodzinne średnie. | Porównamy ten sam klasyfikator z dodatkową cechą i bez niej, na identycznych podziałach czasowych. Ocenimy zmianę PR-AUC i wykrywalności początku burzy przy porównywalnej liczbie fałszywych alarmów. |

## 2. Dobór i pozyskanie danych

DSCOVR i SWPC dostarczają wielkości fizycznych dostępnych przed wydaniem prognozy. Ostateczny Kp z GFZ pozwala po czasie ocenić, co wydarzyło się w prognozowanym bloku. Dobór produktów, jednostki, licencje i reguły łączenia opisuje [specyfikacja źródeł i tabeli Kp](data/kp-data-sources.md).

| Dane | Pochodzenie, struktura i dynamika |
|---|---|
| Historia DSCOVR | Instrumenty satelitarne wykonują pomiary pierwotne. Projekt pobiera opracowane przez NOAA minutowe szeregi z archiwalnych plików NetCDF. Magnetometr i instrument plazmowy mają osobne produkty, pola pomiarowe i znaczniki jakości. |
| Strumień SWPC | Dwie serie rekordów JSON zawierają minutowe pomiary pola i plazmy, czas i identyfikator źródła. Moduł pobierający cyklicznie odczyta produkty NOAA, zapisze czas pierwszego odbioru i opublikuje zdarzenia w Apache Kafka. |
| Etykiety GFZ | Kp to wtórny, dyskretny indeks wyznaczany z obserwacji geomagnetycznych. Archiwum tekstowe WDC zawiera osiem trzygodzinnych wartości na dobę. Do oceny wybieramy wartości ostateczne. |
| Symulator | Aplikacja wytworzy zdarzenia syntetyczne według scenariusza, np. przerwy w dopływie danych. Przez brokera trafią do przetwarzania ze znacznikiem symulacji zachowanym aż do dashboardu. |

Przy pełnym pokryciu doba daje 1440 znaczników minutowych na serię i osiem bloków docelowych. W sprawozdaniu podamy **rzeczywisty** zakres UTC, liczbę plików, bajtów i rekordów dla każdego produktu, odsetek braków, duplikaty oraz udział G1+. Pierwsze 32 bloki z maja 2024 posłużą do sprawdzenia poprawności łączenia.

## 3. Ekstrakcja, analiza i przetwarzanie

| Kolejność | Co wykonamy | Co przedstawimy przy oddaniu |
|---|---|---|
| 1. ETL wsadowy | Skrypty odczytają pliki źródłowe. PySpark ujednolici czas i jednostki, uwzględni flagi jakości, usunie duplikaty i połączy agregaty z etykietami. Wynik zapiszemy w Parquet według udokumentowanego schematu. | Polecenie odtwarzające tabelę, schemat, bilans rekordów i testy granic okien oraz braków. |
| 2. Analiza eksploracyjna | W notatniku Jupyter (`.ipynb`) połączymy kod, opis metod, dane i wykresy. Na okresie treningowym porównamy rozkłady cech dla obu klas, pokrycie pomiarów i długość epizodów G1+. | Odtwarzalny notatnik z podpisanymi osiami, jednostkami i wnioskami z każdego porównania. |
| 3. Trening i strojenie | Na klastrze Apache Spark wytrenujemy i porównamy regresję logistyczną i drzewa wzmacniane z biblioteki MLlib. Parametry i próg alarmu wybierzemy na chronologicznej walidacji. Końcowy test wykonamy na odłożonym okresie. | Konfiguracja klastra i zadania, rozmiar danych, liczba partycji, czas wykonania, parametry modeli, krzywa precyzja–czułość oraz tabela precyzji, czułości, F1, PR-AUC i fałszywych alarmów na miesiąc. Wnioski odniosą się do obu tez. |
| 4. Przepływ w aplikacji | Spark Structured Streaming odczyta pomiary z Kafki, wyliczy cechy i zastosuje model. Wynik opublikuje w Kafce, skąd odbierze go backend i udostępni przez API frontendowi. | Prześledzimy jedną prognozę od zdarzeń wejściowych po wykres w dashboardzie. Porównamy cechy z obliczeniami wsadowymi i pokażemy zachowanie przy opóźnieniu lub luce. |

## Środowisko pracy

Kod Pythona, skrypty ETL, trening, strojenie i porównanie modeli opracujemy w **PyCharm**. Analizę i wizualizacje wykonamy w **Jupyterze**, który można uruchomić lokalnie. Prowadzący dopuszcza także Google Colab lub Azure Databricks do wstępnej EDA. Backend i frontend można rozwijać w środowisku odpowiednim dla ich technologii. W projekcie wykorzystamy obie ścieżki Apache Spark przewidziane w architekturze — MLlib do treningu i Structured Streaming do obsługi strumienia. [Architektura aplikacji](../ARCHITECTURE.md)
