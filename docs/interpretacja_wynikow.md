# Jak czytać wyniki QMapAnalyst

Ta strona opisuje **wyłącznie wyniki**: co oznacza każdy parametr raportu, tabeli i okna, jakich wartości się spodziewać i jak je interpretować. Gdzie co kliknąć – w [instrukcji obsługi](manual_qmapanalyst.md).

Progi podane niżej są wbudowane we wtyczkę (kolory w tabelach, ostrzeżenia, werdykty). Pozostałe liczby to wartości typowe z map XVI–XIX w. Traktuj je jako orientację, nie jako normę.

**Zasada ogólna.** Dokładność mapy dawnej to jej cecha historyczna, a nie wada do „naprawienia”. Raport analizy mówi, jak mapa została zrobiona (skala, podkłady, kompilacja, odwzorowanie). Rektyfikacja tylko dopasowuje raster do mapy współczesnej i nie poprawia tej oceny.

**Spis treści**

1. [Tabela punktów GCP](#1-tabela-punktów-gcp)
2. [Raport analizy: dokładność dopasowania](#2-raport-analizy-dokładność-dopasowania)
3. [Parametry transformacji i skala](#3-parametry-transformacji-i-skala)
4. [Porównanie modeli transformacji](#4-porównanie-modeli-transformacji)
5. [Zniekształcenia lokalne (TPS)](#5-zniekształcenia-lokalne-tps)
6. [Autokorelacja reszt (Moran I)](#6-autokorelacja-reszt-moran-i)
7. [Wariogram reszt](#7-wariogram-reszt)
8. [Rekonstrukcja kompilacji](#8-rekonstrukcja-kompilacji)
9. [Ranking odwzorowań](#9-ranking-odwzorowań)
10. [Test hipotezy i hipotezy środka](#10-test-hipotezy-i-hipotezy-środka-odwzorowania)
11. [Kształt siatki narysowanej na mapie](#11-kształt-siatki-narysowanej-na-mapie)
12. [Seria czasowa map](#12-seria-czasowa-map)
13. [Wydawnictwo wieloarkuszowe](#13-wydawnictwo-wieloarkuszowe)
14. [Wyrównanie blokowe](#14-wyrównanie-blokowe)
15. [Odwzorowanie serii](#15-odwzorowanie-serii-wydawnictwa)
16. [Rektyfikacja](#16-rektyfikacja-jednej-mapy-i-wydawnictwa)
17. [Mapa niepewności położenia σ](#17-mapa-niepewności-położenia-σ)
18. [Ściągawka](#18-ściągawka-progi-w-jednym-miejscu)

---

## 1. Tabela punktów GCP

| Kolumna | Znaczenie | Jak czytać |
|---|---|---|
| **Błąd** | odległość punktu przeliczonego transformacją od jego położenia referencyjnego (m) | Porównuj z RMSE mapy. Czerwony – największy lub odstający. |
| **LOO** | błąd „z pominięciem”: jak daleko chybia punkt, gdy transformację wyznaczono bez niego | Zwykle 10–30% większy od *Błędu*. **LOO wyraźnie większe od Błędu** oznacza, że punkt sam ściąga transformację do siebie (punkt na skraju albo w odosobnieniu). |
| **w** | reszta standaryzowana (test Baardy): reszta podzielona przez jej odchylenie standardowe | Przy poprawnych danych \|w\| < 2 dla prawie wszystkich punktów. **\|w\| > 3,29** (α = 0,001) to punkt podejrzany o pomyłkę identyfikacji. Sprawdź go, a jeśli to pomyłka – wyłącz albo popraw. |

Punkt odstający **nie zawsze jest błędem**. Może to być miejscowość przeniesiona, przemianowana albo narysowana z innego źródła. Jeśli kilka odstających punktów leży obok siebie, zajrzyj do [rekonstrukcji kompilacji](#8-rekonstrukcja-kompilacji).

---

## 2. Raport analizy: dokładność dopasowania

| Parametr | Znaczenie | Interpretacja |
|---|---|---|
| **Liczba obserwacji nadliczbowych r** | 2·(liczba punktów) − liczba parametrów modelu | r < 10 – statystyki (σ₀, test Baardy, Moran) są niepewne. Przy r ≥ 20 można im ufać. |
| **σ₀ (błąd średni jednostkowy)** | błąd jednej współrzędnej po wyrównaniu, z uwzględnieniem liczby parametrów | Główna miara dokładności mapy. Typowo: kataster 1:2880 – 1–5 m, mapy topograficzne 1:25 000–1:50 000 z XIX w. – 20–150 m, mapy wojskowe XVIII w. 1:50 000–1:100 000 – 150–800 m, mapy regionalne XVI–XVIII w. – 1–10 km. |
| **m_p = σ₀·√2** | średni błąd położenia punktu (promieniowy) | O tyle średnio „chybia” obiekt na mapie. |
| **RMSE całkowity / X / Y** | pierwiastek ze średniego kwadratu reszt | Nieco mniejszy od m_p (nie uwzględnia liczby parametrów). Duża różnica RMSE X ≠ RMSE Y oznacza, że jedna oś jest gorzej narysowana albo papier skurczył się nierównomiernie. |
| **Błąd średni / mediana / odch. std.** | statystyki długości reszt | **Średnia ≫ mediana** – kilka dużych błędów zawyża wynik (punkty odstające). |
| **CE90 / CE95** | 90. i 95. percentyl długości reszt | „90% obiektów leży nie dalej niż …”. Dobra miara dla odbiorcy nietechnicznego. |
| **RMSE walidacji krzyżowej (LOO)** | RMSE błędów LOO | Zwykle 1,1–1,3 × RMSE. Ponad 1,5 × RMSE to model przeuczony (za dużo parametrów) albo pojedyncze punkty o dużym wpływie. |
| **σ₀ / RMSE na papierze [mm]** | błąd przeliczony na milimetry arkusza (ze skali i DPI) | **≤ 0,5 mm** – wysoka dokładność graficzna (granica dokładności rysunku), **0,5–1,5 mm** – umiarkowana, **> 1,5 mm** – niska: mapa kompilowana lub szkicowa, a nie pomiar. |

---

## 3. Parametry transformacji i skala

| Parametr | Interpretacja |
|---|---|
| **Skala X / Y**, **Stosunek skal X/Y** | Stosunek bliski 1,000 – papier jednorodny. Odchylenie o 0,5–2% to typowy **skurcz papieru** (mocniejszy w poprzek włókien). Powyżej ~3% – inna skala w osiach już w rysunku (np. odwzorowanie albo konstrukcja siatki). |
| **Kąt obrotu arkusza** | Obrót rysunku względem północy siatki odniesienia. Mapy orientowane magnetycznie są obrócone o deklinację z epoki (w Europie Środkowej XVIII–XIX w. ok. 10–18° na zachód). Kilka dziesiątych stopnia to zwykle tylko ułożenie skanu. |
| **Skos osi (shear)** | Odchylenie osi od prostopadłości. \|skos\| < 0,5° – pomijalny. Wyraźny skos oznacza zniekształcenie skanu albo odbitki, ewentualnie mapę zbiorczą z arkuszy. |
| **Szacowana skala mianowana** | 1 : M dla 150/300/600 DPI i wybranej rozdzielczości, z niepewnością. Porównaj z podziałką mapy. Różnica o więcej niż kilka procent to inna rozdzielczość skanu albo skala deklarowana różna od faktycznej (częste w XVI–XVIII w.). |

---

## 4. Porównanie modeli transformacji

Tabela Helmert / afiniczna / wielomianowa: σ₀, RMSE, LOO, **ΔAICc**.

* **ΔAICc** – różnica kryterium informacyjnego Akaike (z poprawką dla małych prób) względem najlepszego modelu. AICc karze za liczbę parametrów.
  * **< 2** – modele równorzędne, wybierz prostszy;
  * **2–10** – model słabiej wspierany;
  * **> 10** – model wyraźnie gorszy.
* **Afiniczna wyraźnie lepsza od Helmerta** – papier skurczył się nierównomiernie albo osie mają różną skalę.
* **Wielomianowa wyraźnie lepsza** – mapa ma łagodne zniekształcenia nieliniowe (odwzorowanie, kompilacja). Zajrzyj do zakładki *Odwzorowanie* i do rekonstrukcji kompilacji.
* **Niższy LOO** oznacza lepszą predykcję między punktami. Gdy wielomian ma niższe RMSE, ale wyższe LOO, jest przeuczony.

---

## 5. Zniekształcenia lokalne (TPS)

Liczone z gładkiego modelu TPS wewnątrz otoczki punktów (poza nią to ekstrapolacja).

| Parametr | Interpretacja |
|---|---|
| **Skala lokalna (p05–p95)** | Zakres skali w różnych częściach mapy. Na mapie pomiarowej rozrzut wynosi kilka procent, na kompilacji – 20–50% i więcej. |
| **Zmienność skali (p95/p05)** | 1,0–1,1 – jednorodna, 1,1–1,3 – umiarkowana, > 1,3 – mapa zestawiona z części o różnej skali albo bardzo szkicowa. |
| **Zakres rotacji lokalnej** | Kilka stopni to norma. Kilkanaście–kilkadziesiąt stopni pokazuje fragmenty mapy obrócone względem siebie (kompilacja, odręczny szkic). |
| **Zniekształcenie kątowe 2ω** | Maksymalne zniekształcenie kąta z elipsy Tissota. < 2° – kąty zachowane (wiernokątność), 2–10° – umiarkowane, > 20° – silne lokalne deformacje. |
| **Anizotropia skali a/b** | Stosunek osi elipsy Tissota. 1,00–1,05 – izotropowa, > 1,2 – lokalnie wyraźnie rozciągnięta w jednym kierunku. |

Izolinie skali, rotacji i 2ω (zakładka *Warstwy*) pokazują, **gdzie** te zniekształcenia występują.

---

## 6. Autokorelacja reszt (Moran I)

Osobno dla składowych reszt vX, vY i ich długości |v|, z testem permutacyjnym.

* **I** – współczynnik Morana. Wartość bliska **E** (wartość oczekiwana przy braku autokorelacji, −1/(n−1)) oznacza losowe reszty. **I > E przy p < 0,05** – sąsiednie punkty mają podobne reszty, czyli błąd jest **systematyczny** (np. arkusze, źródła, deformacja papieru), a nie losowy.
* Typowe wartości przy systematycznym błędzie: I = 0,2–0,6.
* Istotna autokorelacja to sygnał, by spojrzeć na [wariogram](#7-wariogram-reszt) i [rekonstrukcję kompilacji](#8-rekonstrukcja-kompilacji) – one mówią, jaki jest zasięg i struktura tego błędu.

---

## 7. Wariogram reszt

Wariogram opisuje, jak różnica reszt rośnie z odległością między punktami. Model wykładniczy: samorodek c₀, próg c₀ + c₁, zasięg.

![Raport analizy: wariogram reszt](analysis_variogram.png)

| Parametr | Znaczenie | Interpretacja |
|---|---|---|
| **Efekt samorodka c₀** | błąd losowy (niezależny punkt od punktu); podany jako odchylenie na składową | Błąd rysunku i identyfikacji, którego **żadna korekcja nie usunie**. |
| **Próg c₀ + c₁** | całkowita zmienność reszt (odchylenie na składową) | Zbliżony do σ₀. |
| **Udział samorodka** c₀ / (c₀ + c₁) | jaka część błędu jest losowa | Patrz werdykt niżej. |
| **Zasięg praktyczny** | odległość, na której reszty przestają być skorelowane (95% progu) | Typowy rozmiar „płatów” błędu systematycznego: arkusza, obszaru kompilacji, fragmentu triangulacji. |
| **Mediana odległości do najbliższego punktu** | gęstość punktów (nn) | Zasięg krótszy od nn jest niewykrywalny przy tej gęstości punktów. |

**Werdykt wtyczki:**

* **udział samorodka ≥ 75% albo zasięg ≤ nn** – *błąd głównie losowy*. Korekcja lokalna (TPS) niewiele da.
* **udział ≤ 40% i zasięg ≥ 2·nn** – *błąd głównie systematyczny, skorelowany przestrzennie*. Korekcja lokalna znacząco poprawi rektyfikację, a mapa ma strukturę (części, źródła) wartą zbadania.
* pomiędzy – *błąd częściowo losowy, częściowo skorelowany*.

W wyrównaniu blokowym ta sama ocena dotyczy reszt wszystkich arkuszy razem.

---

## 8. Rekonstrukcja kompilacji

Mapy dawne często zestawiano z kilku źródeł: starszych map, szkiców, pomiarów. Każde źródło ma własną skalę i orientację. Wtyczka dzieli punkty na sąsiadujące **obszary o jednolitej geometrii** (każdy z własną transformacją podobieństwa) i sprawdza kryterium BIC, czy podział jest uzasadniony.

![Raport analizy: rekonstrukcja kompilacji – dwa obszary na arkuszu Zannoniego](analysis_compilation.png)

| Parametr | Znaczenie | Interpretacja |
|---|---|---|
| **Liczba obszarów** | ile części o różnej geometrii znaleziono | 1 – mapa jednorodna. |
| **Szum (z dopasowań lokalnych)** | błąd losowy oszacowany z małych lokalnych dopasowań | Poziom, poniżej którego różnic nie da się wykryć. |
| **RMSE jednej transformacji** | RMSE modelu podobieństwa dla całej mapy | Porównaj z szumem. RMSE wyraźnie większe od szumu oznacza, że mapa nie jest jedną całością. |
| **Rozrzut skali / obrotu obszarów** | różnica skali (%) i obrotu (°) między obszarami | Patrz werdykt niżej. |
| **Przewaga podziału (BIC)** | o ile kryterium BIC jest lepsze przy podziale niż dla jednego obszaru | < 10 – słaby dowód, ≥ 10 – mocny. |
| **Tabela obszarów** | punkty, skala i obrót obszaru względem transformacji całej mapy, RMSE obszaru | Obszar o skali +5% i obrocie 2° najpewniej skopiowano z innej mapy. |

**Werdykt:**

* **Jednorodna geometria** – jeden obszar.
* **Podział słabo uzasadniony** (BIC < 10) – różnice mogą wynikać z rozkładu punktów, nie z kompilacji.
* **Różnice w granicach deformacji papieru** – rozrzut skali < 1,5% i obrotu < 0,75°. To skurcz papieru i skanu, a nie różne źródła.
* **Obszary różnią się wyraźnie skalą lub obrotem** – mapa prawdopodobnie zestawiona z różnych źródeł albo zdjęć. Szare punkty, które nie pasują do żadnego obszaru, to pomyłki identyfikacji albo obiekty z jeszcze innego źródła.

**Wydawnictwo wieloarkuszowe** ([wyrównanie blokowe](#14-wyrównanie-blokowe)): każdy arkusz jest najpierw wpasowany w swoje pole siatki (usunięty skurcz papieru), a dopiero potem dzielony na obszary. Obszar obejmujący kilka arkuszy oznacza wspólny podkład. Granica obszaru wewnątrz arkusza to szew kompilacji.

---

## 9. Ranking odwzorowań

| Kolumna / pole | Znaczenie | Interpretacja |
|---|---|---|
| **σ₀ [px]** (seria: [m]) | błąd dopasowania odwzorowania do pikseli skanu | Różnice σ₀ między kandydatami są zwykle małe (kilka %). Gdy wszystkie różnią się o mniej niż 10%, dane nie rozróżniają odwzorowań – wtyczka to zgłasza. |
| **ΔAICc** | jak w p. 4 | **< 2** – kandydaci równorzędni, **≥ 10** – odrzucony. |
| **Waga Akaike** | względne prawdopodobieństwo kandydata w zbiorze (suma 100%) | > 50% i jedyny z ΔAICc < 2 – wynik rozstrzygający. |
| **Bootstrap** | odsetek losowań punktów ze zwracaniem, w których kandydat wygrał | **≥ 50%** – zwycięstwo stabilne. Gdy wygrana w bootstrapie rozkłada się na kilku kandydatów (każdy ≥ 10%), wynik zależy od pojedynczych punktów. „–” – kandydat nie brał udziału (ΔAICc za duże). |
| **Skala** | skala główna mapy w tym odwzorowaniu | |
| **Parametry λ₀, φ₀, φ₁, φ₂ ± błąd** | dopasowane parametry z błędem średnim | **Błąd > 10°** – parametr niewyznaczalny w tym zasięgu (nie wpływa na geometrię). |
| **Przedział ufności 95% (profil)** | z profilu wiarygodności, czyli przez ponowne dopasowanie przy ustalonym parametrze | Uczciwszy od ±błąd przy nieliniowości. **Gwiazdka \*** – przedział sięga granicy dziedziny (np. φ₂ = 85°), więc parametr jest **nieograniczony z tej strony**. |
| **Bootstrap 95%** | percentylowy przedział parametru z losowań | Porównaj z profilem. Wyraźnie szerszy oznacza wpływ pojedynczych punktów. |
| **Inne lokalne minima** | inne zestawy parametrów prawie równie dobre (ΔAICc < 2) | Parametry **niejednoznaczne** – dane dopuszczają kilka różnych rozwiązań. |
| **λ₀ od Ferro / Paryża / Pułkowa / Warszawy** | południk osiowy w historycznych układach długości | Okrągła wartość (np. 38°30′ od Ferro) to mocna wskazówka historyczna. |

**Kiedy wynik jest wiarygodny:**

* zasięg punktów **> 2–3°** i **> 15 punktów**. Przy zasięgu < 2° wszystkie odwzorowania dają praktycznie tę samą geometrię;
* najlepszy kandydat jest jedynym z ΔAICc < 2, ma wagę ≥ 50% i bootstrap ≥ 50%;
* parametry nie leżą na granicy dziedziny (bez \*) i mają błąd < 10°.

**Typowe pułapki:**

* **Parametry na granicy** (φ₂ = 85°, φ₁ ujemne, λ₀ daleko poza mapą) oznaczają rozwiązanie zdegenerowane. Odwzorowanie „wygrywa”, bo ma dużo swobody, a nie dlatego, że jest prawdziwe.
* **Anizotropia skali** (ostrzeżenie o skurczu papieru): w trybie Helmerta odwzorowania zmieniające proporcje siatki wygrywają pozornie – użyj dopasowania afinicznego.
* **Punkty o dużych resztach** (> 3·σ₀) silnie przesuwają parametry. Sprawdź je przed wnioskami.
* Ranking **nie przesądza** o odwzorowaniu. Proste odwzorowania bez parametrów wygrywają, gdy dane nie wnoszą informacji. Rozstrzyga siatka narysowana na mapie i wiedza historyczna.

---

## 10. Test hipotezy i hipotezy środka odwzorowania

**Test hipotezy** (parametry znane z literatury, niedopasowywane):

* **ΔAICc hipoteza − swobodne dopasowanie** tego samego odwzorowania:
  * **< 2** – hipoteza zgodna z danymi,
  * **2–10** – słabiej wspierana (sprawdź parametry i punkty odstające),
  * **≥ 10** – odrzucona.
* Wartość **ujemna** oznacza, że hipoteza jest lepsza od swobodnego dopasowania, bo ma mniej parametrów przy podobnym dopasowaniu. To najlepszy możliwy wynik.

**Hipotezy środka** (*Sprawdź historyczne środki (obserwatoria)*): dla każdego historycznego obserwatorium albo punktu początkowego (Paryż, Greenwich, Ferro, Wiedeń, Pułkowo, Warszawa, Kraków, Królewiec, Wilno, Lwów, Budapeszt, Rauenberg, Sucha Góra…) wtyczka testuje odwzorowania z λ₀ i φ₀ (φ₁) ustalonymi na ten punkt. Tabela ma jeden wiersz na środek, z najlepiej pasującym odwzorowaniem.

![Hipotezy środka odwzorowania dla arkusza Zannoniego](projection_centres.png)

| Kolumna | Interpretacja |
|---|---|
| **σ₀** | dopasowanie przy ustalonym środku |
| **ΔAICc** | względem najlepszego kandydata rankingu; < 2 – zgodny z danymi |
| **Δ wzgl. swobodnego** | ΔAICc względem swobodnego dopasowania tego samego odwzorowania; **< 0** – środek lepszy niż dopasowanie parametrów |

**Werdykt:**

* **zgodna hipoteza środka** – jeden środek ma ΔAICc < 2 i Δ wzgl. swobodnego < 0, a następny środek jest gorszy o co najmniej 2. Wtyczka wpisuje go do testu hipotezy;
* **dane nie rozróżniają środków** – kilka obserwatoriów pasuje równie dobrze. Typowe dla pojedynczego arkusza – rozstrzyga wiedza historyczna;
* **żaden środek nie wyjaśnia danych lepiej niż swobodne dopasowanie** – mapa nie była konstruowana od żadnego z tych punktów (albo zasięg jest za mały).

---

## 11. Kształt siatki narysowanej na mapie

Analiza linii siatki geograficznej obrysowanych na skanie. Każda linia jest testowana testem χ² (poziom 0,999): prosta czy łuk okręgu, wspólny kierunek, wspólny wierzchołek, wspólny środek łuków.

![Analiza kształtu siatki: trzy południki i dwa równoleżniki, klasa walcowa](graticule_shape.png)

| Pole | Interpretacja |
|---|---|
| **Klasa odwzorowania** | **walcowe** – południki i równoleżniki proste i prostopadłe; **trapezowe** – proste południki zbieżne, proste równoleżniki; **pseudowalcowe** – proste równoległe równoleżniki, zakrzywione południki; **stożkowe** – proste zbieżne południki, równoleżniki to współśrodkowe łuki o środku w punkcie zbieżności; **Bonne'a** – równoleżniki to współśrodkowe łuki, południki zakrzywione; **wielostożkowe lub poprzeczne** – równoleżniki to łuki niewspółśrodkowe. |
| **Równoleżniki / Południki** | ile linii, jakiego kształtu („zakrzywionych k z n testowalnych”). Linia krótka albo z 2–3 punktów nie jest testowalna. |
| **Dokładność rysunku linii σ** | rozrzut punktów obrysu wokół dopasowanej prostej lub łuku [px]. 1–3 px – staranny obrys. Duże σ osłabia testy (łuk nie odróżni się od prostej). |
| **Obrót siatki względem skanu** | Kąt, o jaki siatka jest obrócona względem osi skanu (ułożenie arkusza albo orientacja mapy). |
| **Stała stożka n** | 0 < n < 1. n = sin φ₀ dla stożka stycznego, więc z n wynika równoleżnik styczności. n bliskie 1 – blisko azymutalnego, n bliskie 0 – blisko walcowego. |
| **Równoleżnik styczności / φ₁, φ₂** | z promieni łuków i kątów między południkami – wymaga wpisania wartości linii (w stopniach). |
| **Odstępy równoleżników** | Dla stożkowych: *równe* – równoodległościowe wzdłuż południków (De l'Isle, Bonne), *nierówne* – stożek wiernokątny lub równopolowy. Dla walcowych: *równe* – walcowe równoodległościowe, *rosnące ku biegunom* – Mercator, *malejące ku biegunom* – walcowe równopolowe. |
| **Stosunek boków oczka (Δx/Δy)** | Dla walcowych: cos φ₁ – równoleżnik standardowy. Plate carrée ma 1. |
| **Odwzorowania zgodne z kształtem** | lista kandydatów z katalogu zgodnych z klasą. *Użyj jako hipotezy* przenosi parametry do testu hipotezy. |

Kształt siatki to **dowód niezależny od punktów GCP** – odporny na błędy rysunku treści mapy. Jeśli klasa z siatki zgadza się z rankingiem, wynik jest mocny. Jeśli się nie zgadza, rozstrzyga siatka.

---

## 12. Seria czasowa map

| Wynik | Interpretacja |
|---|---|
| **σ₀, RMSE, skala, obrót** kolejnych map | Postęp kartografii w czasie. Skok dokładności zwykle wyznacza nowy pomiar, a nie kopię. |
| **Podobieństwo błędów r, p** (macierz) | Korelacja reszt we wspólnych punktach z testem permutacyjnym. **r ≥ 0,5 i p < 0,05** (oznaczone \*) – mapy dzielą błędy, czyli **jedna kopiuje drugą** albo obie mają wspólne źródło. Ujemne r – błędy przeciwne (rzadkie, zwykle przypadek). |
| **r pól korekcji, p** | Korelacja wygładzonych pól korekcji we wspólnym obszarze z testem losowego obrotu. Ocena jak wyżej. To mocniejszy test kopiowania niż korelacja w punktach, bo nie daje fałszywych wyników dla gładkich pól. |
| **Mantel, korelacja dylatacji i obrotu** | Uzupełniają r pól. Zgodne dylatacje oznaczają tę samą lokalną skalę, czyli wspólny podkład. |
| **Punkty podejrzane** | Błąd > 1,5 × RMSE mapy na ≥ 3 mapach w zgodnym kierunku. To raczej **błąd współrzędnych w bibliotece** (albo przeniesiony obiekt) niż błąd map. |

---

## 13. Wydawnictwo wieloarkuszowe

| Wynik | Interpretacja |
|---|---|
| **Rozrzut skali** (% średniej) | Arkusze tej samej mapy powinny mieć skalę zgodną w granicach kilku procent. Większy rozrzut to arkusz spoza cięcia (inna skala lub wydanie), inny DPI skanu albo różny skurcz papieru. |
| **Obrót** | Rozrzut do ~1° to skany. Większy – arkusz rysowany w innej orientacji lub montowany. |
| **RMSE arkuszy** | Arkusze o RMSE kilkukrotnie większym od pozostałych – gorszy podkład lub rytownik, a przy pojedynczych arkuszach także mało punktów. |
| **Zakładki: rozbieżność** | Ten sam punkt na dwóch arkuszach. Rozbieżność rzędu RMSE – normalna. Wielokrotnie większa – pomyłka identyfikacji na jednym z arkuszy albo arkusze niezgodne na styku. |

---

## 14. Wyrównanie blokowe

![Wyrównanie blokowe: tabela arkuszy, wykres zszycia, podsumowanie z wariogramem i kompilacją](block_compilation.png)

| Wynik | Interpretacja |
|---|---|
| **σ₀, RMSE punktów, liczba nadwyżkowa** | Jak w p. 2, dla wszystkich arkuszy razem. |
| **σ₀ / RMSE arkusza** | Arkusze wyraźnie gorsze od średniej – patrz p. 13. |
| **Przesunięcie wzgl. sąsiadów [m]** | Średnie przesunięcie punktów arkusza względem położenia przewidzianego z pozostałych arkuszy. Wartości rzędu RMSE są normalne. Wartość kilkukrotnie większa oznacza, że arkusz jest przesunięty jako całość. |
| **Odstający** (czerwony wiersz) | Arkusz istotnie przesunięty – inny podkład, błąd montażu albo arkusz z innego wydania. |
| **Szczeliny na stykach** (średnio / maks.) | Rozjazd wspólnych narożników ramek. Przy suwaku „zszyte” – kilka do kilkunastu metrów. Duże przy pełnym zszyciu oznacza, że model arkusza nie przeprowadzi ramki (wybierz biliniowy) albo układ siatki jest błędny. |
| **Podejrzanie odległe zszyte narożniki** | Para arkuszy, które nie powinny się stykać – błędna kolumna *Siatka* albo arkusz spoza cięcia (zaznacz *Bez zszycia*). |
| **Arkusze liczone afinicznie** | Za mało albo źle rozmieszczone punkty, albo ramka w modelu biliniowym wywijała się lub była rozciągnięta ekstrapolacją. Wtyczka przechodzi wtedy na afiniczną. |
| **Wykres zszycia** | RMSE wobec średniej szczeliny dla pozycji suwaka. **Płaska krzywa** – szczeliny znikają tanio, więc arkusze to jedna konstrukcja (wspólna siatka). **Stroma** – zszycie kosztuje, więc każdy arkusz ma własne zniekształcenia. |
| **Wariogram reszt** | Jak w p. 7. |
| **Kompilacja (układ ramek)** | Liczba obszarów, rozrzut skali i obrotu, werdykt (p. 8). *Arkusze w tym samym polu siatki* – popraw kolumnę *Siatka*, bo błędne położenie arkusza udaje odrębny obszar kompilacji. |

![Obszary kompilacji wydawnictwa na mapie współczesnej](regions_main.png)

---

## 15. Odwzorowanie serii (wydawnictwa)

Jedna siatka odwzorowania dla wszystkich arkuszy. Każdy arkusz ma własną transformację (skan, skurcz papieru), a sąsiednie arkusze wiążą wspólne narożniki ramek i punkty wiążące. Wyniki czyta się jak ranking (p. 9), ale σ₀ i RMSE są w metrach terenu, a zasięg całego wydawnictwa (często 3–8°) daje dużo lepszą rozdzielczość niż pojedynczy arkusz.

![Odwzorowanie serii: ranking z bootstrapem i szczegóły najlepszego kandydata](series_projection.png)

* **Bootstrap** losuje arkusze (warunkowo – arkusz bez zszycia z kilkoma punktami nie traci wyznaczalności), więc mierzy, czy wynik nie zależy od pojedynczego arkusza.
* Zwycięzca z **parametrami na granicy dziedziny** (np. trapezowe z φ₂ = 85°) to rozwiązanie zdegenerowane. Wynik należy wtedy uznać za nierozstrzygnięty, nawet przy wysokiej wadze.
* **Hipotezy środka** – jak w p. 10. Przy serii tabela jest zwykle bardziej rozstrzygająca niż dla arkusza.

![Hipotezy środka dla serii](series_centres.png)

---

## 16. Rektyfikacja (jednej mapy i wydawnictwa)

| Wynik | Interpretacja |
|---|---|
| **RMSE modelu globalnego → po korekcji** | Ile pole korekcji (TPS) usunęło z reszt. Spadek o 50–80% przy błędzie systematycznym jest typowy. Po korekcji RMSE bliskie zera przy TPS interpolującym niczego nie dowodzi. |
| **Walidacja krzyżowa** | Błąd w miejscu pominiętego punktu – **miara jakości rastra między punktami**. Bliska RMSE po korekcji – pole jest wiarygodne. Bliska RMSE globalnego – pole poprawia tylko punkty, a nie obszar między nimi (błąd losowy, patrz wariogram). |
| **Fałdy** | Miejsca, gdzie odwzorowanie zmienia orientację (raster „zawija się”). Zwiększ wygładzanie albo usuń punkt odstający. |
| **Arkusze liczone afinicznie** (wydawnictwo) | Jak w p. 14. |

---

## 17. Mapa niepewności położenia σ

Raster `<nazwa>_sigma.tif` z rektyfikacji wydawnictwa: średni błąd położenia punktu mozaiki (promieniowy, w metrach).

![Mapa niepewności położenia σ mozaiki wydawnictwa](uncertainty_main.png)

σ_r² = σ²_param + 2·(c₀ + σ²_krig), gdzie:

* **σ²_param** – niepewność transformacji arkusza z wyrównania blokowego. Rośnie w arkuszach słabo wyznaczonych i przy ekstrapolacji poza punkty;
* **c₀** – samorodek wariogramu, czyli błąd losowy rysunku, nieusuwalny;
* **σ²_krig** – niepewność interpolacji pola korekcji: mała przy punktach, rośnie do progu c₁ z dala od nich.

| Statystyka | Interpretacja |
|---|---|
| **Mediana** (komunikat po rektyfikacji) | Typowa niepewność położenia na mozaice; nie mniejsza niż ~√2·c₀. |
| **p95** („95% obszaru poniżej”) | 95% powierzchni ma niepewność nie większą. Jasne plamy (wysokie σ) to obszary bez punktów, narożniki skrajnych arkuszy i arkusze z małą liczbą punktów – tam zbierz dodatkowe GCP. |
| **Która składowa dominuje** | Odczytasz ją z rozkładu wartości. Cały arkusz jaśniejszy od sąsiadów – σ_param, więc dodaj punkty w tym arkuszu. Plamy z dala od punktów – σ_krig, więc zagęść punkty. Wyrównane tło nawet przy punktach – c₀; tego nie poprawisz, bo to dokładność samej mapy. |

Mapa niepewności jest narzędziem **badawczym** (np. do analiz zmian użytkowania z katastru): pozwala ważyć wnioski według wiarygodności położenia. Nie jest przeznaczona do publikacji dla szerokiego odbiorcy.

---

## 18. Ściągawka: progi w jednym miejscu

| Wielkość | Próg | Znaczenie |
|---|---|---|
| \|w\| (Baarda) | > 3,29 | punkt odstający (α = 0,001) |
| σ₀ na papierze | ≤ 0,5 / ≤ 1,5 / > 1,5 mm | wysoka / umiarkowana / niska dokładność graficzna |
| ΔAICc | < 2 / 2–10 / > 10 | równorzędne / słabiej wspierane / odrzucone |
| Waga Akaike | ≥ 50% | wynik rozstrzygający (z jedynym ΔAICc < 2) |
| Bootstrap | ≥ 50% | zwycięstwo stabilne |
| Błąd parametru odwzorowania | > 10° | niewyznaczalny |
| Zasięg punktów | > 2–3°, > 15 punktów | warunek rozróżniania odwzorowań |
| Różnica σ₀ kandydatów | < 10% | dane nie rozróżniają odwzorowań |
| Moran I | p < 0,05 i I > E | błąd systematyczny |
| Udział samorodka | ≥ 75% / ≤ 40% (zasięg ≥ 2·nn) | błąd losowy / systematyczny |
| Kompilacja: BIC | < 10 | podział słabo uzasadniony |
| Kompilacja: rozrzut | < 1,5% skali i < 0,75° obrotu | deformacja papieru, nie różne źródła |
| Środek odwzorowania | ΔAICc < 2, Δ wzgl. swobodnego < 0, przewaga ≥ 2 | zgodna hipoteza środka |
| Podobieństwo błędów | r ≥ 0,5 i p < 0,05 | kopiowanie / wspólne źródło |
| Punkt podejrzany w serii | > 1,5 × RMSE na ≥ 3 mapach | błąd współrzędnych w bibliotece |
| Siatka: test kształtu | χ², poziom 0,999 | prosta / łuk, wspólny wierzchołek |
