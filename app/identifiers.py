"""Product identifiers. Never interpret an unknown serial or QR payload as a GTIN."""

import re


def normalize_gtin(value: str) -> str:
    """Validate GTIN-8/12/13/14 and return its 14-digit representation."""
    value = value.strip()
    if not re.fullmatch(r"[0-9]{8}|[0-9]{12,14}", value):
        raise ValueError("GTIN musi mieć 8, 12, 13 lub 14 cyfr ASCII.")
    checksum = sum(int(digit) * (3 if i % 2 == 0 else 1)
                   for i, digit in enumerate(reversed(value[:-1])))
    if (-checksum) % 10 != int(value[-1]):
        raise ValueError("Niepoprawna cyfra kontrolna GTIN.")
    return value.zfill(14)


def normalize_code(value: str) -> str:
    """Only use on an explicitly selected model or disc code, not unknown input."""
    value = value.strip().upper()
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9 ._-]{1,39}", value):
        raise ValueError("Niepoprawny format oznaczenia produktu.")
    return value


def code_in_text(code: str, text: str) -> bool:
    """Match product codes with optional separators, not a prefix of another code."""
    chars = re.sub(r"[^A-Z0-9]", "", code.upper())
    pattern = r"(?<![A-Z0-9])" + r"[ ._-]*".join(chars) + r"(?![A-Z0-9])"
    return re.search(pattern, text.upper()) is not None


def gtin_in_text(gtin: str, text: str) -> bool:
    for token in re.findall(r"(?<!\d)[0-9]{8,14}(?!\d)", text):
        try:
            if normalize_gtin(token) == gtin:
                return True
        except ValueError:
            continue
    return False

