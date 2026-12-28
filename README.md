# GameVault

A self-hosted catalogue for physical games, consoles and accessories. Scan a box, check the exact release, and keep a private record of each copy. Share your collection or wishlist without sharing purchase details.

![GameVault in dark mode showing six sample consoles and accessories](guide/preview.png)

GameVault uses **FastAPI, SQLite and plain JavaScript**. The interface is in Polish. The core workflow runs locally with no API keys. Barcode scanning uses ZXing-C++. Online catalogues and a local vision model are optional.

## Try it locally

Run these commands from the project directory with Docker Engine and Docker Compose v2.

```bash
docker compose up -d --build --wait gamevault
curl -fsS http://127.0.0.1:8000/api/health
```

Open [the editor](http://127.0.0.1:8000/admin) and select **Skanuj kod** to scan a barcode or **Dodaj ręcznie** to enter a product. Check [the gallery](http://127.0.0.1:8000/) and [the wishlist](http://127.0.0.1:8000/wishlist) as you add items.

> [!WARNING]
> The local backend has no login. Anyone with direct access can change records and download the entire database. Keep it on loopback. Before sharing a URL, install the [authenticated gateway](guide/operations.md) behind HTTPS and verify the [access checklist](SECURITY.md).

Data lives in the `gamevault-data` volume. Use `docker compose down` to stop the stack. Adding `-v` deletes named volumes.

## What you can do

| Task | How it works |
| --- | --- |
| Identify a game | Read EAN/UPC from a photo, search by title or disc code and confirm the release. Save unresolved scans for later. |
| Catalogue hardware | Search by model number. Keep individual serial numbers and storage upgrades on the private copy. |
| Collect regional editions | Track packaging and in-game languages separately. Find missing barcodes, model numbers, artwork and offer links. |
| Share a wishlist | Filter by packaging language or offer availability. Share public links and photos with friends. |
| Protect the collection | Export a CSV, download a consistent SQLite snapshot or schedule encrypted backups with age. |

## Documentation

- [Using GameVault](guide/catalogue.md) covers scanning, corrections, wishlist links, artwork, SearXNG, IGDB, Ollama and optional valuations.
- [Deployment and recovery](guide/operations.md) covers Nginx, upgrades, scheduled backups and restoration.
- [Security and privacy](SECURITY.md) describes the trust boundary and public fields.
- [Development and testing](CONTRIBUTING.md) explains the project structure, test suites and source packaging.

## Limitations

The bundled catalogue is a small reference set. A valid barcode may have no match. A cover may come from a different region. Confirm the printing on your own box before marking a language or assigning a code. External artwork and provider availability can change.

## Project and licence

GameVault grew out of a personal PlayStation collection. Remex0401 defined the workflows and tested the app with physical games and hardware. OpenAI Codex assisted with implementation, testing and documentation.

The application code is available under the [MIT License](LICENSE). Third-party assets retain their own terms.

- Inter and Space Grotesk are distributed under the [SIL Open Font License](app/static/fonts/OFL.txt).
- The hardware photos have been resized and converted to WebP. Evan-Amos released the [PlayStation](https://commons.wikimedia.org/wiki/File:PlayStation-with-DualShock.png), [PS3 Slim](https://commons.wikimedia.org/wiki/File:PS3-slim-console.png), [Move](https://commons.wikimedia.org/wiki/File:Sony-PlayStation-Move-Controller.png) and [Sharp Shooter](https://commons.wikimedia.org/wiki/File:Sony-PlayStation-3-PS-Move-Sharp-Shooter.jpg) photos into the public domain.
- The [PS4 Slim by Kskhh](https://commons.wikimedia.org/wiki/File:Sony_PlayStation_4_Slim.jpg) and [PS5 and DualSense by Osh33m](https://commons.wikimedia.org/wiki/File:PlayStation_5_and_DualSense.jpg) thumbnails are distributed under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).
- Game artwork is loaded from external providers or supplied by the user. Anyone running a public gallery should check their rights to display those images.
