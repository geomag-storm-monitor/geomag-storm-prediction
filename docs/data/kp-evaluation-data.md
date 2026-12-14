# Dane do oceny klasyfikatora G1+

> **Historia.** Ten dokument opisuje `kp-g1-v1` na danych NOAA DSCOVR (tabela `kp-training-v1`, cechy `kp-features-v2`). Kod tego przepływu usunięto w #50; jest w commicie `9767d3e`, a polecenia poniżej działają tylko w tej wersji. Aktualny model `kp-g1-v4` opisuje [kp-classifier-v4.md](kp-classifier-v4.md).

## Zakres historyczny

Tabela obejmuje 23 376 trzygodzinnych bloków UTC z lat 2018–2025. Wśród nich 710 bloków ma klasę G1+. Dla każdego bloku dostępna jest ostateczna etykieta Kp z GFZ. Wiatru słonecznego dostarczają minutowe produkty DSCOVR `m1m` i `f1m`. Reguły wyznaczania cech, jakości i etykiet są wspólne z tabelą kontrolną z maja 2024. [Źródła i kontrakt tabeli](kp-data-sources.md)

Pobrano 5 756 plików wejściowych o łącznym rozmiarze 267 979 765 bajtów. Katalog NOAA pokazuje przerwę obu produktów od 14 sierpnia do 28 września 2025 włącznie. Bloki z tego okresu są nadal obecne w tabeli. Brak pomiarów widać w licznikach pokrycia. Raport oceny powinien podawać, dla ilu bloków model mógłby wydać prognozę. Historia DSCOVR jest wyrównana według czasu pomiaru, ponieważ archiwum nie podaje rzeczywistego czasu pierwszego odbioru.

| Rok UTC | Bloki | Bloki G1+ | Początki epizodów | Brak etykiety | Pokrycie Bz / prędkości / gęstości |
|---|---:|---:|---:|---:|---:|
| 2018 | 2 920 | 40 | 22 | 0 | 85,65% / 87,34% / 87,20% |
| 2019 | 2 920 | 33 | 19 | 0 | 46,93% / 46,80% / 46,35% |
| 2020 | 2 928 | 15 | 10 | 0 | 81,70% / 80,33% / 79,93% |
| 2021 | 2 920 | 41 | 26 | 0 | 97,06% / 96,31% / 96,31% |
| 2022 | 2 920 | 100 | 60 | 0 | 94,58% / 93,70% / 93,70% |
| 2023 | 2 920 | 120 | 52 | 0 | 97,59% / 91,93% / 91,93% |
| 2024 | 2 928 | 122 | 46 | 0 | 93,23% / 90,72% / 90,72% |
| 2025 | 2 920 | 239 | 109 | 0 | 67,46% / 59,39% / 59,39% |

Pokrycie to udział ważnych pomiarów w oczekiwanych minutach wejściowych. Początek epizodu zaliczamy do roku UTC, w którym wystąpił.

## Podział chronologiczny

| Zbiór | Nominalny okres UTC | Bloki po wyłączeniach | Bloki G1+ | Epizody G1+ | Zastosowanie |
|---|---|---:|---:|---:|---|
| Trening | 2018–2022 | 14 600 | 229 | 137 | EDA, dopasowanie transformacji oraz trening. |
| Walidacja | 2023–2024 | 5 798 | 226 | 96 | Porównanie modeli i cech oraz wybór progów. |
| Test końcowy | 2025 | 2 912 | 233 | 108 | Jednorazowa ocena po zamrożeniu cech, modelu i progów. |

Wyłączamy po 24 godziny z obu stron granic między zbiorami. Wyłączamy też wcześniej analizowane 32 bloki z maja 2024. Jeśli ciąg kolejnych bloków G1+ przecina granicę albo dotyka wyłączonych bloków, wyłączamy cały ciąg. Te reguły wyłączyły łącznie 66 bloków. Audyt zapisuje przyczynę dla każdego z nich. Epizod zaczyna się przy przejściu do G1+ i kończy wraz z końcem ostatniego kolejnego dodatniego bloku. Brak etykiety przerywa ciąg. Kontrola zapisanych partycji potwierdziła ich rozłączność i brak epizodów podzielonych między zbiory.

W teście 705 bloków nie ma żadnej ważnej cechy, w tym 47 z 233 bloków G1+. Ocena powinna podać osobno jakość wydanych prognoz, odsetek bloków z prognozą oraz liczbę zdarzeń przypadających na bloki bez prognozy.

W dalszych etapach uczymy uzupełniania braków, skalowania i innych parametrów transformacji wyłącznie na danych treningowych danego podziału. Tylko wcześniej dostępne cechy i liczniki pokrycia mogą wejść do modelu. Kolumny Kp i etykiety służą do wyznaczania klas i oceny.

## Odtworzenie danych i EDA

Z katalogu głównego repozytorium, w Pythonie 3.12 i z Javą 17, uruchom poniższe polecenia. Na Windowsie do zapisu Parquet użyj lokalnego kontenera Linux lub WSL.

```sh
python -m pip install -r ml/training/requirements-kp.txt
python -m ml.training.fetch_kp_history
python -m ml.training.build_kp_table --manifest data/raw/kp-history/manifest.json --cache data/raw/kp-history --output data/processed/kp-history
python -m ml.evaluation.prepare_kp_splits
python -m pip install -r ml/notebooks/requirements-kp-eda.txt
jupyter notebook ml/notebooks/kp_training_eda.ipynb
```

W kolejnych uruchomieniach wykorzystaj zachowany manifest, który przypina wersje wybranych obiektów NOAA oraz sumy SHA-256 wszystkich plików. W razie potrzeby wskaż nowy katalog wynikowy przez `--output`. Dane i wyniki są ignorowane przez Git.

| Plik lub katalog | Zawartość |
|---|---|
| `data/raw/kp-history/manifest.json` | Adresy, rozmiary i sumy kontrolne wejść. |
| `data/processed/kp-history/training.parquet/` | Pełna tabela cech, pokrycia i etykiet w porządku czasowym określonym przez kolumnę czasu. |
| `data/processed/kp-history/provenance.json` | Wersje produktów, zakresy, rozmiary, liczby rekordów i informacje o jakości plików. |
| `data/processed/kp-evaluation/splits.parquet/` | Osobne partycje `split=train`, `split=validation` i `split=test`. |
| `data/processed/kp-evaluation/audit.json` | Roczne pokrycie, braki etykiet, liczby bloków i epizodów oraz wyłączenia. |

## Wyniki EDA na treningu

Wyniki poniżej pochodzą z ówczesnej wersji notatnika (commit `9767d3e`). Obecny [notatnik EDA](../../ml/notebooks/kp_training_eda.ipynb) opisuje tabelę `kp-training-v4`. Notatnik odczytywał wyłącznie `split=train` i sprawdzał górną granicę czasową. G1+ wystąpiło w 1,57% bloków. Mediana długości epizodu to jeden blok, a najdłuższy epizod trwał 10 bloków. Wśród dostępnych pomiarów mediana średniego Bz wyniosła −3,63 nT dla G1+ i −0,08 nT dla klasy 0. Mediany prędkości wyniosły odpowiednio 491 i 399 km/s, a gęstości 10,98 i 6,82 cm⁻³. Te różnice uzasadniają porównanie cech w modelu. 

Co najmniej jednej cechy brakowało w 10,04% dodatnich bloków i 14,18% pozostałych. To porównanie opisuje łącznie cały okres treningowy, w którym pokrycie silnie zmieniało się między latami. Odrzucenie wszystkich niepełnych bloków usunęłoby 23 dodatnie bloki. Zachowujemy braki i liczniki pokrycia. Na walidacji porównamy podstawowe średnie ze wzbogaconym zestawem cech obejmującym minimum Bz, czas z ujemnym Bz i wybrane krótsze okna. Regułę wydawania prognozy w warunkach niepełnych danych również wybierzemy na walidacji.

Macierz korelacji rang Spearmana pokazuje, że zależności między trzema średnimi pomiarowymi są słabe (`|ρ| < 0,05`). Korelacje średniego Bz, prędkości i gęstości z etykietą G1+ wynoszą odpowiednio −0,14, +0,11 i +0,14. Każda komórka wykresu podaje liczbę dostępnych par. Wyniki opisują zależności pojedynczych cech na treningu.

Wykonany lokalnie notatnik z pięcioma wykresami znajduje się w `data/processed/kp-evaluation/kp_training_eda.executed.ipynb`.

Porównanie modeli i wynik zamrożonego testu opisuje [dokumentacja klasyfikatora](kp-classifier.md).
