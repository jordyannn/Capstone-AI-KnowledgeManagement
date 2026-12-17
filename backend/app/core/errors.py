"""Pesan galat validasi yang bisa dibaca pengguna.

Bawaan FastAPI mengembalikan galat validasi (422) sebagai daftar teknis ({"loc", "type", "msg"}), sehingga antarmuka
hanya bisa menampilkan "Terjadi kesalahan". Handler di main.py meringkasnya menjadi kalimat berbahasa Indonesia di
"detail", mis. "Email: format email tidak valid. Nama: minimal 2 karakter.", dan tetap menyertakan daftar aslinya
di "errors" untuk keperluan debug.
"""

FIELD_LABELS = {
    "email": "Email",
    "password": "Kata sandi",
    "current_password": "Sandi saat ini",
    "new_password": "Sandi baru",
    "full_name": "Nama",
    "title": "Judul",
    "url": "URL",
    "category": "Kategori",
    "tier": "Tingkat",
    "published_at": "Tanggal terbit",
    "source_url": "URL sumber",
    "description": "Deskripsi",
    "keywords": "Kata kunci",
    "question": "Pertanyaan",
    "message": "Pesan",
    "content": "Isi pesan",
    "role": "Peran",
    "method": "Metode login",
    "is_active": "Status aktif",
    "active": "Status aktif",
    "feedback": "Penilaian",
    "model": "Model",
    "conversation_id": "Percakapan",
    "limit": "Jumlah per halaman",
    "offset": "Posisi halaman",
    "q": "Pencarian",
    "status": "Status",
    "days": "Periode",
    "online": "Status online",
}

_CONTAINERS = {"body", "query", "path", "form", "header", "cookie"}


def field_label(loc: tuple | list) -> str:
    names = [str(p) for p in loc if isinstance(p, str) and p not in _CONTAINERS]
    name = names[-1] if names else ""
    return FIELD_LABELS.get(name) or (name.replace("_", " ").capitalize() if name else "Isian")


def _sentence_part(text: str) -> str:
    text = text.strip().rstrip(".")
    return text[:1].lower() + text[1:] if text[:2] != text[:2].upper() else text


def describe(error: dict) -> str:
    kind = error.get("type", "")
    ctx = error.get("ctx") or {}
    if kind == "missing":
        return "wajib diisi"
    if kind == "string_too_short":
        n = ctx.get("min_length", 1)
        return "wajib diisi" if n <= 1 else f"minimal {n} karakter"
    if kind == "string_too_long":
        return f"maksimal {ctx.get('max_length')} karakter"
    if kind in {"too_short", "too_long"}:
        return "jumlah isian tidak sesuai"
    if kind in {"literal_error", "enum"}:
        return "pilihan tidak dikenal"
    if kind == "string_pattern_mismatch":
        return "formatnya tidak sesuai"
    if kind in {"greater_than_equal", "greater_than"}:
        return f"minimal {ctx.get('ge', ctx.get('gt'))}"
    if kind in {"less_than_equal", "less_than"}:
        return f"maksimal {ctx.get('le', ctx.get('lt'))}"
    if kind == "value_error":
        # Pesan dari validator kita sendiri, mis. ValueError("Format email tidak valid.").
        text = str(ctx.get("error") or error.get("msg", ""))
        return _sentence_part(text.removeprefix("Value error, ")) or "tidak valid"
    if kind == "json_invalid":
        return "data tidak dapat dibaca"
    if kind.endswith("_parsing") or kind.endswith("_type"):
        return "formatnya tidak valid"
    return "tidak valid"


def validation_message(errors: list[dict], limit: int = 3) -> str:
    parts: list[str] = []
    for e in errors:
        part = f"{field_label(e.get('loc', ()))}: {describe(e)}"
        if part not in parts:
            parts.append(part)
    if not parts:
        return "Isian tidak valid."
    more = len(parts) - limit
    text = ". ".join(parts[:limit]) + "."
    return text + (f" (dan {more} isian lain)" if more > 0 else "")
