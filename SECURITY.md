# Security and privacy

GameVault is a single-owner application. Anyone who can reach the FastAPI backend directly can read and modify the database. All authenticated gateway users have the same permissions.

## Deployment checklist

- Keep the backend on loopback for local use. For sharing, install the [authenticated gateway](guide/operations.md#run-behind-an-authenticated-gateway) first. Terminate HTTPS at a trusted proxy. Restrict access to the gateway to that proxy or use a private tunnel. Avoid sending Basic Auth over a plain HTTP network.
- Check the effective Compose configuration after every upgrade. Only the gateway should publish a host port for GameVault. Keep unrelated containers off the backend network. Update the installed copies of both files from `deploy/` when upgrading the gateway.
- Use a unique password stored in a password manager. Limit login attempts at the edge where the client address is known. Browsers can retain Basic Auth credentials when switching back to the public gallery.
- Keep secrets, spreadsheets, exports, backups and private photos outside the checkout. Restrict access to configuration files and keep encrypted backups off the host. Test restoration in a separate empty volume.
- Review staged changes and history before publishing. Ignore rules have no effect on files already committed. Rotate any credentials that have been exposed.

## What visitors see

The public views show release titles, platforms, types, artwork and thumbnails for all saved copies. Wishlist entries can also show packaging languages and complete offer URLs. Anyone with a thumbnail URL can view the image. A thumbnail may reveal text printed on the photographed item. Check photos and links before saving. External image hosts receive requests from the visitor's browser.

The gateway protects notes, purchase details, serial number fields, original item photos, drafts, CSV exports, backups, lookup, scanning, AI and changes to records. Online search sends catalogue queries to configured providers. Label recognition sends resized images to the configured Ollama service.

## Verification

Check the following through the actual HTTPS gateway using a client without credentials.

| Route | Expected status |
| --- | --- |
| GET `/`, `/wishlist`, `/api/gallery`, `/api/gallery?status=wishlist` | 200 |
| GET `/admin`, `/app.js`, `/api/collection`, `/api/drafts` | 401 |
| GET `/api/backup.sqlite3`, `/api/export.csv` | 401 |
| POST to any API route, including uploads and AI | 401 |

Use an isolated installation with disposable data to test write permissions. Confirm a signed-in user can still open the admin panel and save a sample item. If the private routes are open, stop public access, review logs and assess possible exposure before reconnecting.

API clients should send JSON with a known content length up to 1 MiB. Photo uploads require multipart form data, a known content length up to 32 MiB and the header `X-GameVault-Upload: 1`. The header protects browser uploads against cross-site form submission. It is not a credential. Keep cross-origin access disabled.

## Reporting a problem

Contact the maintainer privately. Use GitHub private vulnerability reporting if enabled. Include the affected version, deployment mode and steps using synthetic data. Keep credentials, private links, logs, database files and personal photos out of public issues.
