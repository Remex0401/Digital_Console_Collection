# Collection guide

## Add a copy from photos

1. Select **Skanuj kod**, then **Zrób zdjęcie** or **Wybierz zdjęcia**. Use **Dodaj ręcznie** to skip this step.
2. Photograph the barcode on the game box or the **MODEL / MODEL NO.** label on the hardware.
3. ZXing automatically scans the photos on the GameVault server and shows the digits it reads. GameVault checks the local catalogue when it finds one code. If it finds several, select the code from the correct package. To read a hardware label with Ollama, use **Odczytaj etykietę przez AI**.
4. If the code has no local match, select **Sprawdź online** to search online or **Szukaj po nazwie** to search by title. Select a result to fill the form, check the details, and save. You can save a copy from a bundle even if it has no barcode.

The active EAN stays visible while you search by title. Select **Powiąż kod z tym wydaniem** to use it for subsequent scans. Local results show existing copies and let you correct the assignment without adding a copy. Use **Odłóż do uzupełnienia** to keep an EAN as a draft, or **Zapisz i skanuj następny** to start a new form after saving.

The app accepts up to four JPEG, PNG, or WebP photos per request, with a limit of 12 MB and 40 megapixels per file and 32 MB per request. GameVault validates the format and EXIF orientation. It resizes images and removes metadata before sending them to the optional local model. AI label readings are suggestions.

## Correct a saved copy

Open **Do uzupełnienia** and select **Gry bez EAN/UPC**. Open a card and use **Skanuj kod do tego wydania**. Compare the digits with the box, choose **Przypisz** and save. This updates the shared release without creating a second copy. If another release already has the code, review the conflict through the scan workflow before moving it.

- Use **Na egzemplarzu nie ma kodu EAN/UPC** for a copy that genuinely has no retail code. Bundle copies and copies marked this way stay out of the missing barcode filter. The checkbox does not remove codes already attached to the shared release.
- **Sprawdź kod** shows unverified identifiers. A game with an unverified EAN belongs here even though its barcode field is populated.
- Use **Sprzęt bez modelu** to find hardware with no model number. A model identifies a product line. Store the serial number only on the private copy.
- **Język opakowania** describes the printed box. **Język gry** describes localisation in the game. A Polish translation can ship in a Danish box. Select **Nieustalony** when filtering for missing packaging details.

## Find and share offers

Set the status to **Lista życzeń**. The Allegro and OLX shortcuts prepare a search from the release name, platform, edition, model and packaging language. Clicking a shortcut opens the marketplace. No account or purchase details are included. Check the listing photos yourself, then paste up to ten public URLs, one per line. Only saved URLs appear on the public wishlist.

The wishlist has filters for packaging language and **Z ofertą** or **Bez oferty**. Use **Kopiuj link** to share the full list. Selecting **Już mam** and saving moves a copy to the collection. Its links stay in the private record. The public gallery omits them.

## Covers and hardware photos

While a batch is running, the button shows how many releases have been checked. The default single-process server accepts one cover job and one AI label job at a time.

**Pobierz brakujące okładki** fills empty cover slots across the collection using the game title and platform. It uses GameTDB for PS3 and Libretro for supported platforms such as PS1, PS2, PSP and Wii. No API credentials are required. The artwork can come from another regional edition. Covers already saved to a release and photos uploaded for individual copies are preserved.

Selecting an IGDB result with a cover fills in its cover URL. You can also paste a direct IGDB cover URL into **Adres okładki lub zdjęcia katalogowego** under **Więcej danych wydania** for an existing release. Adding or removing a cover changes the release shared by its copies. The app lists artwork credits under **O stronie**. Cards use category icons when artwork is unavailable.

For a saved game, **Znajdź okładkę** previews catalogue matches even without IGDB. If you have just changed the title or packaging language, save it first. Polish packaging favours Polish artwork when available. Choose a preview and save the release to apply it. **Błąd zdjęcia** indicates that an image failed to load.

**Użyj własnego zdjęcia** immediately saves a resized JPEG to the copy and publishes a thumbnail. Check the image for private text before uploading it. Your photo takes priority over catalogue artwork. Removing it brings back the release cover.

## Reference catalogue

Bundled barcode and model records live in [app/reference_catalog.json](../app/reference_catalog.json). For a standalone install, set `REFERENCE_CATALOG_PATH` to an edited copy of this file and restart GameVault. With Compose, mount the edited file read-only at `/app/app/reference_catalog.json` in a local override and recreate the container. Include the source for each entry.

## Configure online lookup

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

## Optional Ollama setup

Barcode scanning and regular catalogue lookup run without Ollama. For label recognition, set `OLLAMA_URL` to the private API address reachable from GameVault. Set `OLLAMA_MODEL` if you use a model other than the default. On the machine running Ollama:

```bash
ollama pull qwen3-vl:8b
ollama list
curl -fsS http://127.0.0.1:11434/api/tags
```

Keep the Ollama API on a private network. If you also use Open WebUI, configure GameVault with the Ollama API address. After a request, `ollama ps` shows which model is running.

## PriceCharting valuations

With a paid PriceCharting subscription that includes API access, set `PRICECHARTING_API_TOKEN` in the server's private `.env` and run `docker compose up -d --build gamevault`. For a standalone install, set the same variable in the application's environment before restarting. Keep the token on the server. The integration is intended for private use under the [PriceCharting API terms](https://www.pricecharting.com/api-documentation).

Open a saved copy and select **Sprawdź cenę**. GameVault first looks up a saved EAN or UPC. If it cannot confirm the match, it searches using the release's public catalogue details and lets you choose a PriceCharting entry. Check the region and edition before using the price of a selected entry.

The table shows loose, complete in box, sealed, graded, box only, and manual only prices where available. To highlight your copy's variant, use the three fields under **Kompletność zestawu**. Prices are shown in USD and, when available, converted to PLN at the latest published [NBP average USD rate](https://api.nbp.pl/en.html). PriceCharting responses are cached in memory for up to one hour. Prices aren't written to the collection or exported.

## Further reading

- [SearXNG Search API](https://docs.searxng.org/dev/search_api.html)
- [UPCitemdb API](https://upcitemdb.com/api)
- [IGDB API](https://api-docs.igdb.com/)
- [Ollama structured outputs](https://docs.ollama.com/capabilities/structured-outputs)
- [Qwen3-VL on Ollama](https://ollama.com/library/qwen3-vl)
