# Tutorial 1: analiza pojedynczego arkusza

Ten tutorial prowadzi przez pełną analizę jednej mapy dawnej, od skanu do warstw analitycznych:

1. [przygotowanie projektu](#1-przygotowanie-projektu),
2. [punkty kontrolne](#2-punkty-kontrolne),
3. [analiza dokładności](#3-analiza-dokładności),
4. [odwzorowanie](#4-odwzorowanie),
5. [warstwy analityczne](#5-warstwy-analityczne),
6. [zapis, eksport i rektyfikacja](#6-zapis-eksport-i-rektyfikacja).

Pracę z wieloma arkuszami i mapami z różnych lat opisuje [Tutorial 2: praca z serią](tutorial_seria.md), który zakłada znajomość tego tutorialu. Opis każdego przycisku jest w [instrukcji obsługi](manual_qmapanalyst.md), a znaczenie każdej liczby – na stronie [Jak czytać wyniki](interpretacja_wynikow.md).

> Ilustracje: arkusz VI szkicu indykacyjnego katastru gminy Milówka (1:2880) i arkusz 14 *Carte de la Pologne* G. A. Rizzi Zannoniego (1772). Punkty na szkicu Milówki są demonstracyjne.

---

## 1. Przygotowanie projektu

1. Utwórz projekt QGIS w **układzie metrycznym** obejmującym obszar mapy, np. PUWG 1992 (EPSG:2180). W tym układzie wtyczka podaje błędy w metrach, a punkty zapamiętują go przy pierwszej parze.
2. Dodaj **podkład** do wskazywania punktów: ortofotomapę, mapę topograficzną albo OpenStreetMap. Do map katastralnych potrzebna jest ortofotomapa i dane ewidencyjne, do map regionalnych wystarczy OSM lub miejscowości z PRNG.
3. Otwórz panel wtyczki (ikona QMapAnalyst na pasku narzędzi) i przyciskiem **Wczytaj skan** na pasku podglądu wczytaj skan. Skanu nie trzeba georeferować – wtyczka pracuje w pikselach.
4. Sprawdź **rozdzielczość skanu (DPI)**, zwykle podaną w metadanych biblioteki cyfrowej. Przyda się w kroku 3 do skali mianowanej i błędu w milimetrach na papierze.

---

## 2. Punkty kontrolne

![Zakładka GCP: punkty na skanie i tabela z błędami, LOO i resztą standaryzowaną w](gcp_table.png)

### Ramka mapy

Zacznij od **Zasięg mapy → Wskaż 4 rogi ramki na skanie**: kliknij cztery narożniki ramki, bez marginesów i legendy. Ramka ogranicza rektyfikację i warstwy, a po obliczeniu transformacji pokazuje zasięg mapy na mapie współczesnej.

### Wskazywanie par

1. Włącz **Dodaj pary**.
2. Kliknij obiekt na skanie, potem ten sam obiekt na mapie głównej. Tryb zostaje włączony – wskazuj kolejne pary.
3. Po trzech parach (transformacja afiniczna) i włączonym *Przeliczaj automatycznie* na mapie głównej pojawia się **żółte kółko** w przewidywanym miejscu następnego punktu. Włącz **Synchronizuj**, a mapa główna będzie podążać za skanem.

**Jakie punkty wybierać:**

* obiekty trwałe i jednoznaczne: kościoły, skrzyżowania dróg, mosty, ujścia rzek, narożniki działek (kataster), środki małych miejscowości (mapy regionalne);
* **rozłożone na całej mapie**, także przy brzegach i w narożnikach. Punkty skupione w jednej części dają dobre dopasowanie tam i ekstrapolację wszędzie indziej;
* **ile**: minimum to 3 dla transformacji afinicznej, ale do wiarygodnej oceny potrzeba **co najmniej 15–20**, a do rozróżnienia odwzorowań – **ponad 15 na obszarze większym niż 2–3°**;
* przy nazwach włącz przełącznik **Nazwy punktów** – nazwy pojawią się w raporcie i warstwach.

### Kontrola w trakcie

Tabela pod przyciskami pokazuje dla każdego punktu **Błąd**, **LOO** i **w**. Sortuj według *w*:

* **|w| > 3,29** (czerwony) – punkt podejrzany. Dwuklik w numer wiersza centruje oba widoki na punkcie. Sprawdź, czy to na pewno ten sam obiekt. Jeśli to pomyłka – popraw współrzędne (dwuklik w komórkę) albo wyłącz punkt (*Akt.*);
* **LOO wyraźnie większe od Błędu** – punkt sam ściąga transformację, zwykle bo jest odosobniony. Dodaj punkty w jego okolicy.

Nie wyłączaj punktów tylko dlatego, że mają duży błąd. Jeśli identyfikacja jest pewna, duży błąd jest **cechą mapy** i należy do wyniku.

Zapisz punkty: **Zapisz GCP** (`.points` w formacie Georeferencera albo CSV) albo – jeśli używasz biblioteki – **Zapisz analizę** (patrz [Tutorial 2](tutorial_seria.md)).

---

## 3. Analiza dokładności

![Zakładka Analiza: raport dokładności transformacji afinicznej](analysis.png)

1. W zakładce **Analiza** wybierz transformację. Zacznij od **afinicznej** – uwzględnia skurcz papieru i jest dobrym punktem odniesienia.
2. Ustaw **rozdzielczość skanu (DPI)**.
3. Przy włączonym *Przeliczaj automatycznie* raport liczy się sam. Bez tego kliknij **Oblicz transformację**.

**Czytaj raport w tej kolejności:**

1. **Dokładność dopasowania** – σ₀, RMSE, CE90 i błąd w milimetrach na papierze. To główna odpowiedź na pytanie „jak dokładna jest mapa”. Do ½ mm na papierze to dokładność rysunku pomiarowego, powyżej 1,5 mm – mapa kompilowana lub szkicowa.
2. **Parametry transformacji i skala** – skala mianowana z DPI (porównaj z podziałką), obrót (mapa orientowana magnetycznie jest obrócona o deklinację), stosunek skal X/Y (skurcz papieru).
3. **Punkty odstające** – ta sama informacja co kolumna *w*.
4. **Porównanie modeli** – czy afiniczna jest wyraźnie lepsza od Helmerta (ΔAICc > 10 – skurcz papieru) i czy wielomian wnosi coś więcej (zniekształcenia nieliniowe).
5. **Zniekształcenia lokalne** – zmienność skali i rotacji w obrębie mapy.
6. **Moran I** – czy błędy sąsiednich punktów są podobne (błąd systematyczny).
7. **Wariogram reszt** – czy błąd jest losowy, czy tworzy „płaty”, i jak są one duże.
8. **Rekonstrukcja kompilacji** – czy mapę zestawiono z części o różnej skali i obrocie.

| Wariogram reszt | Rekonstrukcja kompilacji |
|---|---|
| ![Raport: Moran I i wariogram reszt arkusza Zannoniego](analysis_variogram.png) | ![Raport: dwa obszary kompilacji na arkuszu Zannoniego](analysis_compilation.png) |

**Przykład.** Arkusz Zannoniego (31 punktów, transformacja afiniczna) ma σ₀ ≈ 2,8 km przy skali ok. 1 : 683 000. Moran I jest nieistotny, wariogram wskazuje błąd częściowo losowy, częściowo skorelowany. Rekonstrukcja kompilacji wyróżnia 7 punktów zachodniego skraju (skala +12,6%), ale przy BIC 6,6 podział jest słabo uzasadniony. Wniosek: przed tezą o osobnym źródle tej części trzeba więcej punktów w zachodniej części arkusza.

Przyciskiem **Zapisz raport…** zapiszesz raport jako PDF, TXT albo HTML. Znaczenie każdego wiersza – [Jak czytać wyniki, rozdz. 2–8](interpretacja_wynikow.md#2-raport-analizy-dokładność-dopasowania).

---

## 4. Odwzorowanie

Odwzorowanie da się wiarygodnie ustalić tylko dla map obejmujących duży obszar (najlepiej > 2–3°). Dla planu miasta czy arkusza katastralnego wszystkie odwzorowania dają tę samą geometrię – ten krok można wtedy pominąć.

### Ranking

1. W zakładce **Odwzorowanie** zostaw dopasowanie **Podobieństwo (Helmert)**. Przełącz na *Afiniczne*, jeśli wtyczka ostrzeże o anizotropii skali (skurcz papieru).
2. Kliknij **Szacuj odwzorowanie**.
3. Kandydat jest wiarygodny, gdy jest **jedynym z ΔAICc < 2**, ma **wagę ≥ 50%** i **Bootstrap ≥ 50%**, a jego parametry w panelu szczegółów nie mają gwiazdki (granica dziedziny) i błędu > 10°.
4. Wybierz kandydata w tabeli i narysuj jego **siatkę geograficzną na skanie**. Porównaj ją z siatką lub podziałką ramki narysowaną na mapie – to najlepszy test wizualny.

![Zakładka Odwzorowanie: ranking kandydatów i siatka geograficzna najlepszego z nich na skanie](projection.png)

### Kształt siatki narysowanej na mapie

Jeśli mapa ma siatkę geograficzną, to najmocniejszy dowód, bo nie zależy od punktów GCP:

1. Rozwiń sekcję **Analiza kształtu siatki narysowanej na mapie**.
2. Wybierz *Południk*, wpisz jego wartość z opisu (np. `20°`), włącz **Rysuj linię** i klikaj co najmniej 4 punkty wzdłuż linii. Prawy przycisk myszy kończy linię.
3. Obrysuj 2–3 południki i 2–3 równoleżniki rozłożone na całej mapie.
4. Kliknij **Analizuj kształt siatki**. Raport poda klasę odwzorowania (walcowe, stożkowe, Bonne'a…) i parametry, a **Użyj jako hipotezy** przeniesie je do testu hipotezy.

![Analiza kształtu siatki obrysowanej na arkuszu Zannoniego: klasa walcowa](graticule_shape.png)

### Test hipotezy i środki historyczne

Przy pojedynczym arkuszu ranking rzadko rozstrzyga. Pewniejsze jest sprawdzenie konkretnej hipotezy:

1. Rozwiń **Test hipotezy – znane parametry odwzorowania**. Wybierz mapę z listy (np. TKKP – Bonne) albo *własne parametry*, wpisz λ₀ (względem Greenwich, Ferro, Paryża…) i równoleżniki.
2. **Testuj hipotezę**: ΔAICc < 2 względem swobodnego dopasowania oznacza hipotezę zgodną z danymi, ≥ 10 – odrzuconą.
3. **Sprawdź historyczne środki (obserwatoria)** testuje odwzorowania zaczepione w 17 obserwatoriach i punktach początkowych. Na arkuszu Zannoniego dane nie rozróżniają środków – to typowy wynik dla jednego arkusza. Rozstrzyga dopiero seria (Tutorial 2).

![Hipotezy środka odwzorowania dla arkusza Zannoniego](projection_centres.png)

Szczegóły interpretacji – [Jak czytać wyniki, rozdz. 9–11](interpretacja_wynikow.md#9-ranking-odwzorowań).

---

## 5. Warstwy analityczne

![Zakładka Warstwy: siatka PUWG 1992, izolinie skali i wektory przesunięć na skanie](results.png)

W zakładce **Warstwy** ustaw najpierw parametry: promień pewności, oczko siatki (np. 200 m dla katastru, 10 km dla mapy regionalnej), powiększenie wektorów (×10–×50, aby były widoczne) i liczbę izolinii. Następnie twórz warstwy.

**Na skanie (mapa dawna):**

* **Siatka układu odniesienia** – współczesna siatka kilometrowa wygięta na skanie. Pokazuje, jak mapa „pływa”: gęstsze oczka to większa skala, skręcone – obrót.
* **Izolinie skali, rotacji i 2ω** – gdzie mapa jest rozciągnięta, obrócona i ma zniekształcone kąty.
* **Wektory przesunięć** i **okręgi błędów** – kierunek i wielkość błędu każdego punktu.
* **Obszary** – punkty pokolorowane według obszarów rekonstrukcji kompilacji.

**Na mapie głównej** (grupa *QMapAnalyst* w drzewie warstw):

* **Punkty z resztami** – wszystkie statystyki w atrybutach, gotowe do własnych analiz i stylizacji;
* **Wektory przesunięć**, **okręgi błędów** i **siatka zniekształceń** (linia przerywana tam, gdzie brak punktów – ekstrapolacja).

Warstwy odświeżają się przy każdej zmianie punktów. Lista **Nakładki** na pasku podglądu decyduje, które nakładki na skanie są widoczne.

---

## 6. Zapis, eksport i rektyfikacja

* **Eksport** (zakładka) – raport PDF z tabelą punktów i rankingiem odwzorowań, PDF z nakładkami na tle skanu, TIFF widoku i pliki CSV.
* **Rektyfikacja…** (zakładka *Analiza*) – raster dopasowany do mapy współczesnej. Metoda *Wygładzony TPS* z wygładzaniem *auto* usuwa błąd systematyczny, ale nie przeciąga każdego punktu na siłę. Porównaj *walidację krzyżową* z RMSE modelu globalnego: gdy są bliskie, korekcja niewiele daje (błąd losowy – zgodnie z wariogramem).
* Pamiętaj: **raster nie zmienia oceny mapy**. O dokładności mówi raport analizy.

Dalej: [Tutorial 2: praca z serią](tutorial_seria.md) – biblioteka punktów, wydawnictwa wieloarkuszowe, odwzorowanie całej serii i porównanie map z różnych lat.
