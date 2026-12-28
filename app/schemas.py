"""HTTP request validation for the collection and product lookup."""

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, StringConstraints, field_validator, model_validator

from .artwork import validate_cover
from .identifiers import normalize_code, normalize_gtin
from .lookup import canonical_platform

Kind = Literal["game", "console", "accessory", "bundle"]
Status = Literal["owned", "wishlist"]
IdentifierType = Literal["ean13", "upc", "gtin", "disc_serial", "model_code", "manufacturer_product_code"]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
NonNegativeInt = Annotated[int, Field(ge=0, le=2_147_483_647, strict=True)]


class InputModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProductInput(InputModel):
    kind: Kind
    title: Title
    platform: ShortText | None = None
    edition: ShortText | None = None
    region: ShortText | None = None
    packaging_language: ShortText | None = None
    game_language: ShortText | None = None
    release_year: Annotated[int, Field(ge=1950, le=2100, strict=True)] | None = None
    publisher: ShortText | None = None
    manufacturer: ShortText | None = None
    model_code: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)] | None = None
    factory_storage_gb: NonNegativeInt | None = None
    igdb_id: NonNegativeInt | None = None
    cover_path: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] | None = None

    @field_validator("cover_path")
    @classmethod
    def valid_cover(cls, value):
        return validate_cover(value)

    @field_validator("platform")
    @classmethod
    def normalize_platform(cls, value):
        return canonical_platform(value) if value else None

    @field_validator("model_code")
    @classmethod
    def normalize_model(cls, value):
        return normalize_code(value) if value else None


class ItemInput(InputModel):
    status: Status = "owned"
    has_disc: bool | None = None
    has_box: bool | None = None
    has_manual: bool | None = None
    manual_not_applicable: bool = False
    from_bundle: bool = False
    barcode_not_applicable: bool = False
    condition: ShortText | None = None
    serial_number: ShortText | None = None
    production_code: ShortText | None = None
    current_storage_gb: NonNegativeInt | None = None
    purchase_price_grosz: NonNegativeInt | None = None
    purchase_date: date | None = None
    notes: Annotated[str, StringConstraints(max_length=10000)] | None = None
    wishlist_links: list[HttpUrl] = Field(default_factory=list, max_length=10)

    @field_validator("wishlist_links")
    @classmethod
    def validate_wishlist_links(cls, links):
        if any(link.username is not None or link.password is not None for link in links):
            raise ValueError("Usuń dane logowania z adresu oferty.")
        return list(dict.fromkeys(links))


class IdentifierInput(InputModel):
    type: IdentifierType
    value: ShortText
    source_url: HttpUrl | None = None
    verified: bool = False


class SourceInput(InputModel):
    url: HttpUrl
    title: Title | None = None
    notes: Annotated[str, StringConstraints(max_length=2000)] | None = None


class CreateItem(InputModel):
    draft_id: Annotated[int, Field(gt=0, strict=True)] | None = None
    product: ProductInput | None = None
    product_id: Annotated[int, Field(gt=0, strict=True)] | None = None
    item: ItemInput = Field(default_factory=ItemInput)
    identifiers: list[IdentifierInput] = Field(default_factory=list, max_length=30)
    sources: list[SourceInput] = Field(default_factory=list, max_length=20)
    confirmed_gtin: Annotated[str, StringConstraints(strip_whitespace=True, max_length=14)] | None = None

    @model_validator(mode="after")
    def check_product(self):
        if (self.product is None) == (self.product_id is None):
            raise ValueError("Podaj nowy produkt albo ID istniejącego produktu.")
        if self.product_id is not None and (self.identifiers or self.sources):
            raise ValueError("Nie nadpisuj danych istniejącego produktu podczas dodawania kopii.")
        if self.confirmed_gtin is not None:
            if self.product_id is None or self.item.from_bundle or self.item.barcode_not_applicable:
                raise ValueError("Potwierdzenie kodu dotyczy istniejącego wydania poza zestawem.")
            normalize_gtin(self.confirmed_gtin)
        return self


class EditItem(InputModel):
    product: ProductInput | None = None
    item: ItemInput | None = None
    identifiers: list[IdentifierInput] | None = Field(default=None, max_length=30)


class GtinInput(InputModel):
    gtin: Annotated[str, StringConstraints(strip_whitespace=True, max_length=14)]

    @field_validator("gtin")
    @classmethod
    def valid_gtin(cls, value):
        normalize_gtin(value)
        return value


class DraftInput(GtinInput):
    title: Title | None = None
    platform: ShortText | None = None
    preview: Annotated[str, StringConstraints(max_length=350_000)] | None = None


class BindGtin(GtinInput):
    replace_product_ids: list[Annotated[int, Field(gt=0, strict=True)]] = Field(
        default_factory=list, max_length=100
    )


class LookupBody(InputModel):
    name: str = Field(default="", max_length=160)
    platform: str = Field(default="", max_length=160)
    brand: str = Field(default="", max_length=160)
    gtin: str = Field(default="", max_length=14)
    model_code: str = Field(default="", max_length=40)
    disc_code: str = Field(default="", max_length=40)
    online: bool = False


class ValuationBody(InputModel):
    pricecharting_id: Annotated[str, StringConstraints(pattern=r"^[0-9]{1,16}$")] | None = None
