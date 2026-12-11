# Tutorial 2: praca z serią

Ten tutorial zakłada znajomość [Tutorialu 1: analiza pojedynczego arkusza](tutorial_arkusz.md). Wskazywanie punktów, czytanie raportu analizy, odwzorowanie i warstwy działają dla każdego arkusza serii tak samo jak tam. Tutaj dochodzi to, co łączy wiele skanów:

1. [biblioteka punktów i zestaw roboczy](#1-biblioteka-punktów-i-zestaw-roboczy),
2. [arkusze w bibliotece](#2-arkusze-w-bibliotece),
3. [macierz pokrycia](#3-macierz-pokrycia),
4. [wydawnictwo wieloarkuszowe](#4-wydawnictwo-wieloarkuszowe),
5. [wyrównanie blokowe i kompilacja wydawnictwa](#5-wyrównanie-blokowe-i-kompilacja-wydawnictwa),
6. [odwzorowanie serii](#6-odwzorowanie-serii),
7. [rektyfikacja wydawnictwa i mapa niepewności](#7-rektyfikacja-wydawnictwa-i-mapa-niepewności),
8. [seria czasowa – mapy z różnych lat](#8-seria-czasowa--mapy-z-różnych-lat).

„Seria” oznacza tu dwie różne rzeczy, które wtyczka obsługuje osobno:

* **wydawnictwo wieloarkuszowe** – jedna mapa podzielona na arkusze (np. mapa Brodowskiego, 1796–1802, 32 arkusze). Pytania: czy arkusze do siebie pasują, jak je zszyć, w jakim odwzorowaniu i z jakich źródeł je zestawiono (kroki 4–7);
* **seria czasowa** – różne mapy tego samego obszaru z różnych lat (np. zestaw „TKKP”: Polonia et Silesia 1585, Zannoni 1772, Karte von West-Galizien 1801–1808, TKKP 1822–1843). Pytania: jak rosła dokładność i kto od kogo kopiował (krok 8).

Szczegóły przycisków – [instrukcja, rozdz. 3](manual_qmapanalyst.md#3-zakładka-biblioteka), znaczenie liczb – [Jak czytać wyniki](interpretacja_wynikow.md).

---

## 1. Biblioteka punktów i zestaw roboczy

W serii te same obiekty wskazuje się na wielu skanach. **Biblioteka punktów** (jeden plik GeoPackage) gwarantuje, że to naprawdę te same punkty, o tych samych współrzędnych, i pozwala porównywać mapy punkt po punkcie.

![Zakładka Biblioteka: plik biblioteki, zestaw roboczy „TKKP”, macierz pokrycia i seria czasowa](library_tab.png)

1. W zakładce **Biblioteka** kliknij **Nowa** i wybierz układ (np. EPSG:2180). Wtyczka zapamięta ścieżkę.
2. **Importuj…** punkty z warstwy projektu albo CSV: miejscowości z PRNG, kościoły z OSM, obiekty BDOT10k. Duplikaty (ta sama nazwa w zadanym promieniu) są pomijane. Dawne nazwy możesz dopisać w polu nazw dawnych, oddzielając je znakiem `|` (np. `Ilza|Ilsa`).
3. Utwórz **zestaw** dla obszaru badań (menu zestawów → *Nowy zestaw z zaznaczonych…*). Zestaw to robocza lista punktów: z niego korzystają wyszukiwarka, *Następny z zestawu* i macierz pokrycia. Dla serii czasowej wybierz punkty, które mają szansę występować na wszystkich mapach – zwykle miasta, parafie i ujścia rzek.

**Wskazywanie punktów z biblioteki** (zakładka *GCP*):

* kliknij obiekt na skanie, a potem punkt biblioteki na mapie głównej – kliknięcie przyciąga się do punktu (do 10 px);
* albo wpisz nazwę w **wyszukiwarce** (także nazwę dawną, bez polskich znaków);
* **Następny z zestawu** proponuje kolejny brakujący punkt, a żółte kółko na skanie pokazuje, gdzie go szukać;
* obiekt pominięty przez kartografa oznacz **Brak na mapie**. To informacja o mapie, nie błąd;
* niepewną identyfikację oznacz w kolumnie *Status* jako *niepewny*. Z włączonymi *Wagami a priori* (zakładka *Analiza*) taki punkt waży mniej.

![Zakładka GCP z punktami biblioteki: ikona łącza przy numerze wiersza, zestaw i „Następny z zestawu”, ramka mapy na skanie](gcp_library.png)

---

## 2. Arkusze w bibliotece

Każdy skan zapisany w bibliotece to **arkusz** jakiejś **mapy**. Opis mapy (tytuł, autor, lata, skala) jest wspólny dla jej arkuszy.

1. Przeprowadź analizę skanu jak w Tutorialu 1: **ramka mapy** (konieczna w wydawnictwie!), punkty, kontrola odstających.
2. Kliknij **Zapisz analizę**. Przy pierwszym zapisie wybierz mapę z listy albo *Nowa mapa…* i podaj **numer arkusza** oraz DPI.
3. Kolejny skan: **Resetuj** (zakładka *GCP*) czyści panel, a potem wczytaj następny skan. Wtyczka zapyta o zapis, jeśli zostały niezapisane zmiany.
4. **Mapy i arkusze…** pokazuje wszystkie mapy i arkusze. Dwuklik wczytuje arkusz razem ze skanem.

![Okno „Mapy i arkusze”: mapy według roku, arkusze TKKP z liczbą punktów i skanem](maps_dialog.png)

W wydawnictwie wieloarkuszowym wskaż też **punkty wiążące**: ten sam punkt biblioteki na dwóch sąsiednich arkuszach, w strefie zakładki. Spinają one arkusze w wyrównaniu blokowym.

---

## 3. Macierz pokrycia

**Macierz pokrycia…** (zakładka *Biblioteka*) pokazuje, który punkt zestawu jest na której mapie: ✓ obecny, ○ brak na mapie, · poza zasięgiem arkusza, ! odstający, puste – jeszcze nie wskazany.

![Macierz pokrycia zestawu „TKKP”: pogrubione – punkty wspólne wszystkim mapom](coverage.png)

Używaj jej jako listy zadań:

* **puste komórki** – punkty do wskazania (dwuklik w kolumnę wczytuje tę mapę);
* **pogrubione wiersze** – punkty wspólne wszystkim mapom, czyli podstawa porównań w serii czasowej. Im ich więcej, tym pewniejsze wnioski o kopiowaniu;
* **czerwone wiersze** (odstający na ≥ 2 mapach) – sprawdź współrzędne tego punktu w bibliotece. Często to pomyłka w bibliotece, a nie na mapach.

---

## 4. Wydawnictwo wieloarkuszowe

**Mapy i arkusze… → zaznacz mapę → Wydawnictwo wieloarkuszowe…**

![Wydawnictwo wieloarkuszowe: zgodność arkuszy – skala, obrót, RMSE](publication.png)

* Karta **Arkusze** – skala, obrót i RMSE każdego arkusza. Arkusz o skali wyraźnie innej niż reszta to zwykle arkusz spoza cięcia (mapa poglądowa, inne wydanie) albo zły DPI.
* Karta **Zakładki** – punkty wskazane na dwóch arkuszach i ich rozbieżność. Rozbieżność wielokrotnie większa od RMSE oznacza pomyłkę identyfikacji na jednym z arkuszy.
* **Skorowidz arkuszy** – zasięgi arkuszy na mapie współczesnej. Pozwala szybko zobaczyć brakujące arkusze i źle wskazane ramki.

---

## 5. Wyrównanie blokowe i kompilacja wydawnictwa

Karta **Wyrównanie blokowe** wyrównuje wszystkie arkusze naraz: punkty każdego arkusza, punkty wiążące i warunki zszycia wspólnych narożników ramek.

![Wyrównanie blokowe mapy Brodowskiego: tabela arkuszy z kolumną „Bez zszycia”, wykres zszycia, podsumowanie z wariogramem i kompilacją](block_compilation.png)

1. **Model arkusza**: *Biliniowa w ramce* (domyślna) przeprowadza cztery narożniki ramki w dowolny czworokąt i zszywa się najtaniej.
2. **Sprawdź kolumnę *Siatka*** (wiersz, kolumna arkusza w układzie wydawnictwa). Wtyczka wykrywa ją sama, ale gdy dwa arkusze mają to samo pole, podsumowanie to zgłasza. Popraw dwuklikiem (np. „2, 3”) i **Zapisz układ siatki**. Błędna siatka psuje zszycie i udaje osobny obszar kompilacji.
3. **Suwak „niezależne ↔ zszyte”** i **wykres zszycia**: płaska krzywa oznacza, że arkusze rysowano jako jedną konstrukcję, a stroma – że każdy ma własne zniekształcenia.
4. **Arkusz odstający** (czerwony wiersz) jest przesunięty względem sąsiadów jako całość. Jeśli podsumowanie wymienia go też wśród *podejrzanie odległych zszytych narożników*, to najpewniej arkusz spoza cięcia – zaznacz mu **Bez zszycia**. Na przykładzie mapy Brodowskiego tak oznaczono arkusze 24, 25 i 31b.
5. **Podsumowanie** podaje też wariogram reszt całego wydawnictwa i **kompilację**: liczbę obszarów o jednolitej skali i obrocie oraz werdykt.
6. **Obszary kompilacji** dodaje warstwę punktów pokolorowanych według obszarów na mapie głównej. Obszar obejmujący kilka arkuszy oznacza wspólny podkład, a granica obszaru w środku arkusza – szew kompilacji.

![Obszary kompilacji mapy Brodowskiego na mapie współczesnej](regions_main.png)

**Przykład.** Mapa Brodowskiego (31 arkuszy w wyrównaniu): σ₀ ≈ 194 m, szczeliny po zszyciu średnio 13 m, arkusz 21 odstający (przesunięcie 900 m). Kompilacja wyróżnia 10 obszarów (rozrzut skali 4,2%, obrotu 8,7°), więc mapę najpewniej zestawiono z różnych źródeł. Podsumowanie zgłasza jednak arkusze 11 i 12 w tym samym polu siatki – przed wnioskami trzeba poprawić kolumnę *Siatka*.

---

## 6. Odwzorowanie serii

Pojedynczy arkusz rzadko rozstrzyga o odwzorowaniu (Tutorial 1, krok 4). Całe wydawnictwo obejmuje zwykle kilka stopni – a to wystarcza.

**Wyrównanie blokowe → Odwzorowanie serii…**

![Okno „Odwzorowanie serii”: ranking z bootstrapem i szczegóły najlepszego kandydata](series_projection.png)

1. **Model arkusza**: *Afiniczny (skurcz papieru)*. Waga zszycia i flagi *Bez zszycia* są brane z karty wyrównania – ustaw je najpierw tam.
2. **Szacuj odwzorowanie serii**. Ranking czyta się jak dla arkusza, ale σ₀ jest w metrach terenu, a **Bootstrap** losuje arkusze: wysoki udział znaczy, że wynik nie zależy od pojedynczego arkusza.
3. **Sprawdź parametry zwycięzcy.** Parametr na granicy dziedziny (gwiazdka, np. φ₂ = 85°) albo z błędem > 10° to rozwiązanie zdegenerowane – wynik nierozstrzygnięty mimo wysokiej wagi.
4. **Sprawdź historyczne środki (obserwatoria)**: przy serii ta tabela zwykle rozstrzyga więcej niż przy arkuszu. Środek z ΔAICc < 2 i ujemną różnicą względem swobodnego dopasowania trafia do testu hipotezy.
5. **Test hipotezy** – parametry z literatury dla całej serii.
6. **Eksport CSV…** zapisuje ranking z parametrami i przedziałami.

![Hipotezy środka odwzorowania dla serii](series_centres.png)

---

## 7. Rektyfikacja wydawnictwa i mapa niepewności

**Rektyfikacja wydawnictwa…** (przycisk w oknie wydawnictwa) tworzy jedną mozaikę bez szczelin:

1. **Zszycie**: *Węzły siatki* (wspólne narożniki uśrednione do węzłów).
2. **Korekcja**: *Wygładzony TPS*, wygładzanie *auto*.
3. **Zakładki**: ustaw **priorytet** arkuszy (u góry najważniejszy) i suwak **przycinanie ↔ blendowanie**.
4. **Wynik**: porównaj RMSE przed i po korekcji oraz walidację krzyżową.
5. Do badań zaznacz **Zapisz mapę niepewności położenia (σ, GeoTIFF)**. Powstanie `<nazwa>_sigma.tif` – średni błąd położenia każdego miejsca mozaiki w metrach (warstwa ukryta w grupie rektyfikacji).

![Rektyfikacja wydawnictwa z opcją mapy niepewności](pubrect_uncertainty.png)

![Mapa niepewności położenia σ mozaiki mapy Brodowskiego](uncertainty_main.png)

Ciemne plamy na mapie niepewności (narożniki skrajnych arkuszy, obszary bez punktów) wskazują, gdzie dołożyć punkty. W analizach – np. zmian użytkowania z arkuszy katastru – mapa σ pozwala ważyć wnioski według wiarygodności położenia. To narzędzie badawcze, a nie warstwa do publikacji dla szerokiego odbiorcy.

---

## 8. Seria czasowa – mapy z różnych lat

Gdy w bibliotece jest kilka map tego samego obszaru, wybierz zestaw i kliknij **Seria czasowa…** (zakładka *Biblioteka*). Wydawnictwo wieloarkuszowe jest w serii jednym elementem, a wszystkie mapy wyrównuje się tym samym modelem, więc ich statystyki są porównywalne.

![Seria czasowa zestawu „TKKP”: mapy według roku – σ₀, RMSE, skala, obrót](series_maps.png)

1. **Mapy** – σ₀, RMSE, skala i obrót według roku. Na wykresie *Dokładność map w czasie* widać postęp kartografii: skok dokładności zwykle wyznacza nowy pomiar.

   ![Dokładność map w czasie](chart_dokladnosc.png)

2. **Podobieństwo reszt** – dla każdej pary map korelacja błędów we wspólnych punktach. **r ≥ 0,5 i p < 0,05** – późniejsza mapa kopiuje treść wcześniejszej razem z jej błędami. Jeśli podobne są **wszystkie** pary, podejrzany jest raczej punkt w bibliotece niż kopiowanie.

   ![Podobieństwo błędów między mapami](chart_podobienstwo.png)

3. **Porównaj pola korekcji** – mocniejszy test kopiowania: porównuje gładkie pola zniekształceń map we wspólnym obszarze.
4. **Punkty podejrzane** – błąd > 1,5 × RMSE na ≥ 3 mapach w zgodnym kierunku. Popraw współrzędne w bibliotece, zanim wyciągniesz wnioski.
5. **Warstwa wektorów błędów** i **warstwa trajektorii** – na mapie głównej: jak kolejne mapy umieszczają te same miejscowości.

   ![Wektory błędów położenia czterech map na mapie współczesnej](series_vectors_main.jpg)

6. **Rektyfikacja serii…** – wszystkie mapy serii jedną metodą, w grupie warstw według lat.
7. **Eksport** – raport PDF lub HTML z wykresami, wykresy SVG/PNG i dane CSV/JSON.

---

**Kolejność pracy w skrócie**

| Krok | Gdzie | Po co |
|---|---|---|
| biblioteka i zestaw | *Biblioteka* | te same punkty na wszystkich mapach |
| arkusz po arkuszu (ramka, punkty, kontrola) | *GCP*, *Analiza* – jak w [Tutorialu 1](tutorial_arkusz.md) | dane wejściowe |
| macierz pokrycia | *Biblioteka* | czego brakuje, co podejrzane |
| wydawnictwo: arkusze, zakładki, skorowidz | okno wydawnictwa | zgodność arkuszy |
| wyrównanie blokowe, siatka, *Bez zszycia* | karta *Wyrównanie blokowe* | jedna konstrukcja, szczeliny, kompilacja |
| odwzorowanie serii, środki | *Odwzorowanie serii…* | odwzorowanie całego wydawnictwa |
| rektyfikacja wydawnictwa (+ σ) | *Rektyfikacja wydawnictwa…* | mozaika i mapa niepewności |
| seria czasowa | *Seria czasowa…* | dokładność w czasie, kopiowanie |
