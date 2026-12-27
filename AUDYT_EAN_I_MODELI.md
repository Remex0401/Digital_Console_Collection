# GameVault — audyt skanera EAN/UPC i wyszukiwania produktów

Audyt ukończony 27 grudnia 2026 · wersja `ab64c0f` · stan przed proponowanymi zmianami

**Wymaganie podstawowe.** Po odczycie GameVault ma od razu pokazać cyfry. Jeśli sprawdzona baza nie zwróci produktu, użytkownik powinien zobaczyć komunikat z numerem i zakresem wyszukiwania, a następnie móc wybrać grę po nazwie bez ponownego skanowania.

> **Odczytano EAN 5035224064908.** Nie znaleziono tego kodu w sprawdzonych bazach. Wyszukaj grę po nazwie lub dodaj ją ręcznie.

Komunikat dotyczy zakończonego wyszukiwania. Aplikacja zachowuje kod w formularzu. Gdy sprawdzono tylko własny katalog, komunikat brzmi „Odczytano EAN 5035224064908. Nie znaleziono tego kodu w Twoim katalogu”. Obok pojawiają się przyciski **Sprawdź online**, **Szukaj po nazwie** i **Popraw kod**.

## 1. Co sprawdzono

Powtórzyłem lokalny odczyt przez `retail_barcodes` na 58 oryginałach i porównałem zbiory wyników dla każdego zdjęcia z zapisanym audytem. Wszystkie zbiory się zgodziły. Cyfry porównano wcześniej wizualnie z nadrukami. Wyniki wyszukiwania pochodzą z zapisanego przebiegu wdrożonego `/api/lookup` z opcją online. Powtórzenie zapytań internetowych może dać inne źródła. Zgodnie z wcześniejszym ustaleniem pominięto zdjęcie 1515.

| Etap | Wynik | Znaczenie |
|---|---:|---|
| Zdjęcia z jednym numerem | 32/58 | Można rozpocząć wyszukiwanie lokalne. |
| Zdjęcia z kilkoma numerami | 3/58 | 1458, 1459 i 1491. Na każdym widać więcej niż jedno opakowanie. |
| Zdjęcia bez odczytu handlowego | 23/58 | W tej grupie są przody okładek, sprzęt i wydania zestawowe. |
| Odczyty zgodne z nadrukiem | 39/40 | 97,5% zwróconych par zdjęcie–numer. Liczba obejmuje powtórzenia tego samego produktu w różnych kadrach. |
| Różne numery potwierdzone na zdjęciach | 37 | Podstawa oceny wyszukiwarki. Jeden fałszywy numer wyłączono. |
| Trafienia w lokalnym katalogu | 0/37 | Wszystkie poniższe propozycje dla tych kodów pochodzą z wyszukiwania online. |

Wynik 39/40 mierzy zgodność zwróconych numerów z nadrukiem. Do pomiaru, jak często skaner pomija widoczny kod, trzeba oznaczyć każdy kod na zdjęciu niezależnie od wyników ZXing. Zestaw nie pozwala oszacować skuteczności dla całego polskiego rynku.

### Jeden potwierdzony błąd skanera

Na zdjęciu 1458 są dwa opakowania. U góry wydrukowano `5035225109097`, a u dołu `5035225073817`. ZXing dodatkowo podał `5035215100097` dla tego samego górnego obszaru. Błędny odczyt obejmował około 6 pikseli wysokości, poprawny około 140. Oba numery przechodzą kontrolę cyfry kontrolnej. To wyjaśnia, dlaczego samo sprawdzenie sumy kontrolnej i usunięcie duplikatów nie wystarcza.

Na zdjęciach 1495 i 1502 ponawianie odczytu na wycinkach odzyskało odpowiednio `5030917068812` i `5060034552932`. Trzeba zachować ten mechanizm. Zdjęcia 1488, 1499 i 1501 pokazują oznaczenia „Not to be sold separately” lub „Not for resale” bez widocznego kodu handlowego. Dla takich kopii potrzebna jest bezpośrednia ścieżka po nazwie.

## 2. Skuteczność wyszukiwania po EAN/UPC

| Odpowiedź GameVault | Kody | Interpretacja |
|---|---:|---|
| `exact` | 25 | W cytowanym fragmencie znaleziono numer wraz z danymi kandydata. Co najmniej jeden tytuł był błędny. |
| `probable` | 4 | Istnieją propozycje wymagające sprawdzenia. |
| `unrecognized`, brak wyników wyszukiwarki | 3 | Wyszukiwanie zakończyło się bez źródeł i bez zgłoszonego błędu. |
| `unrecognized`, numer występuje w wynikach | 4 | Wyszukiwarka zwróciła źródła z numerem, ale GameVault nie ustalił produktu. |
| `unrecognized`, sprzeczne propozycje | 1 | Zwrócono trzy warianty opisu i ostrzeżenie o konflikcie. |

**25/37 to częstość przyznania statusu `exact`.** Brakuje niezależnego wzorca tytułu, platformy i wydania dla wszystkich 37 kodów. Odsetek poprawnych identyfikacji pozostaje nieustalony.

| Co wymaga poprawy | Kody z próby |
|---|---|
| Brak źródeł | `5035224064908`, `5030917146237`, `5030945045083` |
| Źródła z kodem, bez kandydata | `0711719191650`, `0711719762515`, `5030917046865`, `5030917297090` |
| Propozycje prawdopodobne | `5035225109684`, `0711719243168`, `0711719827450`, `0711719262442` |
| Konflikt opisów | `5030917285257` |

### Dlaczego aplikacja potrafi wskazać złą grę

- **Zdjęcie 1475, EAN `5035225102906`.** Na opakowaniu widać adres Battlefield oraz oznaczenia PS3. Jedyny fragment z listy ofert Allegro Lokalnie łączył numer z „The Biggest Loser: Ultimate Workout” na Xbox 360. GameVault przyznał `exact`. Jedna lista ofert może zawierać dane kilku przedmiotów.
- **Zdjęcie 1460, UPC zapisany jako `0711719161189`.** Nazwę PlayStation Move Sharp Shooter przypisano do kategorii gier. Użytkownik powinien móc skorygować typ na akcesorium.
- **Zdjęcie 1477, `0711719243168`.** Kandydat miał platformę `PL`. Język lub rynek wydania powinien mieć osobne pole. Nieznaną platformę należy zostawić pustą.
- **Zdjęcie 1485, `5030917285257`.** Trzy opisy Call of Duty Modern Warfare na PS4 różniły się tekstem marketingowym. Obecne porównanie pełnych nazw traktuje je jako sprzeczne. Przy grupowaniu trzeba zachować różnice numeru części, edycji i platformy.

## 3. Docelowe zachowanie skanera i formularza

### Gry z kodem handlowym

1. Domyślna akcja **Skanuj EAN/UPC** uruchamia wyłącznie ZXing. Dodać osobny tryb skanowania z dotychczasową kontrolą formatu, rozmiaru i orientacji zdjęcia. Ścieżka ma działać przy wyłączonej Ollamie. Wynik skanowania powinien pojawić się przed uruchomieniem wyszukiwania.
2. Przechowywać numer jako tekst, zachować zera początkowe i pokazać oryginalną postać. Do porównań stosować dotychczasowe `normalize_gtin`. UPC-A i odpowiadający mu EAN-13 z zerem z przodu mają prowadzić do tego samego produktu.
3. Grupować odczyty według położenia pasków. Przy rozbieżnych cyfrach z jednego obszaru ponowić odczyt na powiększonym wycinku z marginesem i na obrazie w innej skali. Zgodność powtórzeń zwiększa wiarygodność. Przy utrzymującym się konflikcie pokazać wycinek i poprosić o weryfikację cyfr. Odczyty z różnych opakowań pozostawić do wyboru. Nie wybierać numeru na podstawie popularności produktu w internecie.
4. Sprawdzić katalog lokalny. Jeżeli nie ma wyniku, zostawić numer na ekranie i zaoferować sprawdzenie online. Wysyłać wyłącznie publiczny kod, zgodnie z obecnym sposobem uruchamiania wyszukiwania przez użytkownika.
5. Najpierw sprawdzić dane strukturalne zawierające ten sam GTIN. Gdy brakuje rekordu, pokazać wynik wyszukiwania po kodzie i zaproponować przejście do nazwy. Strony sklepów i listy ofert mogą pomagać w ręcznym wyborze. Sam fragment z wyszukiwarki nie powinien uzyskiwać statusu potwierdzonego wydania.
6. Po wyborze uzupełnić dostępne pola i umożliwić korektę. Przy zapisie zapytać o powiązanie numeru z konkretnym wydaniem, jeśli wybrano je ręcznie po nazwie. Kolejne skany powinny odnaleźć zatwierdzone powiązanie lokalnie. Błędne powiązanie musi dać się poprawić.

### Komunikaty dla użytkownika

W interfejsie numer powinien pozostać widoczny także po błędzie sieci. W poniższych komunikatach `{kod}` oznacza faktycznie wybrany numer.

| Sytuacja | Tekst na ekranie | Następna czynność |
|---|---|---|
| Nie odczytano pasków | Nie udało się odczytać EAN/UPC. | Ponów skan, wpisz cyfry lub szukaj po nazwie. |
| Błędna długość lub cyfra kontrolna | Sprawdź cyfry kodu. | Popraw numer przed wyszukaniem. |
| Różne cyfry z jednego obszaru | Odczyty tego samego kodu różnią się. | Pokaż wycinek do porównania. |
| Kilka produktów | Wybierz kod z właściwego opakowania. | Pokaż numery i odpowiadające im wycinki. |
| Brak w katalogu lokalnym | Odczytano {kod}. Nie znaleziono tego kodu w Twoim katalogu. | Sprawdź online. |
| Zakończone sprawdzenie baz bez rekordu | Odczytano {kod}. Nie znaleziono tego kodu w sprawdzonych bazach. | Szukaj po nazwie lub dodaj ręcznie. |
| Pusta odpowiedź samej wyszukiwarki internetowej | Odczytano {kod}. Nie znaleziono wyników dla tego kodu w wyszukiwarce. | Szukaj po nazwie. |
| Numer występuje w źródłach, brak wiarygodnego produktu | Znaleziono kod {kod}, ale nie udało się ustalić produktu. | Pokaż źródła i wyszukiwanie ręczne. |
| Kilka sprzecznych wyników | Źródła podają różne produkty dla kodu {kod}. | Wybierz wynik lub popraw dane. |
| Błąd, limit lub brak konfiguracji | Odczytano {kod}. Nie udało się sprawdzić wszystkich źródeł. | Pokaż dostępne wyniki i przycisk ponowienia. |

Warunek komunikatu o braku kodu w bazach wymaga co najmniej jednego skutecznego zapytania do wskazanej bazy oraz zakończenia wszystkich wybranych zapytań bez błędu i bez rekordu. Przy ręcznym wprowadzeniu cyfr użyć „Wpisano” zamiast „Odczytano”. Brak wyniku dla polskiego wydania może wynikać z pokrycia bazy. Sam brak wyniku nie pozwala ustalić przyczyny.

### Gry z zestawów i ręczne wyszukiwanie

Udostępnić **Szukaj gry po nazwie** bez obowiązkowego zdjęcia i EAN. W próbie `Black Ops III` bez filtra zwróciło dwie wersje, a pełna nazwa z filtrem PS4 nie dała propozycji. Obsłużyć warianty `III` i `3`, znaki towarowe i interpunkcję. Przy pustej liście zaproponować rozszerzenie wyszukiwania na inne platformy.

Wynik ma pokazywać tytuł, platformę, rok i edycję, jeśli są dostępne. Wybór powinien uzupełnić edytowalne pola tytułu, platformy, roku, wydawcy i typu. Użytkownik może oznaczyć kopię jako „Z zestawu” i zapisać ją bez EAN. Nie kopiować kodu całego zestawu ani samodzielnego wydania do egzemplarza pozbawionego kodu. Jeśli wcześniej zeskanowano EAN, zachować go do decyzji użytkownika. Przy istniejącym wydaniu umożliwić dodanie kolejnej kopii lub utworzenie edytowalnej wersji na podstawie wybranego rekordu.

### Konsole, pady i inne akcesoria

Podstawowym polem wyszukiwania jest publiczny **numer modelu**. Umożliwić wpisanie ręczne lub opcjonalny odczyt etykiety, z zatwierdzeniem przed zapytaniem online. Numer seryjny pozostaje przypisany do egzemplarza lokalnie. Zachować litery regionalne i oznaczenia rewizji, a spacje i łączniki normalizować przy porównaniu.

| Próba po numerze modelu | Wynik wdrożonej wersji |
|---|---|
| `CECH-2004A` | Jedno dopasowanie PS3 Slim. |
| `CFI-1016A`, `CUH-2016B` | Dla każdego po trzy propozycje i konflikt nazw. |
| `SCPH-7502`, `CECH-ZCM1E`, `CUH-ZDC1` | Źródła zawierały numer modelu, ale aplikacja nie pokazała kandydata. |

Warto zacząć od lokalnej listy potwierdzonych modeli z producentem, kategorią, platformą i adresem instrukcji. Przykładowo Sony dokumentuje kontroler Move `CECH-ZCM1E`. Przy rozbieżnych nazwach ofert dla tego samego modelu pokazać wspólny model i oddzielnie opcje wyposażenia. [Instrukcja Sony](https://www.playstation.com/content/dam/global_pdc/en/corporate/support/manuals/accessories/ps3-accessories/cech-zcm1e-ps-move/CECH-ZCM1E_PS%20Move_IM%24en.pdf)

## 4. Źródła danych i zużycie energii

| Źródło | Proponowana rola | Ograniczenia |
|---|---|---|
| Lokalna baza GameVault | Pierwsze zapytanie po numerze, modelu lub nazwie. Ponowne wykorzystanie sprawdzonych danych. | W audycie brak lokalnych trafień dla badanych kodów. |
| [UPCitemdb](https://upcitemdb.com/api) | Dodatkowe źródło EAN/UPC po akcji użytkownika. | W próbie z sześcioma kodami raz znaleziono właściwy tytuł, raz przypisano błędny produkt, cztery razy brakowało wyniku. |
| [IGDB](https://api-docs.igdb.com/) | Kandydat do ręcznego wyszukiwania gier po tytule i platformie. | Wymaga dostępu API. Trzeba przetestować wersje i zakres danych o wydaniach regionalnych. |
| [PriceCharting](https://www.pricecharting.com/api-documentation) | Opcja do porównania wyszukiwania po UPC i nazwie, gdy dostępna jest subskrypcja. | Płatny dostęp. Pokrycie polskich EAN wymaga pomiaru. |
| SearXNG | Dodatkowe linki do ręcznego sprawdzenia numeru lub modelu. | Wyniki ofertowe bywają niespójne. |

W teście UPCitemdb tytuł American Chopper odpowiadał grze, ale kategoria wskazywała konsole. Dla Wii Play zwrócono zestaw konsolowy. Bez wyniku pozostały `5035225102906`, `5035224064908`, `5030917146237` i `0711719762515`. Przed wyborem dostawcy porównać te same 37 numerów z ręcznie opisanymi produktami. Raportować błędne trafienia, trafienia właściwe, brak rekordu i awarie osobno, również dla podzbioru potwierdzonych polskich wydań.

Zwykły skan, zapytanie do katalogu i wyszukiwanie tekstowe w API powinny wykonywać zero wywołań Ollamy. Analiza zdjęcia etykiety sprzętu może pozostać osobną opcją. Obecny koszt energetyczny nie był mierzony. W testach sprawdzać liczbę wywołań modelu i czas do wyświetlenia kodu.

## 5. Zmiany techniczne i kolejność prac

1. **Skaner i stany wyszukiwania.** W [vision.py](app/vision.py) zachować współrzędne ZXing do rozstrzygania konfliktów. W [main.py](app/main.py) wydzielić skan bez analizy wizyjnej. W [app.js](app/static/app.js) zastąpić ogólny komunikat o braku produktu tekstem wynikającym z rzeczywistego stanu zapytania. Po zmianie kodu anulować poprzednie zapytanie i ignorować spóźnione odpowiedzi.
2. **Wiarygodność wyniku.** W [lookup.py](app/lookup.py) obecny `unrecognized` obejmuje m.in. konflikty, brak kandydata i błędy. Zachować dotychczasowe pola dla istniejących klientów i dodać osobno stan odczytu, wynik wyszukiwania, zakres oraz listę źródeł z wynikiem każdego zapytania. Rozróżniać `not_found`, `unresolved`, `conflict`, `unavailable`, `partial` i `matched`. Stan `matched` wymaga powiązania numeru z produktem. Samo wystąpienie numeru na liście ofert kwalifikuje się do weryfikacji.
3. **Katalog i formularz.** W [db.py](app/db.py) wyszukiwanie po numerze uwzględnia obecnie także niezweryfikowane identyfikatory. Zachować dostęp do dawnych wpisów i wyraźnie odróżniać powiązania potwierdzone przez użytkownika od sugestii. Przy kilku powiązaniach nie wybierać pierwszego automatycznie. W [index.html](app/static/index.html) i formularzu JS udostępnić tryby skanowania, wyszukiwania gier i identyfikacji sprzętu.
4. **Dostawcy.** Dodać ręczne wyszukiwanie nazw i listę modeli. Dostawcę EAN wybrać na podstawie wyników na zbiorze odniesienia. Błędy sieciowe i limity nie mogą trafiać do pamięci podręcznej jako brak produktu.

## 6. Kryteria odbioru

| Próba | Oczekiwany rezultat |
|---|---|
| 58 zdjęć, w tym 1458 | Zachowane 39 poprawnych odczytów, fałszywy `5035215100097` nie trafia do wyszukiwania. Na 1458 do wyboru są dwa rzeczywiste numery. |
| 1495, 1502 i obrócone 1474 | Zachowane odpowiednio `5030917068812`, `5060034552932` i `5030917146237`. |
| Katalog pusty, sieć jeszcze nieużyta | Widać numer i informację o braku w lokalnym katalogu. |
| Poprawny EAN, wszystkie odpytane bazy zwracają pustą odpowiedź | Widoczny komunikat „Nie znaleziono tego kodu w sprawdzonych bazach”, numer pozostaje w formularzu. |
| Przekroczenie czasu, HTTP 429 lub 503, częściowa awaria | Informacja o niedostępności i możliwość ponowienia. Zachowane wyniki działających źródeł. |
| Odpowiedź ofertowa z 1475 | Brak automatycznego potwierdzenia gry Xbox 360. Po wskazaniu PS3 widoczny konflikt platformy. |
| 1488, 1499, 1501 | Można wybrać grę po nazwie, poprawić pola i zapisać egzemplarz bez EAN. |
| Sześć numerów modeli z tabeli | Wyszukanie każdego po wpisaniu modelu, weryfikacja kategorii i rewizji względem danych producenta. Brak numerów seryjnych w ruchu zewnętrznym. |
| Ponowny skan po ręcznym potwierdzeniu | Ten sam produkt odnajduje się lokalnie również dla równoważnego zapisu UPC/EAN. |
| Wyłączona Ollama | Skaner, wyszukiwanie w katalogu i skonfigurowane zapytania bezpośrednie do API działają. |

Testy regresji powinny używać stałych odpowiedzi dostawców, a testy online osobno mierzyć bieżące pokrycie. Powyższe kryteria opisują oczekiwane zachowanie po wdrożeniu.

### Materiał audytowy

Lokalny katalog `PlayStation_test/` zawiera zdjęcia, `wyniki-testu.csv`, `wyniki-po-poprawkach-finalne.jsonl`, `audyt-wyszukiwania.jsonl`, `audyt-wyszukiwania-nazwy.json` i `audyt-upcitemdb.json`. Git pomija ten katalog. W historycznym przebiegu API na zdjęciu 1474 zabrakło numeru. Po poprawce walidacji numeru seryjnego odrębny test wdrożonego API zwrócił prawidłowy EAN. Zestawienie skanera powyżej opiera się na powtórzonym odczycie ZXing.

## Załącznik — wyniki dla 37 numerów z opakowań

Nazwy poniżej pochodzą z odpowiedzi GameVault. Zachowano oryginalne opisy, również marketingowe i błędne. Kolumna „Źródła” podaje liczbę fragmentów zwróconych do aplikacji. Kilka fragmentów może pochodzić z tej samej domeny.

| Zdjęcie IMG | EAN/UPC | Status | Źródła | Propozycja aplikacji i platforma |
|---|---|---|---:|---|
| 1456, 1458 | `5035225109097` | `exact` | 1 | Need for Speed Most Wanted PL (PS3) (PS3) |
| 1457, 1459 | `5026555403771` | `exact` | 8 | Grand Theft Auto Episodes from Liberty City (PS3) |
| 1458 | `5035225073817` | `exact` | 1 | Burnout Paradise PL (PS3) (PS3) |
| 1459 | `5035224064908` | `unrecognized` | 0 | Brak wyników wyszukiwarki |
| 1460 | `0711719161189` | `exact` | 8 | Playstation Move Sharp Shooter (PS3) |
| 1471 | `0711719191650` | `unrecognized` | 1 | Brak kandydata |
| 1472 | `5035225109684` | `probable` | 2 | FIFA 13 (PS3) |
| 1473 | `3307215842232` | `exact` | 8 | Rayman Legends (PS3) (PS3) |
| 1474 | `5030917146237` | `unrecognized` | 0 | Brak wyników wyszukiwarki |
| 1475 | `5035225102906` | `exact` | 1 | The Biggest Loser: Ultimate Workout (xbox 360) |
| 1476 | `0711719156079` | `exact` | 1 | Sports Champions PS3 (PS3) |
| 1477 | `0711719243168` | `probable` | 2 | Beyond: Two Souls (PL) |
| 1478 | `5030917086922` | `exact` | 3 | Call of Duty: Black Ops PL - Polskie Wydanie po Polsku - PS3 (PS3) |
| 1479 | `5030935059083` | `exact` | 6 | Medal of Honor: Airborne (PS3) (PS3) |
| 1480 | `3391891974875` | `exact` | 3 | Dark Souls 2 PL (PS3) (PS3) |
| 1481 | `0711719827450` | `probable` | 2 | Gran Turismo Sport-Standaard (PlayStation 4) (PS4) |
| 1482 | `0711719446514` | `exact` | 2 | Sony Little Big Planet 3 (PS4) |
| 1484 | `0711719762515` | `unrecognized` | 4 | Brak kandydata |
| 1485 | `5030917285257` | `unrecognized` | 8 | Call of Duty: Modern Warfare Gra PS4 (Kompatybilna z PS5) (PS4)<br>Call of Duty - Modern Warfare PL (PS4) (PS4)<br>gra-call-of-duty-modern-warfare-playstation-4-ps4 ... (PS4) |
| 1486 | `5030917197321` | `exact` | 4 | Call of Duty: Infinite Warfare Legacy Edition PL (PS4) (PS4) |
| 1489 | `0045496900069` | `exact` | 8 | Wii Play Game (Wii, 2007) (Nintendo Wii) |
| 1491 | `0711719237341` | `exact` | 1 | Little Big Planet (Essentials) (PSP) |
| 1491 | `0711719200321` | `exact` | 3 | Sony PS Vita (PS Vita) |
| 1491 | `5030917120558` | `exact` | 1 | Call of Duty: Black Ops Declassified Gra PS Vita (PS Vita) |
| 1493 | `5030917292552` | `exact` | 3 | Call of Duty: Black Ops Cold War (PS5) |
| 1494 | `0711719656715` | `exact` | 4 | Gran Turismo 4 (PS2) |
| 1495 | `5030917068812` | `exact` | 5 | Guitar Hero: Metallica for PlayStation 2 (PS2) |
| 1496 | `5060057020647` | `exact` | 2 | International Snooker Championship (Χωρίς Κουτί) - PS2 Used Game (PS2) |
| 1497 | `5030917046865` | `unrecognized` | 4 | Brak kandydata |
| 1498 | `5030930040086` | `exact` | 5 | Need for Speed Underground Platinum (PS2) (PS2) |
| 1500 | `5030945045083` | `unrecognized` | 0 | Brak wyników wyszukiwarki |
| 1502 | `5060034552932` | `exact` | 3 | American Chopper (PS2) |
| 1503 | `5030917061936` | `exact` | 2 | Guitar Hero World Tour PAL Playstation 2 (PS2) |
| 1506 | `0711719782612` | `exact` | 1 | Gogle Wirtualnej Rzeczywistości SONY PlayStation VR + ... (PlayStation VR) |
| 1511 | `5030917297090` | `unrecognized` | 6 | Brak kandydata |
| 1513 | `0711719262442` | `probable` | 2 | Gra PSP Auta 2 (PSP) |
| 1516 | `0711719848448` | `exact` | 7 | Uncharted 4: Kres Złodzieja PL (PS4) (PS4) |
