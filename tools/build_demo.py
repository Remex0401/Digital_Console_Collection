"""Bundle the public GameVault gallery and fictional releases as a single offline page."""

import base64
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "app" / "static"
DEMO = ROOT / "demo"


def read(path):
    return path.read_text(encoding="utf-8").rstrip()


def data_uri(path, mime):
    data = path.read_bytes() if path.suffix == ".woff2" else read(path).encode("utf-8")
    return f"data:{mime};base64," + base64.b64encode(data).decode("ascii")


def build():
    html = read(STATIC / "gallery.html")
    logo = data_uri(STATIC / "favicon.svg", "image/svg+xml")
    fonts = STATIC / "fonts"
    font_css = re.sub(
        r'url\("([a-z0-9-]+\.woff2)"\)',
        lambda m: 'url("' + data_uri(fonts / m[1], "font/woff2") + '")',
        read(fonts / "fonts.css"),
    )
    styles = "\n".join([font_css, read(STATIC / "style.css"), ".gallery .login { background: var(--primary); }"])
    policy = (
        "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
        "img-src data:; font-src data:; base-uri 'none'; form-action 'none'"
    )
    head = f"""  <meta http-equiv="Content-Security-Policy" content="{policy}">
  <link rel="icon" href="{logo}" type="image/svg+xml">
  <script>{read(STATIC / "theme.js")}</script>
  <style>
{styles}
  </style>
  <!-- Font licences
{read(fonts / "OFL.txt")}
  -->
"""
    html = html[: html.index('  <link rel="icon"')] + head + html[html.index("</head>") :]
    html = html.replace('src="/favicon.svg"', f'src="{logo}"')
    html = html.replace('href="/"', 'href="?view=collection"').replace('href="/wishlist"', 'href="?view=wishlist"')
    html = html.replace(
        '<a class="login primary" href="/admin">Zaloguj</a>',
        '<span class="login primary">Demo</span>',
    )
    cards = read(STATIC / "cards.js").replace(
        'new URL("/wishlist", location.origin)', 'new URL("?view=wishlist", location.href)'
    )
    scripts = [read(STATIC / "lang.js"), cards, read(DEMO / "preview.js")]
    js = "\n".join(f"<script>\n{source}\n</script>" for source in scripts)
    html = html.replace("</body>", js + "\n</body>")
    if re.search(r'(?:href|src)="/|url\("(?!data:)|/api/|\bfetch\(', html):
        raise ValueError("The demo must be self-contained")
    return (
        html.replace("gamevault.language", "gamevault.demo.language").replace(
            "gamevault.theme", "gamevault.demo.theme"
        )
        + "\n"
    )


if __name__ == "__main__":
    (DEMO / "index.html").write_text(build(), encoding="utf-8", newline="\n")
