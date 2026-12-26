# GameVault — analiza rozpoznawania produktów ze zdjęć

Test z 26 grudnia 2026 r. · wersja `5ce2dea` · Ollama `qwen3-vl:8b-instruct` · ZXing-C++

**Najpierw warto zabezpieczyć formularz przed błędnymi kodami wydań.** W 14 z 19 propozycji model połączył kod `SLES` z PS3, PS4 lub PS5. Obecny walidator przepuszcza wszystkie 19 par. Tytuł gry wymaga już kliknięcia przez użytkownika, a kod wydania trafia od razu do formularza i może posłużyć do wyszukiwania innej gry.

## Co pokazało 58 zdjęć

Każde zdjęcie trafiło osobno do `/api/identify-image`. Wszystkie żądania zakończyły się odpowiedzią aplikacji. Zestaw pomija `IMG_1515.JPEG` (Gran Turismo 2). Próba z dwoma zdjęciami Wii Play i trzy wyszukiwania po kodzie były osobnymi testami.

| Obserwacja | Wynik | Interpretacja |
|---|---:|---|
| Jeden kod ZXing | 30/58 | Można zaproponować jeden numer do wyszukania. |
| Kilka różnych kodów ZXing | 3/58 | Na zdjęciach 1458, 1459 i 1491 trzeba ustalić, który przedmiot wybrano. |
| Brak kodu ZXing | 25/58 | Są tu też przody okładek i sprzęt. Na co najmniej dwóch zdjęciach udało się odzyskać kod po wykadrowaniu. |
| Typ przypisany przez model | 44 gry, 8 akcesoriów, 6 konsol | To klasyfikacja modelu. Na przykład na zdjęciu 1508 etykietę telewizora Sony przypisał do konsoli. |
| Tytuł wśród zdjęć sklasyfikowanych jako gry | 33/44 (75%) | Odsetek wypełnionych pól. Zestaw nie zawiera zweryfikowanego tytułu dla każdego zdjęcia, więc nie da się z niego wyliczyć trafności. |
| Model sprzętu | 11/14 | Na zdjęciu 1470 poprawnie odczytano `CECH-2004A`. Na 1505 do wartości dołączono słowo `MODEL`. |
| Kod wydania | 19/44 | Wszystkie mają prefiks `SLES`. Model wskazał PS2 w 5 przypadkach, PS3 w 6, PS4 w 7 i PS5 w 1. |

Wyniki dotyczą zdjęć. Ten sam produkt może występować na kilku ujęciach, a jeden kadr może zawierać wiele produktów. Lokalny odczyt ZXing zgadzał się z serwerem dla wszystkich 58 zdjęć. Oba odczyty korzystają z tego samego dekodera, więc zgodność pokazuje powtarzalność. Poprawność cyfr trzeba oceniać względem nadruku.

### Przypadki, które wyjaśniają błędy

| Zdjęcie | Wynik | Wniosek |
|---|---|---|
| 1457 | `The Lost and Damned` | Na pudełku widać dwa dodatki i napis „Both episodes on one disc”. Model przepisał nazwę jednego dodatku jako nazwę całego wydania. |
| 1480 | `POKONAJ ŚMIERĆ` | Hasło z tyłu opakowania przeszło kontrolę tytułu. |
| 1483, 1487 | Driveclub i Call of Duty Black Ops III | Na obu przodach tytuł jest czytelny i został poprawnie rozpoznany. |
| 1481, 1482, 1484, 1486, 1488, 1493, 1511, 1516 | `SLES-60000` | Ten sam kod pojawił się przy siedmiu zdjęciach oznaczonych PS4 i jednym PS5. Blokada samego numeru nie rozwiąże problemu innych kombinacji. |
| 1495 | Guitar Hero Metallica, brak odczytu ZXing z całego kadru | Na grzbiecie widać `SLES 55472`. Z wycinka odczytano EAN `5030917068812`. |
| 1502 | American Chopper, `SLES-53108` | Tytuł i oznaczenie odpowiadają nadrukowi. Z wycinka odzyskano EAN `5060034552932`. Automatyczne dzielenie obrazu na fragmenty zwróciło też sprzeczny numer. |

### Co daje wyszukiwanie po numerze

| EAN/UPC | Propozycja GameVault | Status aplikacji | Liczba wyników wyszukiwania |
|---|---|---|---:|
| `0045496900069` | Wii Play Game | `exact` | 8 |
| `5035225109684` | FIFA 13 | `probable` | 2 |
| `5060034552932` | American Chopper | `exact` | 3 |

W żadnej z trzech prób katalog lokalny nie znalazł kandydata. Statusy pochodzą z walidacji wyników internetowych. Trzy przykłady to za mało, by oszacować skuteczność wyszukiwania w całej kolekcji. W dodatkowej próbie przód i tył Wii Play (1489 i 1490) przesłane razem dały tytuł Wii Play, platformę Wii i prawidłowy kod. Oba pojedyncze zdjęcia również dały prawidłowy tytuł.

## Proponowane zmiany w kolejności wdrażania

### 1. Sprawdzać zgodność kodu wydania z platformą

W [app/vision.py](app/vision.py) funkcja `valid_disc_code` zwraca sukces zaraz po dopasowaniu wzorca kodu PlayStation. W [app/static/app.js](app/static/app.js) funkcja `applyPhotoDraft` kopiuje wszystkie identyfikatory do formularza. Flaga `verified: false` sama nie zapobiega ich użyciu.

- Zacząć od konfliktu widocznego w danych. Dla `SLES` i PS3, PS4 lub PS5 pominąć `disc_serial` w identyfikatorach i wyszukiwaniu. Pokazać komunikat „Kod wydania i platforma są niespójne. Sprawdź oznaczenie na grzbiecie”. Użytkownik może poprawić oba pola. Zachować niezależnie odczytany EAN.
- Dla PS1 i PS2 zachować możliwość użycia `SLES`. Przy braku platformy lub niejednoznacznym „PlayStation” pozostawić kod do ręcznego potwierdzenia. Rozszerzać reguły prefiksów po sprawdzeniu kolejnych wydań.
- Kod pochodzący wyłącznie z AI pokazywać jako sugestię z przyciskiem „Użyj kodu wydania”. Do czasu akceptacji trzymać go poza listą identyfikatorów i parametrami wyszukiwania. Dotyczy też kodu zgodnego z platformą, bo sam format nie potwierdza cyfr.

**Kryterium odbioru** — dla 19 par z CSV zablokować wszystkie 14 konfliktów, zachować 5 sugestii dla PS2 i umożliwić wybór `SLES-53108` na zdjęciu 1502. Sprawdzić również przypadek PS1 oraz pustą platformę. Żaden niezaakceptowany kod AI nie może znaleźć się w zapisie ani w zapytaniu.

### 2. Ustalać tytuł na podstawie wybranego produktu

Obecna funkcja `visible_phrase` sprawdza, czy tytuł występuje w cytacie wygenerowanym przez ten sam model. Oba pola mogą zawierać ten sam błąd. Nawet poprawny cytat może być hasłem reklamowym lub nazwą dodatku.

1. Przy kilku różnych GTIN pokazać wybór numeru i wstrzymać przypisanie nazwy oraz kodu wydania do konkretnego produktu. Przy jednym numerze sprawdzić katalog lokalny. Zachować przycisk „Internet + AI” jako świadome uruchomienie wyszukiwania zewnętrznego po samym numerze.
2. W [app/lookup.py](app/lookup.py) funkcja `resolve` kończy wyszukiwanie po znalezieniu numeru nawet w liście kodów. Jeżeli fragment nie pozwala powiązać numeru z konkretnym produktem, sprawdzić również równoważny zapis UPC-A lub EAN-13, usunąć duplikaty źródeł i ponownie ocenić kandydatów. Sprzeczne wyniki oddać do wyboru.
3. Rozszerzyć odpowiedź modelu o miejsce odczytu tytułu, np. przód, grzbiet, tył, brak czytelnego napisu. Wykorzystać to do ograniczenia sugestii. Przy samym haśle, nazwie dodatku lub niepełnym tytule zostawić pole puste i umożliwić wyszukiwanie po kodzie. Zachować zatwierdzanie nazwy przez użytkownika.

**Kryterium odbioru** — na zdjęciach 1457 i 1480 nie proponować odpowiednio pojedynczego dodatku i hasła jako nazwy wydania. Zachować poprawne sugestie dla 1483, 1487, 1489 i 1490. Na 1458, 1459 i 1491 wymagać wyboru produktu. W teście z zapisaną odpowiedzią wyszukiwarki sama lista kodów ma prowadzić do próby drugiego zapisu numeru.

### 3. Ponawiać odczyt ZXing po nieudanej próbie

W `retail_barcodes` zachować pierwszy odczyt w pełnej rozdzielczości. Gdy nic nie wykryto, wypróbować ograniczoną liczbę wycinków wokół obszarów z paskami. Odrzucać odczyty ucięte na granicy wycinka, normalizować równoważne UPC/EAN i sprawdzać cyfrę kontrolną. Po wykryciu sprzecznych numerów pokazać wybór. W próbie z siatką dziewięciu wycinków zdjęcie 1502 dało dwa różne numery, a 1495 nadal nie dało wyniku. Sama siatka wymaga dalszych testów.

**Kryterium odbioru** — odzyskać oba numery z 1495 i 1502 bez automatycznego wyboru fałszywego kodu. Zachować dotychczasowe zbiory kodów na 33 zdjęciach z odczytem. Ręcznie sprawdzić każdy nowy numer względem nadruku i zmierzyć dodatkowy czas przetwarzania.

## Jak porównać kolejną wersję

Najpierw odtworzyć walidację na zapisanych parach platforma–kod, żeby wynik był niezależny od kolejnej odpowiedzi Ollamy. Następnie powtórzyć test 58 zdjęć na tej samej wersji modelu. Oznaczyć ręcznie przypadki z czytelnym tytułem, widocznym kodem oraz kadry niejednoznaczne. Dla każdej kategorii podać liczbę poprawnych sugestii, błędnych sugestii i braków. Osobno policzyć błędne wartości wpisane do formularza bez potwierdzenia.

Materiały lokalne użyte do analizy to `PlayStation_test/wyniki-testu.csv`, `PlayStation_test/wyniki-wyszukiwania.json` i zdjęcia z tego samego folderu. Git pomija ten katalog. Do testów w repozytorium wystarczą tekstowe przykłady odpowiedzi modelu i wyszukiwarki bez prywatnych zdjęć oraz numerów seryjnych.

## Sprawdzenie poprawek

- Odtworzenie 19 zapisanych propozycji odrzuciło wszystkie 14 par z konfliktem `SLES` i zachowało 5 kodów PS2 jako sugestie do potwierdzenia, w tym `SLES-53108`. W ponownej analizie całego zdjęcia American Chopper Ollama odczytała oznaczenie z naklejki sklepowej, które walidator odrzucił. Tytuł można było ustalić przez EAN.
- Pierwsza wersja reguł tytułu przepuściła nazwę dodatku z 1457, ponieważ Ollama błędnie oznaczyła tył jako przód. Końcowa wersja ogranicza sugestie do przodu lub grzbietu. Jeśli model wskazuje przód, musi to być inne zdjęcie niż ujęcie, z którego ZXing odczytał kod. Zdjęcia 1457 i 1480 nie dały już błędnego tytułu. Przody Driveclub i Black Ops III oraz dwa ujęcia Wii Play razem dały prawidłowe nazwy. Z samego tyłu Wii Play nadal można odczytać UPC i wyszukać grę.
- Ponowny odczyt odzyskał EAN dla Guitar Hero Metallica i American Chopper oraz zachował wszystkie dotychczasowe zbiory kodów. Lokalny pomiar całego zestawu 58 zdjęć, razem z wczytaniem i orientacją obrazów, dał 4,76 s przed zmianą i 6,55 s po niej.
- Ponowne wyszukiwanie zwróciło `exact` dla Wii Play i American Chopper oraz `probable` dla FIFA 13. Test z zapisaną odpowiedzią wyszukiwarki potwierdził też przejście od listy kodów do zapytania w równoważnym formacie.
- Wszystkie 58 zdjęć i dodatkowa para Wii Play przeszły przez API. W tym przebiegu brakowało jednego wcześniej odczytanego EAN na zdjęciu 1474. Walidator uwzględnia teraz odczyt numeru seryjnego dopiero po znalezieniu etykiety, np. `S/N`. Osobny retest zwrócił EAN `5030917146237`. Końcowa wersja przeszła 60 testów automatycznych w kontenerze Linuksa.
