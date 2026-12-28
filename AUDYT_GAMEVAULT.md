# Audyt GameVault z 28 grudnia 2026

## Priorytet krytyczny — dostęp do kolekcji

Przed zmianą anonimowe żądanie GET do publicznego adresu kopii zwróciło **HTTP 200** i typ `application/vnd.sqlite3`. Klient przerwał transfer po sprawdzeniu rozmiaru. Kopia zawiera między innymi ceny, notatki, numery seryjne, zdjęcia zapisane przy egzemplarzach i szkice. Sam wynik 200 potwierdza dostęp do kopii z badanej trasy. Nie przesądza, czy osoby trzecie zdążyły ją pobrać.

Wersja sprzed wdrożenia `4767767` w `app/main.py` sprawdza typ i rozmiar przesyłanych danych oraz nagłówek `Sec-Fetch-Site`. Obsługa żądań w tej wersji nie sprawdza tożsamości. Dotyczy to również eksportu CSV, zdjęć, operacji na kolekcji, zmiany przypisania kodów, pobierania okładek i odczytu etykiet. Przed zmianą oceniono zapis i AI z kodu. Nie dodawano testowych wpisów na produkcji ani nie przesyłano zdjęć do Ollamy.

### Zmiany wprowadzone na serwerze

Na czas zabezpieczenia usługa została zatrzymana. Początkowo włączono Basic Auth na całej domenie. Obecnie Nginx wymaga logowania domyślnie, z wyjątkami dla odczytu galerii i jej zasobów. Backend pozostaje w sieci Compose. Proxy usuwa nagłówek autoryzacji przed przekazaniem żądania do aplikacji i ustawia `Cache-Control: private, no-store`. Do logowania należy używać HTTPS. Konto jest wspólne i ma pełne uprawnienia.

| Żądanie bez logowania | Po wdrożeniu |
|---|---|
| GET `/`, `/wishlist`, `/api/gallery`, `/api/gallery?status=wishlist` i zasobów podglądu | 200 |
| GET `/admin`, `/index.html` i `/app.js` | 401 |
| GET `/api/drafts` i `/api/collection/1/photo` | 401 |
| POST `/api/gallery` | 401 |
| GET udostępnionej miniatury `/api/gallery/covers/{token}` | 200 |
| PATCH `/api/collection/1/public-cover` | 401 |
| GET `/api/backup.sqlite3` | 401 |
| GET `/api/export.csv` | 401 |
| GET `/api/collection` | 401 |
| POST `/api/collection` z pustym ciałem | 401 |
| POST `/api/identify-image` z pustym ciałem | 401 |

Pomiary wykonano przez publiczną domenę HTTPS z komputera roboczego. Próba z niezależnego narzędzia sieciowego nie zwróciła statusu HTTP. Do potwierdzenia pozostaje pomiar z innej sieci bez VPN. Na serwerze przez bramę sprawdzono również zalogowany dostęp do `/admin`, `/app.js` i `/api/collection` (200). Przed wdrożeniem podglądu wykonano kopię SQLite. Wynik `PRAGMA quick_check` to `ok`. Kontrola spójności pliku nie ustala historii zmian wpisów.

### Publiczny podgląd

Kolekcja i lista życzeń są widoczne bez hasła. Każde wydanie jest pokazane raz na danej liście. Stały adres `/wishlist` można skopiować przyciskiem w obu widokach listy życzeń. Osobne zapytanie i odpowiedź API ograniczają dane publiczne do tytułu, platformy, typu i adresu grafiki katalogowej lub udostępnionej miniatury. Każdy nowo dodany posiadany produkt także trafi do galerii. W nazwach i platformach nie umieszczać prywatnych informacji. Oznaczenie `noindex` jest sugestią dla wyszukiwarek. Każdy odwiedzający może skopiować dane galerii.

Chrome na czystym profilu załadował 73 karty oraz link do panelu. Przy wdrożeniu opublikowano miniatury 28 sprawdzonych okładek gier. Zdjęcie kart AR, własne zdjęcia sprzętu, zestawów, szkiców oraz źródłowe pliki zdjęć pozostały prywatne. Lista życzeń była pusta. Na osobnej instancji sprawdzono wpis z miniaturą na liście życzeń.

Nowe własne zdjęcie gry wymaga kliknięcia **Udostępnij jako okładkę** w edycji egzemplarza. Publiczny plik JPEG ma do 480 pikseli na dłuższym boku. Po ukryciu, podmianie lub usunięciu zdjęcia stary adres przestaje działać. Odtworzenie starszej kopii bazy może przywrócić ówczesne publikacje. Przeszły wszystkie 84 testy lokalne, w tym testy zakresu danych, listy życzeń, wycofania publikacji i blokady udostępniania zdjęć sprzętu.

Przycisk **Zaloguj** prowadzi do `/admin`. Powrót przez **Podgląd publiczny** nie usuwa danych Basic Auth zapamiętanych przez przeglądarkę. Na współdzielonym komputerze używać okna prywatnego i zamknąć wszystkie prywatne okna po zakończeniu pracy.

### Utrzymanie ochrony

W produkcji `compose.override.yaml` jest lokalnym dowiązaniem do konfiguracji w `/etc/gamevault`. W repozytorium jej odpowiedniki znajdują się w [deploy/compose.auth.yaml](deploy/compose.auth.yaml) i [deploy/nginx.conf](deploy/nginx.conf). Dane dostępowe są poza repozytorium. Zostawić `APP_BIND=127.0.0.1`, a adres dla prywatnego połączenia z proxy wskazać przez `GATEWAY_BIND`.

Po każdej przebudowie sprawdzić, czy tylko `gateway` publikuje port, oraz czy statusy bez logowania odpowiadają powyższej tabeli. Po odtworzeniu hosta trzeba ponownie zainstalować konfigurację proxy zgodnie z [README](README.md#run-behind-an-authenticated-gateway). Samo przywrócenie SQLite nie odtwarza ochrony.

## Co jeszcze wymaga uwagi

| Priorytet | Działanie | Kryterium zakończenia |
|---|---|---|
| P1 | Sprawdzić dostępne logi Cloudflare i wcześniejszego proxy od chwili wystawienia domeny. Ustalić zakres dostępnych danych, udane pobrania kopii i CSV, operacje zapisu i AI. | Udokumentowany zakres czasu, statusy, przesłane bajty, rozpoznane źródła i luki w historii. Uvicorn działał z `--no-access-log`. |
| P1 | Zweryfikować poza siecią domową dostęp niezalogowany i zalogowany przez HTTPS, również na iPhonie. Sprawdzić szyfrowanie połączenia między usługą pośredniczącą i hostem oraz ograniczyć ruch HTTP do zaufanego pośrednika. | Bez logowania 200 dla galerii i 401 dla panelu oraz prywatnych danych. Po zalogowaniu działa zarządzanie kolekcją. Bezpośredni HTTP w LAN nie nadaje się do przesyłania hasła. |
| P1 | Po przeniesieniu początkowego hasła do menedżera haseł zmienić je, usunąć początkową kopię tekstową i zachować wyłącznie plik weryfikacyjny na serwerze. | Nowe dane działają po odtworzeniu kontenera, stare są odrzucane. |
| P2 | Ustawić limity kosztownych żądań i logowań na warstwie rozpoznającej klienta. Rozważyć indywidualne konta i MFA przez Cloudflare Access. | Można odwołać dostęp pojedynczej osoby, rozpoznać próby nadużyć i ograniczyć współbieżne zadania AI. |
| P2 | Ustalić harmonogram szyfrowanych kopii poza hostem i wykonywać próby odtworzenia. | Na osobnej instancji można otworzyć wpisy, zdjęcia oraz szkice z kopii. |
| P2 | Oznaczyć źródło i region okładki oraz umożliwić ponowienie pobierania dla martwego linku. | Wydanie z innego regionu jest opisane, a uszkodzony adres można wymienić bez zmiany produktu. |

## Interfejs wdrożony na serwerze

Podstawą były widoki „Kolekcja” i „Logo” z dostarczonego pliku HTML. Logo SVG, Inter i Space Grotesk pochodzą z makiety. Fonty wraz z licencją znajdują się w katalogu statycznym. Układ ma boczne menu na komputerze oraz nawigację u góry telefonu. Oba motywy i wybór systemowy są dostępne w ustawieniach.

- **Skanuj kod** prowadzi do zdjęcia lub wyszukiwania. ZXing odczytuje EAN/UPC po dodaniu zdjęcia. AI jest osobną czynnością dla etykiet.
- Formularz prowadzi przez skan, potwierdzenie wydania oraz stan i cenę. **Dodaj ręcznie** otwiera drugi krok. Rzadziej używane pola można rozwinąć. Edycja zapisanego egzemplarza pozwala przejść bezpośrednio do danych.
- Widok **Do uzupełnienia** grupuje szkice, brak zdjęcia lub instrukcji, kody do weryfikacji i egzemplarze z zestawów. Typ produktu wybiera się przyciskami.
- Ustawienia zawierają eksport i kopię bazy. **O stronie** zachowuje autorów oraz licencje. Podczas ładowania listy wyświetlane są szkielety kart.

W Chrome na tymczasowej bazie sprawdzono widok komputerowy i ramkę o szerokości 375 px, wybór produktu, przejścia między krokami, zapis ceny 40,99 zł, otwarcie edycji, filtry i szkice. Zdjęcie `IMG_1478.JPEG` dało kod `5030917086922`. Po zapisaniu i wznowieniu szkicu kod był identyczny. Test obejmował odczyt cyfr. Dobór konkretnego wydania nadal wymaga danych katalogowych.
