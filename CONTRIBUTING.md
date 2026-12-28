# Contributing to GameVault

By submitting a code contribution, you agree to make it available under the project's [MIT License](LICENSE). Credit third-party assets and include their licence terms.

## Project layout

| Path | Responsibility |
| --- | --- |
| `app/main.py`, `app/schemas.py` | HTTP routes, request limits and typed payloads |
| `app/db.py`, `app/backup.py` | SQLite schema, transactions, migrations and snapshots |
| `app/catalog.py`, `app/identifiers.py` | Reference matches, online results and GTIN validation |
| `app/vision.py`, `app/ollama.py` | Local barcode decoding and optional label recognition |
| `app/artwork.py`, `app/covers.py` | Artwork host restrictions and release matching |
| `app/static/` | English and Polish UI, shared cards and themes |
| `deploy/` | Access gateway, encrypted backup script and systemd units |

A release can have multiple copies. A change to a release affects every copy. Keep copy-specific data out of public responses. Add a regression test for changes to permissions, identification or migrations. Use fictional data and mocked providers in tests.

## Run without Docker

Use Python 3.13 for the same environment as the Docker image. Set up a virtual environment at the project root.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

On Windows PowerShell, activate with `.\.venv\Scripts\Activate.ps1` or run `.\.venv\Scripts\python.exe` directly. The default database path is `data/gamevault.sqlite3`. Set `DATA_DIR` to store it elsewhere.

## Tests

```bash
python -m unittest discover -s tests -v
```

The test suite uses temporary SQLite databases, sample barcodes, and mocked HTTP responses. It measures application behaviour independently of live search providers. Run it in Docker with the following commands.

```bash
docker compose build gamevault
docker compose run --rm --no-deps -v "$(pwd)/tests:/app/tests:ro" gamevault python -m unittest discover -s tests -v
```

With Chrome and Node.js installed, exercise the mobile edit flow, an actual generated UPC-A image and the public wishlist.

```bash
ruff check app tests tools
ruff format --check app tests tools
python -m tests.browser_smoke
for script in app/static/*.js; do node --check "$script"; done
```

On Linux, run `bash tests/stack.sh` with Docker Compose, OpenSSL, age and flock installed. The test creates a short-lived internal network and a separate volume. It checks anonymous and authenticated access, encrypts and decrypts a test backup and removes its own stack.

## Standalone gallery demo

Run `python tools/build_demo.py` after changing the gallery template, shared styles, fonts, translations or cards. The generator combines these assets with the fictional catalogue in `demo/preview.js`. Check the generated `demo/index.html` in a browser and publish only that file at the root of the Pages branch. The demo has no account or backend.

## Release checks

Run `python tools/package.py` in a Git checkout. It writes `dist/GameVault-source.zip` from the working tree, including new files that pass the path checks. Review the file list and contents before distributing it. Packaging excludes Git history. Changing the visibility of an existing repository publishes its previous commits too.

When adding an asset or directory, review the packaging rules and the Docker build context. Keep credentials, deployment overrides and collection exports out of Git. The packaging check only looks for a few key formats and unexpected paths. It cannot replace a review of the history.

## Experimental command-line lookup

The separate research CLI uses SearXNG and Ollama. The web form uses the [catalogue workflow](guide/catalogue.md).

```bash
python -m app.lookup --gtin 5035224064908 --ollama-url http://OLLAMA_IP:11434
python -m app.lookup --brand Sony --name "PlayStation 5" --model-code CFI-1016A --ollama-url http://OLLAMA_IP:11434
python -m app.lookup --name "Need for Speed ProStreet" --platform PS2 --ollama-url http://OLLAMA_IP:11434
```

Use `--searxng-url`, `--ollama-url`, and `--ollama-model` or the environment variables `SEARXNG_URL`, `OLLAMA_URL`, and `OLLAMA_MODEL`. Compose reads `.env`. The Python CLI reads the process environment.

In the experimental CLI, `exact` means a source contains the identifier and supports the product name and platform where applicable. `probable` means there is partial evidence, and `unrecognized` covers missing evidence, conflicts, or unavailable services. Review sources before relying on a match for edition, language, or authenticity.

After configuring the services, run the experimental resolver benchmark.

```bash
python -m app.benchmark --cases /path/to/cases.json --ollama-url http://OLLAMA_IP:11434
```

Supply your own JSON array of test cases. Each case has a request and an expected result with kind, platform and acceptable titles. Keep any personal fixtures outside the repository. To benchmark the local HTTP route, replace the Ollama option with `--gamevault-url http://127.0.0.1:8000`. Add `--online` to include configured providers.
