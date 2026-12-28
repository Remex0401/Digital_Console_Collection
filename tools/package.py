"""Build a source-only ZIP. Fail closed on unexpected files, symlinks or private data."""

import hashlib
import re
import subprocess
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Include only reviewed file types, even when running from a checkout with local data.
ALLOWED = re.compile(
    r"(?:\.dockerignore|\.env\.example|\.gitattributes|\.gitignore|Dockerfile|compose\.yaml"
    r"|requirements(?:-dev)?\.txt|ruff\.toml"
    r"|(?:README|SECURITY|CONTRIBUTING|LICENSE)\.md|LICENSE"
    r"|\.github/(?:workflows/test|dependabot)\.yml|guide/(?:[a-z-]+\.md|preview\.png)"
    r"|app/(?:[a-z_]+\.py|reference_catalog\.json)"
    r"|app/static/(?:[a-z-]+\.(?:js|css|html)|favicon\.svg|fonts/(?:fonts\.css|OFL\.txt|[a-z0-9-]+\.woff2))"
    r"|app/static/images/models/(?:ps1|ps3-slim|ps4-slim|ps5-disc|ps-move|sharp-shooter)\.webp"
    r"|deploy/(?:backup\.sh|gamevault-backup\.(?:service|timer)|compose\.auth\.yaml|nginx\.conf)"
    r"|searxng/settings\.yml|tests/(?:[a-z_]+\.py|reference_cases\.json|stack\.sh)|tools/package\.py)"
)


def contents(name):
    file = ROOT / name
    if not ALLOWED.fullmatch(name) or file.is_symlink() or file.resolve() != file:
        raise SystemExit(f"Review unexpected release path: {name}")
    data = file.read_bytes()
    if file.suffix in {".png", ".webp", ".woff2"}:
        return data
    text = data.decode("utf-8").replace("\r\n", "\n")
    if re.search(r"-----BEGIN (?:OPENSSH |RSA |EC )?PRIVATE KEY-----|AGE-SECRET-KEY-1[A-Z0-9]+", text):
        raise SystemExit(f"Private key marker in {name}")
    if name == ".env.example" and re.search(r"(?m)^\w*(?:SECRET|TOKEN|CLIENT_ID)=.+", text):
        raise SystemExit("Remove credentials from the environment template")
    return text.encode()


def main():
    if not (ROOT / ".git").exists():
        raise SystemExit("Run in a Git checkout so ignored files stay excluded.")
    raw = subprocess.check_output(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=ROOT
    )
    files = sorted(set(raw.decode().rstrip("\0").split("\0")))
    target = ROOT / "dist/GameVault-source.zip"
    target.parent.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as pending:
        path = Path(pending.name)
    try:
        with zipfile.ZipFile(path, "w") as archive:
            for name in files:
                if not (ROOT / name).exists() and not (ROOT / name).is_symlink():
                    continue  # Tracked deletion in the working tree
                entry = zipfile.ZipInfo(name)
                entry.create_system = 3
                entry.external_attr = 0o100644 << 16
                archive.writestr(entry, contents(name), compress_type=zipfile.ZIP_DEFLATED)
        with zipfile.ZipFile(path) as archive:
            if archive.testzip() or not {"README.md", "app/main.py", "SECURITY.md"} <= set(archive.namelist()):
                raise SystemExit("Incomplete archive")
            print(f"{len(archive.namelist())} files")
        path.replace(target)
    finally:
        path.unlink(missing_ok=True)
    print(target.name, hashlib.sha256(target.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
