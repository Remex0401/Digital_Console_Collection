# Digital Console Collection (GameVault)

GameVault is a self-hosted catalogue for physical games, consoles, and accessories, with a focus on PlayStation. It uses FastAPI, SQLite, and a responsive web interface.

- Scan EAN and UPC barcodes from photos with ZXing-C++. Search by barcode, title, disc code, or hardware model number.
- Use the local catalogue offline. Configure SearXNG, UPCitemdb, or IGDB for online results. Ollama is optional and can read hardware labels from photos.
- Track releases separately from owned or wishlisted copies. A release stays in the catalogue after its last copy is removed.
- Display game covers and reference photos, edit catalogue entries, and export a CSV or a consistent SQLite backup.

## Run with Docker Compose

Install Docker Engine and the Compose plugin, then run these commands from the repository:

```bash
docker compose up -d --build gamevault
docker compose ps gamevault
curl -fsS http://127.0.0.1:8000/api/health
```

Open `http://127.0.0.1:8000` on the Docker host. By default, GameVault listens on loopback. To open it from another computer through SSH, run this command on that computer and visit `http://localhost:8000`:

```bash
ssh -L 8000:127.0.0.1:8000 USER@DOCKER_HOST
```

Open `/` to browse the gallery or `/admin` to manage the collection. The application has no built-in sign-in. Anyone who can reach the backend directly can read the entire database, change the collection and invoke the AI service. Keep the backend private and install the gateway before sharing the gallery.

SQLite lives in the `gamevault-data` volume at `/data/gamevault.sqlite3`. Rebuilding the image preserves this volume. Use `docker compose down` to stop the stack while keeping the data. The `-v` flag removes named volumes.

### Run behind an authenticated gateway

The production overlay in `deploy/compose.auth.yaml` publishes only Nginx. Use a recent Docker Compose v2 with support for `!reset`. Terminate HTTPS at a trusted proxy or tunnel before the gateway. Restrict HTTP access to that private connection. Basic Auth requires transport encryption to protect the credentials.

On a new Linux host, run the following as root in the project directory. Install the configuration before publishing a hostname. The password prompt requires `htpasswd` from apache2-utils.

```bash
install -d -m 700 /etc/gamevault
install -m 644 deploy/nginx.conf /etc/gamevault/nginx.conf
install -m 644 deploy/compose.auth.yaml /etc/gamevault/compose.auth.yaml
ln -s /etc/gamevault/compose.auth.yaml compose.override.yaml
docker pull nginx:stable-bookworm
htpasswd -B -c /etc/gamevault/htpasswd gamevault
chgrp "$(docker run --rm --entrypoint id nginx:stable-bookworm -g nginx)" /etc/gamevault/htpasswd
chmod 640 /etc/gamevault/htpasswd
```

Keep `APP_BIND=127.0.0.1` in `.env`. Set `GATEWAY_BIND` to the private interface used by the HTTPS proxy. Use `docker compose up -d --build --wait gamevault gateway` for deployments, including after a restore. Check `docker compose ps` to confirm that only the gateway publishes a host port. For password changes, run `htpasswd -B /etc/gamevault/htpasswd gamevault`, reapply the file ownership and mode above, then recreate the gateway so the bind mount uses the new file.

The gallery at `/` and the wishlist at `/wishlist` are both public. Each list shows a release once. Use **Kopiuj link** on the wishlist to share its permanent URL. Visitors can see titles, platforms, product types and artwork. Keep personal information out of titles and platform names. Copy details, original photos, notes, prices and serial numbers stay private.

To display your own game cover, open the saved game in `/admin`, upload the photo and select **Udostępnij jako okładkę**. Review the picture before sharing. The public thumbnail has a maximum edge of 480 pixels and takes priority over catalogue artwork. **Ukryj okładkę** revokes its URL immediately. Replacing or deleting the photo also revokes the URL. Hardware and draft photos stay private.

After deployment, verify that anonymous GET requests to `/`, `/wishlist`, `/api/gallery`, `/api/gallery?status=wishlist`, published `/api/gallery/covers/{token}` thumbnails and the gallery assets return 200. Expect 401 for `/admin`, all other API routes (including CSV and SQLite) and all writes. Use **Zaloguj** to open the full application over HTTPS. Browsers can cache Basic Auth credentials. **Podgląd publiczny** changes views without signing out. On a shared device, use a private browser session and close all private windows afterwards.

### Back up and restore

Open **Ustawienia** and select **Kopia bazy SQLite** to download a consistent SQLite snapshot, including transactions committed to the WAL. The backup contains private collection data, including any saved serial numbers. It includes cover URLs, pending drafts, and photos explicitly saved to copies. Uploaded scan photos are used for identification and discarded.

To restore `gamevault-backup.sqlite3` on a new host with an empty volume, place the backup in the repository directory and run:

```bash
docker compose build gamevault
docker compose run --rm --no-deps --user root \
  -v "$(pwd)/gamevault-backup.sqlite3:/backup.sqlite3:ro" gamevault \
  sh -c 'test ! -e /data/gamevault.sqlite3 && cp /backup.sqlite3 /data/gamevault.sqlite3 && chown gamevault:gamevault /data/gamevault.sqlite3'
docker compose up -d gamevault
```

The restore command stops if the destination database already exists. Before restoring on a server that has an existing collection, back up that collection separately. After a restore, check the collection count and a few individual records.

### Configure online lookup

For a new configuration, copy `.env.example` to `.env`. To start the bundled SearXNG service, set `SEARXNG_SECRET` to a random value, for example the output of `openssl rand -hex 32`, and run:

```bash
docker compose --profile lookup up -d --build
docker compose ps
```

GameVault reaches the bundled SearXNG instance at `http://searxng:8080`. If you already run SearXNG, set `SEARXNG_URL` to an address reachable from the GameVault container and start just the `gamevault` service. Keep the SearXNG port on a private network or use an SSH tunnel.

To verify the bundled service from the Docker host:

```bash
curl -G 'http://127.0.0.1:8080/search' \
  --data-urlencode 'q="5035224064908"' \
  --data-urlencode 'format=json'
```

Optional catalogue sources:

- Set `UPCITEMDB_ENABLED=1` to look up EAN and UPC codes in UPCitemdb.
- Set `IGDB_CLIENT_ID` and a valid `IGDB_ACCESS_TOKEN` to look up games by name in IGDB. Results can include cover art.

GameVault queries online sources when you select **Sprawdź online**. For EAN lookups it sends the public barcode. Serial numbers belong in the private copy details. An online result is a suggestion you can review before saving.

### Add a copy from photos

1. Select **Skanuj kod**, then **Zrób zdjęcie** or **Wybierz zdjęcia**. Use **Dodaj ręcznie** to skip this step.
2. Photograph the barcode on the game box or the **MODEL / MODEL NO.** label on the hardware.
3. ZXing automatically scans the photos on the GameVault server and shows the digits it reads. GameVault checks the local catalogue when it finds one code. If it finds several, select the code from the correct package. To read a hardware label with Ollama, use **Odczytaj etykietę przez AI**.
4. If the code has no local match, select **Sprawdź online** to search online or **Szukaj po nazwie** to search by title. Select a result to fill the form, check the details, and save. You can save a copy from a bundle even if it has no barcode.

The active EAN stays visible while you search by title. Select **Powiąż kod z tym wydaniem** to use it for subsequent scans. Local results show existing copies and let you correct the assignment without adding a copy. Use **Odłóż do uzupełnienia** to keep an EAN as a draft, or **Zapisz i skanuj następny** to start a new form after saving.

The app accepts up to four JPEG, PNG, or WebP photos per request, with a limit of 12 MB and 40 megapixels per file and 32 MB per request. GameVault validates the format and EXIF orientation. It resizes images and removes metadata before sending them to the optional local model. AI label readings are suggestions.

### Covers and hardware photos

**Pobierz brakujące okładki** fills empty cover slots across the collection using the game title and platform. It uses GameTDB for PS3 and Libretro for supported platforms such as PS1, PS2, PSP and Wii. No API credentials are required. The artwork can come from another regional edition. Covers already saved to a release and photos uploaded for individual copies are preserved.

Selecting an IGDB result with a cover fills in its cover URL. You can also paste a direct IGDB cover URL into **Adres okładki lub zdjęcia katalogowego** under **Więcej danych wydania** for an existing release. Adding or removing a cover changes the release shared by its copies. The app includes reference photos for selected hardware models and lists their sources and licences below the collection. Cards use category icons when artwork is unavailable.

In a saved copy, **Użyj własnego zdjęcia** stores an EXIF-free JPEG thumbnail in SQLite and displays it on that copy's card. Removing it brings back the catalogue artwork. With IGDB configured, **Znajdź okładkę** also lets you fill in an existing release's cover without changing its identifiers.

### Reference catalogue

Bundled barcode and model records live in [app/reference_catalog.json](app/reference_catalog.json). For a standalone install, set `REFERENCE_CATALOG_PATH` to an edited copy of this file and restart GameVault. With Compose, mount the edited file read-only at `/app/app/reference_catalog.json` in a local override and recreate the container. Include the source for each entry.

### PriceCharting valuations

With a paid PriceCharting subscription that includes API access, set `PRICECHARTING_API_TOKEN` in the server's private `.env` and run `docker compose up -d --build gamevault`. For a standalone install, set the same variable in the application's environment before restarting. Keep the token on the server. The integration is intended for private use under the [PriceCharting API terms](https://www.pricecharting.com/api-documentation).

Open a saved copy and select **Sprawdź cenę**. GameVault first looks up a saved EAN or UPC. If it cannot confirm the match, it searches using the release's public catalogue details and lets you choose a PriceCharting entry. Check the region and edition before using the price of a selected entry.

The table shows loose, complete in box, sealed, graded, box only, and manual only prices where available. To highlight your copy's variant, use the three fields under **Kompletność zestawu**. Prices are shown in USD and, when available, converted to PLN at the latest published [NBP average USD rate](https://api.nbp.pl/en.html). PriceCharting responses are cached in memory for up to one hour. Prices aren't written to the collection or exported.

### Optional Ollama setup

Barcode scanning and regular catalogue lookup run without Ollama. For label recognition, set `OLLAMA_URL` to the private API address reachable from GameVault. Set `OLLAMA_MODEL` if you use a model other than the default. On the machine running Ollama:

```bash
ollama pull qwen3-vl:8b
ollama list
curl -fsS http://127.0.0.1:11434/api/tags
```

Keep the Ollama API on a private network. If you also use Open WebUI, configure GameVault with the Ollama API address. After a request, `ollama ps` shows which model is running.

## Run without Docker

Use Python 3.12 or later:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

On Windows PowerShell, activate with `.\.venv\Scripts\Activate.ps1` or run `.\.venv\Scripts\python.exe` directly. The default database path is `data/gamevault.sqlite3`. Set `DATA_DIR` to store it elsewhere.

### Experimental command-line lookup

The separate research CLI uses SearXNG and Ollama. The web form uses the catalogue workflow described above.

```bash
python -m app.lookup --gtin 5035224064908 --ollama-url http://OLLAMA_IP:11434
python -m app.lookup --brand Sony --name "PlayStation 5" --model-code CFI-1016A --ollama-url http://OLLAMA_IP:11434
python -m app.lookup --name "Need for Speed ProStreet" --platform PS2 --ollama-url http://OLLAMA_IP:11434
```

Use `--searxng-url`, `--ollama-url`, and `--ollama-model` or the environment variables `SEARXNG_URL`, `OLLAMA_URL`, and `OLLAMA_MODEL`. Compose reads `.env`. The Python CLI reads the process environment.

In the experimental CLI, `exact` means a source contains the identifier and supports the product name and platform where applicable. `probable` means there is partial evidence, and `unrecognized` covers missing evidence, conflicts, or unavailable services. Review sources before relying on a match for edition, language, or authenticity.

## Tests

```bash
python -m unittest discover -s tests -v
```

The test suite uses temporary SQLite databases, sample barcodes, and mocked HTTP responses. The tests verify application behaviour without measuring the coverage or accuracy of live search providers. To run the suite in Docker:

```bash
docker compose build gamevault
docker compose run --rm --no-deps -v "$(pwd)/tests:/app/tests:ro" gamevault python -m unittest discover -s tests -v
```

To run the experimental resolver benchmark after configuring the services:

```bash
python -m app.benchmark --ollama-url http://OLLAMA_IP:11434
```

The benchmark uses ten public cases in `tests/reference_cases.json`. It reports title and platform matches, confirmed models, incorrect results, missed matches, service failures, median latency, and 95th-percentile latency.

Measure the same route as the web app with `python -m app.benchmark --gamevault-url http://127.0.0.1:8000`. Add `--online` to include configured providers. Use `--cases` with a reviewed fixture to measure regional and disc-code matches.

## Roadmap

- Test on a wider sample of physical releases and hardware models.
- Add PWA support.
- Exercise backup restoration on a separate host and test private access on mobile devices.

## Further reading

- [SearXNG Search API](https://docs.searxng.org/dev/search_api.html)
- [UPCitemdb API](https://upcitemdb.com/api)
- [IGDB API](https://api-docs.igdb.com/)
- [Ollama structured outputs](https://docs.ollama.com/capabilities/structured-outputs)
- [Qwen3-VL on Ollama](https://ollama.com/library/qwen3-vl)
