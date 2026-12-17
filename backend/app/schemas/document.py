import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    source_type: str
    source_url: str | None
    domain: str | None
    category: str | None
    tier: str | None
    published_at: date | None
    allowed_roles: list[str]
    is_truncated: bool
    status: str
    error_message: str | None
    chunk_count: int
    created_at: datetime
    indexed_at: datetime | None


class ChunkOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    document_id: uuid.UUID
    page_number: int
    chunk_index: int
    text: str
    char_start: int
    char_end: int
    token_estimate: int


class CorpusRow(BaseModel):
    """Satu baris data/seed/corpus_clean.jsonl. Field tak dikenal diabaikan."""

    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    id: str = Field(min_length=1)
    judul: str = Field(min_length=1, max_length=500)
    url_sumber: str = Field(min_length=1, max_length=2048)
    domain: str = Field(min_length=1, max_length=255)
    kategori: str = Field(min_length=1, max_length=64)
    tier: Literal["inti", "pendukung"]
    konten: str = Field(min_length=1)
    tanggal_publikasi: date | None = None
    terpotong_saat_scrape: bool
    peran_akses_usulan: str = Field(min_length=1)
    hash_konten: str = Field(min_length=8, max_length=64)

    @field_validator("tanggal_publikasi", mode="before")
    @classmethod
    def _blank_date_is_none(cls, value):
        return None if value in ("", None) else value


# --- Pengelolaan basis pengetahuan oleh admin (F-04) ---

CATEGORY_PATTERN = r"^[a-z0-9_]{2,64}$"


def _http_url(value: str | None) -> str | None:
    if value is None or not value.strip():
        return None
    value = value.strip()
    if not value.lower().startswith(("http://", "https://")):
        raise ValueError("harus diawali http:// atau https://")
    return value


class AdminDocument(DocumentOut):
    updated_at: datetime
    page_count: int = 0


class DocumentPagePreview(BaseModel):
    page_number: int
    chars: int
    preview: str


class AdminDocumentDetail(AdminDocument):
    pages: list[DocumentPagePreview]


class DocumentList(BaseModel):
    items: list[AdminDocument]
    total: int
    # Ringkasan status indeks seluruh basis pengetahuan (bukan hanya hasil saringan).
    status_counts: dict[str, int]
    categories: list[str]
    source_types: list[str]


class DocumentMeta(BaseModel):
    """Metadata yang diisi admin. Peran akses tidak diubah di sini: semua dokumen untuk mahasiswa ("publik"),
    sesuai cakupan dua peran (F-02)."""

    model_config = ConfigDict(str_strip_whitespace=True)

    title: str | None = Field(default=None, max_length=500)
    category: str = Field(pattern=CATEGORY_PATTERN)
    tier: Literal["inti", "pendukung"] = "inti"
    published_at: date | None = None
    source_url: str | None = Field(default=None, max_length=2048)

    @field_validator("source_url")
    @classmethod
    def _check_url(cls, value: str | None) -> str | None:
        return _http_url(value)


class UrlImport(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    url: str = Field(min_length=8, max_length=2048)
    title: str | None = Field(default=None, max_length=500)
    category: str = Field(pattern=CATEGORY_PATTERN)
    tier: Literal["inti", "pendukung"] = "inti"
    published_at: date | None = None


class DocumentUpdate(BaseModel):
    """Hanya field yang dikirim yang diubah. published_at dan source_url boleh dikosongkan (null)."""

    model_config = ConfigDict(str_strip_whitespace=True)

    title: str | None = Field(default=None, min_length=1, max_length=500)
    category: str | None = Field(default=None, pattern=CATEGORY_PATTERN)
    tier: Literal["inti", "pendukung"] | None = None
    published_at: date | None = None
    source_url: str | None = Field(default=None, max_length=2048)

    @field_validator("source_url")
    @classmethod
    def _check_url(cls, value: str | None) -> str | None:
        return _http_url(value)


class RefreshResult(BaseModel):
    document: AdminDocument
    changed: bool
