# Digital Console Collection (GameVault)

Self-hostowana aplikacja do katalogowania fizycznych gier, konsol i akcesoriów. Początkowo PlayStation; docelowo PWA, SQLite i rozpoznawanie kodów oraz zdjęć z lokalnym AI.

## Stan projektu

MVP katalogowania wykorzystuje FastAPI, SQLite, responsywny interfejs webowy i Docker Compose. Formularz obsługuje lokalny odczyt EAN/UPC ze zdjęć, wyszukiwanie w katalogu i opcjonalne zapytania do źródeł online. Ollama służy do opcjonalnej analizy etykiet. PWA i przechowywanie zdjęć kolekcji pozostają do wykonania.

- GTIN (EAN/UPC), kody wydania, numery modeli, nazwy i platformy.
- SearXNG zwraca źródła i propozycje po nazwie. Opcjonalne katalogi zwracają dane produktu.
- Zgodne identyfikatory, propozycje i sprzeczne wyniki mają oddzielne oznaczenia. Dane trafiają do kolekcji po zapisaniu formularza.
- Obsługa niepoprawnego kodu, braku dowodów, sprzecznych kandydatów i awarii usług.
- Pełne numery seryjne egzemplarzy nie są wejściem resolvera. Nie podawaj ich w polach publicznych identyfikatorów ani nazw.
- SQLite: oddzielne wydania i egzemplarze, identyfikatory, źródła, lista życzeń, filtrowanie, wyszukiwanie lokalne, dodawanie/edycja/usuwanie. Transakcje, WAL, klucze obce i parametryzowane zapytania. Usunięcie egzemplarza nie usuwa zapamiętanego wydania.
- Eksport CSV i spójna kopia SQLite dostępne z interfejsu. Edycja danych wspólnego wydania wymaga potwierdzenia w interfejsie.

## Docker Compose (zalecane)

Przenieś katalog repozytorium na maszynę wirtualną z Docker Engine i pluginem Compose. Na start AI nie jest wymagane:

```bash
docker compose up -d --build gamevault
docker compose ps
curl http://127.0.0.1:8000/api/health
```

Otwórz `http://127.0.0.1:8000` na hoście. Domyślnie port jest dostępny wyłącznie na lokalnym interfejsie VM; z komputera połączonego przez SSH:

```bash
ssh -L 8000:127.0.0.1:8000 UZYTKOWNIK@IP_VM
```

Następnie otwórz `http://localhost:8000` na komputerze. Na potrzeby dalszego wdrożenia ustawimy zabezpieczony dostęp HTTPS (Cloudflare Access albo prywatny VPN z odpowiednią kontrolą dostępu). Aplikacja nie ma jeszcze własnego logowania. Nie wystawiaj jej portu bezpośrednio do internetu ani niezaufanej sieci. `APP_BIND` i `APP_PORT` można zmienić w `.env`, jeśli świadomie konfigurujesz prywatny dostęp.

SQLite znajduje się w trwałym wolumenie `gamevault-data` pod `/data/gamevault.sqlite3`. Aktualizacja obrazu przez `docker compose up -d --build` nie usuwa wolumenu. **Nie używaj `docker compose down -v`, jeśli chcesz zachować dane.**

### Kopia i migracja

Przycisk „Kopia bazy” pobiera spójny plik SQLite za pomocą Online Backup API (uwzględnia dane zatwierdzone w WAL). Na tym etapie nie ma jeszcze zapisanych zdjęć. Plik bazy zawiera prywatne dane kolekcji, w tym numery seryjne.

Na **nowej** VM z pustym wolumenem, po przeniesieniu repozytorium i pliku `gamevault-backup.sqlite3`:

```bash
docker compose build gamevault
docker compose run --rm --no-deps --user root \
  -v "$(pwd)/gamevault-backup.sqlite3:/backup.sqlite3:ro" gamevault \
  sh -c 'test ! -e /data/gamevault.sqlite3 && cp /backup.sqlite3 /data/gamevault.sqlite3 && chown gamevault:gamevault /data/gamevault.sqlite3'
docker compose up -d gamevault
```

Polecenie celowo nie nadpisuje istniejącej bazy. Przed przywróceniem na używanym serwerze należy zabezpieczyć jego dane i osobno zaplanować odtworzenie. Po migracji sprawdź liczbę egzemplarzy oraz kilka rekordów.

### Włączenie wyszukiwania internetowego

Skopiuj `.env.example` do `.env`, ustaw `SEARXNG_SECRET` na losową wartość (np. `openssl rand -hex 32`), podaj rzeczywisty prywatny `OLLAMA_URL` i uruchom profil `lookup`:

```bash
docker compose --profile lookup up -d --build
docker compose ps
```

SearXNG jest dostępny dla aplikacji pod `http://searxng:8080`. Lokalny katalog działa samodzielnie. Przycisk „Sprawdź online” uruchamia zapytania do skonfigurowanych źródeł. Wybór propozycji i zapis wydania wymagają decyzji użytkownika.

Jeśli masz już własną instancję SearXNG, ustaw jej adres osiągalny z kontenera w `SEARXNG_URL` i podaj prywatny `OLLAMA_URL`. Wtedy uruchom wyłącznie `docker compose up -d gamevault`, bez profilu `lookup`. Dostęp można zapewnić za pomocą tunelu SSH wiązanego do interfejsu mostu Docker, bez wystawiania API usług na całą sieć lokalną. Tunel testowy należy później zastąpić trwałą usługą z kontrolowanym dostępem.

### Dodawanie ze zdjęcia

1. Kliknij „Dodaj egzemplarz”, następnie „Zrób zdjęcie” lub „Wybierz zdjęcia”.
2. Sfotografuj przód okładki gry lub etykietę sprzętu z napisem MODEL / MODEL NO. Dodatkowe ujęcie całego przedmiotu lub kodu handlowego pomaga w identyfikacji.
3. Kliknij „Skanuj EAN/UPC”. ZXing-C++ sprawdzi zdjęcie lokalnie bez Ollamy i wyświetli cyfry. Przy jednym odczycie aplikacja wyszuka kod w lokalnym katalogu. Przy kilku odczytach wybierz kod z właściwego opakowania. Opcja „Odczytaj etykietę przez AI” służy do odczytu danych ze zdjęcia sprzętu.
4. Jeśli kodu brakuje w katalogu, wybierz „Sprawdź online” lub „Szukaj po nazwie”. Aplikacja zachowuje odczytany numer i pokazuje zakres sprawdzenia. Po ręcznym wyborze wydania możesz potwierdzić powiązanie numeru z grą. Egzemplarz z zestawu można zapisać bez kodu.

Zwykły skan i wyszukiwarka nie wymagają Ollamy. SearXNG dostarcza odnośniki do sprawdzenia i propozycje po nazwie. Opcjonalnie ustaw `UPCITEMDB_ENABLED=1`, aby sprawdzać kody w UPCitemdb, lub podaj `IGDB_CLIENT_ID` i ważny `IGDB_ACCESS_TOKEN`, aby wyszukiwać gry przez IGDB. Włączone usługi są odpytywane po wybraniu „Sprawdź online”. Wyszukiwarka po EAN wysyła sam kod.

Wyniki IGDB zawierające okładkę pokazują miniaturę. Wybór wyniku uzupełnia pole adresu okładki, które można zmienić lub wyczyścić w dodatkowych danych wydania. Miniatury sprzętu z dołączonej listy modeli działają lokalnie. Pod kolekcją znajduje się lista źródeł i licencji zdjęć.

Obsługiwane są maksymalnie cztery zdjęcia jednego przedmiotu w formacie JPEG, PNG lub WebP (12 MB i 40 megapikseli na plik, 32 MB na żądanie). Serwer sprawdza rzeczywisty format, orientację EXIF, zmniejsza obraz i usuwa metadane przed przekazaniem do lokalnego modelu. Pliki HEIC nie są jeszcze obsługiwane. Zdjęcia służą obecnie wyłącznie do identyfikacji i nie są zapisywane. Numer seryjny pozostaje w danych egzemplarza; nie jest parametrem wyszukiwania. Odczyt z AI jest sugestią, a nie automatycznym potwierdzeniem autentyczności etykiety, wydania lub sprzętu.

## Uruchomienie bez Dockera

Wymagania: Python 3.12+. SearXNG i Ollama są opcjonalne dla ręcznego katalogowania.

```bash
python -m venv .venv
source .venv/bin/activate  # Linux
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Na Windows w PowerShell zamiast aktywacji `source` użyj `.\.venv\Scripts\Activate.ps1` lub uruchamiaj bezpośrednio `.\.venv\Scripts\python.exe`. Bez zmiennej `DATA_DIR` lokalna baza znajdzie się w `data/gamevault.sqlite3`.

### SearXNG

Na hoście Docker skopiuj `.env.example` do `.env`, ustaw losowy `SEARXNG_SECRET` (np. `openssl rand -hex 32`), następnie:

```bash
docker compose --profile lookup up -d searxng
curl -G 'http://127.0.0.1:8080/search' \
  --data-urlencode 'q="5035224064908"' \
  --data-urlencode 'format=json'
```

Port jest przypisany tylko do loopback. Aplikacja i SearXNG komunikują się przez prywatną sieć Compose. Jeśli resolver jest uruchamiany na innym komputerze, użyj tunelu SSH lub uruchom go na hoście Docker. Nie wystawiaj niezabezpieczonego SearXNG publicznie.

### Ollama

Na VM z przydzieloną kartą RTX 5060 Ti 16 GB sprawdź sterownik i dostępność modelu:

```bash
nvidia-smi
ollama pull qwen3-vl:8b
ollama list
curl http://127.0.0.1:11434/api/tags
```

Ollama powinna być osiągalna z hosta aplikacji wyłącznie w prywatnej sieci. Adres panelu OpenWebUI nie jest automatycznie adresem API Ollamy; trzeba ustalić faktyczny adres backendu i jego konfigurację. Nie publikuj portu 11434 w internecie. Po pierwszym zapytaniu sprawdź `ollama ps` oraz `nvidia-smi`.

### Przykładowe zapytania

```bash
python -m app.lookup --gtin 5035224064908 --ollama-url http://OLLAMA_IP:11434
python -m app.lookup --brand Sony --name "PlayStation 5" --model-code CFI-1016A --ollama-url http://OLLAMA_IP:11434
python -m app.lookup --name "Need for Speed ProStreet" --platform PS2 --ollama-url http://OLLAMA_IP:11434
```

Adresy usług i model można zmienić przez `--searxng-url`, `--ollama-url`, `--ollama-model` lub zmienne środowiskowe `SEARXNG_URL`, `OLLAMA_URL`, `OLLAMA_MODEL`. Plik `.env` jest używany przez Compose; CLI nie wczytuje go automatycznie.

Statusy: `exact` — źródło zawiera identyfikator, nazwę oraz, jeśli dotyczy, platformę; `probable` — nazwa/platforma mają potwierdzenie, lecz dokładny identyfikator nie; `unrecognized` — brak wystarczających dowodów, sprzeczność lub niedostępność usług. Status exact nie potwierdza samodzielnie języka, edycji opakowania ani oryginalności sprzętu. Fragmenty wyszukiwarki mogą być niedokładne, dlatego zatwierdzenie przez użytkownika pozostaje obowiązkowe.

## Testy

```bash
python -m unittest discover -s tests -v
```

Testy resolvera używają kontrolowanych, syntetycznych odpowiedzi HTTP. Nie mierzą rzeczywistej skuteczności modelu ani indeksowania kodów w internecie. Testy bazy danych tworzą tymczasowy plik SQLite i sprawdzają zapis, odczyt po ponownym otwarciu, niezależne egzemplarze, edycję, filtrowanie, wyszukiwanie i wycofywanie transakcji.

Testy HTTP wymagają pełnej instalacji `requirements.txt`. Na maszynie z Dockerem można uruchomić cały zestaw bez lokalnego Pythona i bez dostępu do AI:

```bash
docker compose build gamevault
docker compose run --rm --no-deps -v "$(pwd)/tests:/app/tests:ro" gamevault python -m unittest discover -s tests -v
```

Testy używają tymczasowych baz, nie zmieniają właściwej kolekcji. Na środowisku roboczym bez FastAPI testy HTTP są pomijane, a testy SQLite i resolvera pozostają wykonalne.

Po skonfigurowaniu usług:

```bash
python -m app.benchmark --ollama-url http://OLLAMA_IP:11434
```

Zbiór `tests/reference_cases.json` zawiera osiem przypadków z planu projektu, bez indywidualnych numerów sprzętu ani zdjęć. Benchmark raportuje rozpoznanie nazwy/platformy na podstawie pierwszego najlepszego kandydata, potwierdzenie modeli, błędne wyniki, brak dopasowania, niedostępność usług, medianę i P95. Jest to początkowy test, nie reprezentatywny pomiar na całej kolekcji. Potrzebne będzie rozszerzenie zbioru i ręczna weryfikacja źródeł.

## Kolejne etapy

1. Uruchomienie kontenera na Proxmoxie, wykonanie testów HTTP i sprawdzenie interfejsu na telefonie.
2. Konfiguracja Ollamy i SearXNG, wykonanie benchmarku.
3. Testy zdjęć na rzeczywistych egzemplarzach, przechowywanie zdjęć, skaner kodów i PWA.
4. Zabezpieczone wdrożenie i próba odtworzenia pełnego backupu (w przyszłości także zdjęć).

## Dokumentacja zewnętrzna

- [SearXNG Search API](https://docs.searxng.org/dev/search_api.html)
- [Ollama Structured Outputs](https://docs.ollama.com/capabilities/structured-outputs)
- [Qwen3-VL](https://ollama.com/library/qwen3-vl)
