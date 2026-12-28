# GameVault

A self-hosted catalogue for physical games, consoles and accessories. Scan a box, check the exact release, and keep a private record of each copy. Share your collection or wishlist without sharing purchase details.

GameVault uses **FastAPI, SQLite and plain JavaScript**. The interface supports English and Polish. The core workflow runs locally with no API keys. Barcode scanning uses ZXing-C++. Online catalogues and a local vision model are optional.

## Preview the gallery

Download [the standalone demo](demo/index.html) and open it in a browser. It includes three fictional games, original vector covers, a sample wishlist, the gallery filters, language selection and themes. It works offline and never connects to a GameVault server.

To host the demo on [GitHub Pages](https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site), copy only the demo file to the root of a dedicated Pages branch or a new repository as `index.html`. In **Settings → Pages**, choose **Deploy from a branch**, select that branch and `/(root)`, then save. Keep private repository history and collection data out of the public repository.

## Try it locally

Run these commands from the project directory with Docker Engine and Docker Compose v2.

```bash
docker compose up -d --build --wait gamevault
curl -fsS http://127.0.0.1:8000/api/health
```

Open [the editor](http://127.0.0.1:8000/admin) and select **Scan code** to scan a barcode or **Add manually** to enter a product. Check [the gallery](http://127.0.0.1:8000/) and [the wishlist](http://127.0.0.1:8000/wishlist) as you add items.

> [!WARNING]
> The local backend has no login. Anyone with direct access can change records and download the entire database. Keep it on loopback. Before sharing a URL, install the [authenticated gateway](guide/operations.md) behind HTTPS and verify the [access checklist](SECURITY.md).

A new installation starts with an empty collection and wishlist. Upload your own photos or use **Fetch missing covers** to look up game artwork by title and platform. GameVault follows your browser language and remembers changes made in **Settings** or the gallery footer.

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

A valid barcode may have no match. A cover may come from a different region. Confirm the printing on your own box before marking a language or assigning a code. External artwork and provider availability can change.

## Project and licence

GameVault grew out of a personal PlayStation collection. Remex0401 defined the workflows and tested the app with physical games and hardware. OpenAI Codex assisted with implementation, testing and documentation.

GameVault is distributed under the [MIT License](LICENSE). Inter and Space Grotesk retain their [SIL Open Font License](app/static/fonts/OFL.txt).
