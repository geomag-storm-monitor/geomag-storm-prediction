# Ważność cech dla nowego modelu Kp G1+

Analiza z issue #45 wybiera od zera cechy nowego modelu (#44) z całej puli kandydatów z #42. Cel prognozy się nie zmienia: ostateczny Kp GFZ ≥ 14 trzecich (5−) w bloku UTC [t, t + 3 h). Prognoza jest własną prognozą aplikacji, a nie obserwacją ani alertem NOAA. Cechy obecnej aplikacji (`kp-features-v2`) są w wynikach tylko punktem odniesienia.

## Dane

| Dane | Źródło | Zakres | Rola |
|---|---|---|---|
| wiatr słoneczny i IMF, 1 min | NASA OMNI HRO, [opis formatu](https://omniweb.gsfc.nasa.gov/html/omni_min_data.html) | 1998–2025 | cechy z okna [t − 3 h, t) |
| Kp ostateczny | GFZ, [doi:10.5880/Kp.0001](https://doi.org/10.5880/Kp.0001), CC BY 4.0 | 1998–2025 | etykieta, Kp poprzednich bloków |
| Dst, F10.7 | NASA OMNI2 godzinowe (Dst z WDC Kyoto) | 1998–2025 | cechy stanu magnetosfery i tła |

- **Czas pomiaru przy L1:** znaczniki OMNI to czasy dotarcia do fali uderzeniowej. Czytnik `ml/training/omni_sources.py` cofa każdy rekord o medianę przesunięcia z 61 minut, bo surowe przesunięcie zmienia się skokowo z minuty na minutę. Godzinowe średnie z wyniku zgadzają się z OMNI 5 min za 2024 rok (korelacja 0,998 dla Bz i 0,9998 dla prędkości).
- **Udziały zamiast liczb minut:** ok. 6% minut dostaje po przesunięciu dwa rekordy, a sąsiednia minuta zostaje pusta. Liczniki minut zapisujemy więc jako udział minut z danymi.
- **Brak przecieku przyszłości:**
  - Dst tylko z godzin zakończonych co najmniej godzinę przed t,
  - F10.7 z poprzedniej doby UTC,
  - Kp tylko z bloków zakończonych najpóźniej o t.
- **Tabela bloków** (`ml/evaluation/kp_feature_pool.py`): 81 815 bloków po 3 h od 1.01.1998 03:00 do 31.12.2025 21:00, w tym 3325 G1+ (4,1%), i 61 cech.
- **Filtr pokrycia:** do analizy trafia 78 909 bloków z co najmniej 60 minutami Bz i plazmy, w tym 3245 G1+. Odpadło 2906 bloków i 80 zdarzeń.
- **Okres testowy:** styczeń–październik 2026 to test nowego modelu w #44. Skrypty odmawiają odczytu tych danych.

## Plan

Zasady zapisano w `ml/evaluation/kp_feature_importance_plan.json` przed uruchomieniem analizy:

- **Wybór na cyklach 23 i 24** (1998 – XI 2019): każdy cykl jest walidacją dla modelu uczonego na drugim. Z treningu usuwamy wiersze w promieniu 24 h od granicy walidacji.
- **Potwierdzenie na cyklu 25** (XII 2019 – 2025), którego wybór nie widział:
  - fold „do przodu” z treningiem na latach 1998–2019, który zachowuje kolejność czasu,
  - dla stabilności także foldy cykliczne: każdy cykl walidowany przez model z dwóch pozostałych. Fold cyklu 25 jest identyczny z foldem „do przodu”, więc liczymy go raz.
- **Modele ze stałymi parametrami, bez strojenia** (scikit-learn 1.6.1, tylko do analizy):
  - regresja logistyczna z L2,
  - gradient boosting (`HistGradientBoostingClassifier`),
  - las losowy (kontrola zgodności rankingu).

  Braki uzupełnia mediana z części treningowej. Ostateczny model powstanie w Spark MLlib.
- **Metryki:**
  - główna: PR-AUC (*average precision*),
  - poza tym: ROC-AUC, Brier, precision, recall i F1 przy progu wybranym na ostatnich 20% danych treningowych.
- **Wybór od zera:**
  1. Cechy z |ρ Spearmana| ≥ 0,9 łączymy w grupy (pełne wiązanie, bez etykiet). Wychodzi 41 grup z 59 kandydatek, a każdą reprezentuje cecha o najwyższym PR-AUC.
  2. Startujemy od dwóch kolumn jakości danych i w każdym kroku dodajemy przedstawiciela, który najbardziej podnosi średni PR-AUC. Stop przy zysku poniżej 0,005 albo przy 20 cechach.
  3. Usuwamy cechę, której permutation importance nie jest dodatnia w obu foldach wyboru ani dla boostingu, ani dla lasu.
- **Źródło danych jest potrzebne**, gdy wybrany zestaw z niego korzysta, a usunięcie jego cech obniża PR-AUC o co najmniej 0,01 w foldzie „do przodu” i w co najmniej 2 z 3 cykli.

## Wyniki v1 (pełna pula)

### Wybór

Przycinanie nie usunęło żadnej cechy.

| Krok | Cecha | Średni PR-AUC na cyklach 23–24 | Zysk |
|---|---|---:|---:|
| 0 | tylko jakość danych | 0,056 | – |
| 1 | `newell_mean`: Newell v^(4/3)·BT^(2/3)·sin^(8/3)(θ/2), 3 h | 0,564 | +0,508 |
| 2 | `pressure_max_npa`: maksymalne ciśnienie dynamiczne | 0,635 | +0,071 |
| 3 | `newell_last60_mean`: Newell z ostatnich 60 min | 0,661 | +0,026 |
| 4 | `kp_prev_thirds`: Kp bloku [t − 3 h, t) | 0,687 | +0,026 |
| 5 | `doy_cos`: pora roku | 0,696 | +0,009 |
| 6 | `ey_max_mv_m`: maksymalne v·Bs | 0,703 | +0,007 |
| (7) | `ut_cos`: godzina UT, niedodana | 0,707 | +0,004 |

**Duplikaty (|ρ| ≥ 0,9), z których każdy może zastąpić przedstawiciela bez wyraźnej straty:**
- ε Akasofu i Boyle ≈ Newell,
- min Bz ≈ Ey max,
- Bs ≈ Ey średnie,
- średnie Bz ≈ udział ujemnego Bz ≈ średnie sin²(θ/2),
- średnia, maksimum i ostatnia godzina prędkości ≈ prędkość z poprzedniego okna,
- średnia ≈ maksimum Bt,
- średnie ≈ maksymalne ciśnienie,
- ostatni Dst ≈ minimum Dst z 6 h.

### Porównanie zestawów (PR-AUC)

| Zestaw | Model | Cykl 25 („do przodu”) | Cykl 23 | Cykl 24 |
|---|---|---:|---:|---:|
| częstość G1+ (bez modelu) | – | 0,036 | 0,058 | 0,027 |
| odpowiednik obecnej aplikacji | boosting | 0,671 | 0,666 | 0,667 |
| odpowiednik obecnej aplikacji | regresja | 0,654 | 0,606 | 0,586 |
| wybrane 5 cech (v1 bez Kp) | boosting | 0,715 | 0,693 | 0,693 |
| wybrane 5 cech (v1 bez Kp) | regresja | 0,694 | 0,658 | 0,657 |
| wybrane 6 cech (z Kp) | boosting | 0,722 | 0,714 | 0,703 |
| wybrane 6 cech (z Kp) | regresja | 0,707 | 0,689 | 0,684 |
| pełna pula, 61 cech | boosting | 0,752 | 0,731 | 0,734 |

- **Wybrane 6 cech na cyklu 25 przy progu z treningu:**
  - boosting: precision 0,63, recall 0,69, F1 0,66,
  - odpowiednik aplikacji: F1 0,60.
- **Zestaw 5 cech** pochodzi z kontroli źródeł w tym samym raporcie (wybrany zestaw bez `kp_prev_thirds`). Liczono dla niego tylko PR-AUC. Jego progi i metryki alarmów policzy trening w #44.
- **Cykl 25 ma 617 zdarzeń**, więc różnice rzędu 0,01 mieszczą się w szumie. Przewaga nad obecną aplikacją jest spójna we wszystkich foldach i modelach.

### Źródła danych

| Źródło | Sama grupa (boosting, cykl 25) | Bez grupy w wybranym zestawie | Decyzja według reguły |
|---|---:|---|---|
| By/Bt i funkcje sprzężenia | 0,682 | spadek 0,054–0,074 we wszystkich foldach | potrzebne |
| gęstość i ciśnienie | 0,407 | spadek 0,010–0,015 (boosting) | potrzebne |
| Kp i Dst | 0,554 | spadek 0,007–0,031 | potrzebne (regresja) |
| Ey (Bz + prędkość) | 0,674 | spadek 0,003–0,014 | nie |
| kontekst (pora roku itd.) | 0,107 | spadek 0,001–0,009 | nie |
| Bz | 0,574 | nie dotyczy (zestaw używa Bz przez Newella i Ey) | – |
| prędkość | 0,218 | nie dotyczy | – |
| poprzednie okno | 0,426 | nie weszło do wyboru | – |

Ey i pora roku nie wymagają nowych danych, więc zostają w zestawie mimo reguły. Pełna pula bez Kp/Dst spada z 0,752 do 0,744, a bez kontekstu do 0,730.

### Zgodność rankingów

- **Ranking wszystkich 61 cech** jest umiarkowanie stabilny:
  - między foldami korelacja Spearmana wynosi 0,51–0,85,
  - między boostingiem a lasem 0,47–0,67.

  Rozrzut wynika z wielu cech niosących tę samą informację.
- **Czołówka jest zgodna** w permutation importance, w ocenie pojedynczych cech i w ścieżce L1: Newell lub ε, Ey max lub min Bz, Kp, ciśnienie i Bt.

## Wariant bez Kp i Dst

Po wynikach v1 zespół zdecydował 2026-12-13, że nowy model nie używa indeksów geomagnetycznych na żywo:

- Kp i Dst opisują burzę, która już trwa. Model z nimi uczy się, że „burza trwa dalej”, co nie pomaga przy jej początku.
- Wymagają osobnego źródła na żywo.
- W historii to inne wersje niż na żywo: ostateczny Kp GFZ zamiast szacunku NOAA i mieszane wersje Dst z Kyoto.

Wybór powtórzono od zera na puli bez grupy Kp/Dst (55 cech). Służy do tego osobny plik `ml/evaluation/kp_feature_importance_plan_no_indices.json`, który opisuje powód zmiany, a pozostałe zasady przejmuje bez zmian z v1. Wynik v1 zostaje w raporcie i w tym dokumencie.

| Krok | Cecha | Średni PR-AUC na cyklach 23–24 | Zysk |
|---|---|---:|---:|
| 1 | `newell_mean` | 0,564 | +0,508 |
| 2 | `pressure_max_npa` | 0,635 | +0,071 |
| 3 | `newell_last60_mean` | 0,661 | +0,026 |
| 4 | `doy_cos` | 0,677 | +0,017 |
| 5 | `speed_max_km_s` | 0,688 | +0,011 |
| 6 | `ey_max_mv_m` | 0,694 | +0,006 |
| (7) | `ut_cos`, niedodana | 0,699 | +0,004 |

**Wnioski:**
- Rdzeń zestawu się nie zmienił. W miejsce Kp weszła prędkość maksymalna, która w v1 przegrywała z Kp.
- Bez indeksów wszystkie użyte źródła spełniają regułę z planu: By (Newell) daje spadek 0,061–0,103, gęstość i ciśnienie 0,011–0,027, Ey 0,003–0,023, pora roku 0,013–0,020 (boosting).
- Na cyklu 25 6 cech daje 0,717 PR-AUC w boostingu i 0,690 w regresji. Przy progu z treningu boosting ma F1 0,64 (precision 0,56, recall 0,75).
- Pełna pula bez indeksów daje 0,744.

### Tylko Bz i prędkość

Issue wymaga wariantu „tylko Bz + prędkość”. Plan liczył te grupy osobno, więc zestawy łączone policzono później skryptem `ml/evaluation/kp_feature_completion_checks.py` (te same foldy i modele):

| Zestaw (PR-AUC) | Cykl 25, boosting | Cykl 25, regresja | Cykl 23 / 24, boosting |
|---|---:|---:|---|
| Bz + prędkość (17 cech) | 0,664 | 0,665 | 0,668 / 0,651 |
| Bz + prędkość + Ey (20 cech) | 0,681 | 0,687 | 0,674 / 0,657 |
| wybrane 6 cech wariantu | 0,717 | 0,690 | 0,701 / 0,700 |

Same Bz i prędkość, nawet z 17–20 cechami, wypadają słabiej niż 6 cech z By (Newell) i ciśnieniem. To potwierdza, że dodanie By_GSM do aplikacji jest uzasadnione.

## Liczba cech (analiza eksploracyjna)

Ta analiza wykracza poza plan. `ml/evaluation/kp_feature_count_curve.py` kontynuuje wybór wariantu poza próg 0,005, aż do 15 cech, nadal wybierając tylko na cyklach 23–24. Skrypt sprawdza, że pierwsze 6 kroków odtwarza wynik raportu. Każdy kolejny zestaw oceniamy na wszystkich foldach.

| Liczba cech | Dodana cecha | Cykl 25, boosting | Cykl 25, regresja | Cykl 23 / 24, boosting |
|---:|---|---:|---:|---|
| 6 | `ey_max_mv_m` | 0,717 | 0,690 | 0,701 / 0,700 |
| 7 | `ut_cos` | 0,723 | 0,693 | 0,702 / 0,708 |
| 8 | `ey_mean_mv_m` | 0,726 | 0,703 | 0,707 / 0,707 |
| 9 | `log10_temperature_mean_k` | 0,724 | 0,701 | 0,708 / 0,711 |
| 11 | `by_mean_nt` | 0,729 | 0,704 | 0,714 / 0,718 |
| 15 | `imf_ace_share` | 0,734 | 0,708 | 0,719 / 0,718 |

**Co pokazuje krzywa:**
- Jakość rośnie szybko do 6 cech.
- Między 6 a 8 cechami jest jeszcze spójny zysk we wszystkich foldach i obu modelach.
- Po 8 cechach krzywa jest prawie płaska: kolejne 7 cech daje razem +0,008 na cyklu 25.
- Próg planu przerwał wybór po godzinie UT (+0,004), choć następna cecha, średnie Ey, dała już +0,005.
- Obie dodatkowe cechy nie wymagają nowych danych.

## Decyzja

Zespół wybrał 2026-12-13 zestaw **8 cech bez indeksów geomagnetycznych** dla modelu `kp-g1-v3` (nazwa `kp-g1-v2` jest zajęta przez wcześniejszy eksperyment walidacyjny na DSCOVR):

| Cecha | Wymaga |
|---|---|
| `newell_mean` | Bz, By_GSM, prędkość |
| `newell_last60_mean` | Bz, By_GSM, prędkość |
| `pressure_max_npa` | gęstość, prędkość |
| `doy_cos` | czas prognozy |
| `speed_max_km_s` | prędkość |
| `ey_max_mv_m` | Bz, prędkość |
| `ut_cos` | czas prognozy |
| `ey_mean_mv_m` | Bz, prędkość |
| `bz_fraction`, `plasma_fraction` | liczba minut z danymi |

| Zestaw | Cykl 25, boosting | Cykl 25, regresja |
|---|---:|---:|
| odpowiednik obecnej aplikacji | 0,671 | 0,654 |
| **8 cech** | **0,726** | **0,703** |
| pełna pula bez indeksów, 55 cech | 0,744 | 0,722 |

Liczbę 8 cech wybrano po obejrzeniu wyników na cyklu 25, więc ten wynik jest lekko optymistyczny. Uczciwą ocenę da test na styczniu–październiku 2026 w #44. Kp pozostaje możliwym rozszerzeniem modelu.

**Konsekwencje dla aplikacji (#44):**
- kolektor, kontrakt pomiarów, API i baza muszą przenosić **By_GSM** z NOAA RTSW,
- okno strumienia zostaje [t − 3 h, t),
- nie są potrzebne źródła Kp, Dst ani F10.7 na żywo.

## Zastrzeżenia

- Gęstość, a więc i ciśnienie, różni się między instrumentami: Wind daje ok. 1,5 raza więcej niż ACE w danych czasu rzeczywistego. Trzeba to sprawdzić na danych na żywo z SOLAR1.
- Od 2022 roku OMNI pochodzi tylko z Wind. Plazma DSCOVR nie jest używana, bo od 2022 roku bywa błędna przy poprawnych flagach jakości (zob. przegląd źródeł w #42).
- Nie sprawdzono, czy F10.7 w OMNI2 to wartość obserwowana, czy przeliczona na 1 AU. Nie ma to wpływu na decyzję, bo F10.7 nie weszło do zestawu.
- Foldy cykliczne uczą się także na późniejszych cyklach. Kolejność czasu zachowuje tylko fold „do przodu”.
- Wyniki to jakość analizy, a nie modelu w aplikacji. Ostatecznej oceny dokona test na styczniu–październiku 2026 w #44.

## Odtworzenie

Dane źródłowe i ich sumy kontrolne opisuje [data/README.md](../../data/README.md). Polecenia uruchamiamy z katalogu głównego repozytorium:

```powershell
python -m pip install -r ml/training/requirements-kp.txt
python -m pip install -r ml/notebooks/requirements-kp-eda.txt
python -m ml.training.omni_sources
python -m ml.evaluation.kp_feature_pool
python -m ml.evaluation.kp_feature_importance
python -m ml.evaluation.kp_feature_importance --plan ml/evaluation/kp_feature_importance_plan_no_indices.json --output data/processed/kp-feature-importance-no-indices/report.json
python -m ml.evaluation.kp_feature_count_curve
python -m ml.evaluation.kp_feature_completion_checks
jupyter notebook ml/notebooks/kp_feature_importance.ipynb
```

Etapy trwają kolejno ok. 3 min, 20 s, 11 min, 10 min, 13 min i 6 min. Raporty zapisują sumy SHA-256 planu i tabeli oraz wersje bibliotek. Ponowne uruchomienie wyboru wariantu dało identyczne grupy duplikatów, te same cechy i te same wyniki kroków (różnica 0,0), więc wybór jest odtwarzalny z pliku planu. Wyniki w tym dokumencie pochodzą z raportów z 2026-12-13: v1 (plan `6bd58879…`), wariant bez indeksów (plan `5e4a2e45…`) i krzywa liczby cech (`feature_count_curve.json` obok raportu wariantu).
