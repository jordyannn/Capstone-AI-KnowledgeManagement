"""Ekstraksi teks dokumen, dipakai ETL (load_pdfs) dan unggahan admin (F-04), supaya hasilnya sama.

PDF diekstrak per halaman untuk sitasi "dokumen + halaman". Markdown/teks biasa disimpan sebagai satu
halaman, sama seperti halaman web.
"""

import io
import re

# Halaman dengan teks lebih pendek dari ini (sampul, pemisah) tidak disimpan; nomor halaman tetap asli.
MIN_PAGE_CHARS = 40


class ExtractError(ValueError):
    """Isi file tidak bisa dipakai. Pesannya ditampilkan ke admin."""


def clean_text(text: str) -> str:
    text = text.replace("\x00", " ").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def pdf_pages(data: bytes) -> list[str]:
    """Teks tiap halaman PDF (urutan asli, termasuk halaman kosong)."""
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise ExtractError("PDF terkunci kata sandi. Unggah versi tanpa kunci.")
        return [clean_text(page.extract_text() or "") for page in reader.pages]
    except ExtractError:
        raise
    except (PdfReadError, ValueError, KeyError, TypeError) as exc:
        raise ExtractError("File bukan PDF yang valid atau rusak.") from exc


def numbered_pages(pages: list[str]) -> list[tuple[int, str]]:
    """(nomor halaman asli, teks) untuk halaman yang berisi teks."""
    return [(n, text) for n, text in enumerate(pages, start=1) if len(text) >= MIN_PAGE_CHARS]


def plain_text(data: bytes) -> str:
    """Isi file Markdown/teks (UTF-8). Sintaks Markdown dibiarkan: judul bagian (#) dipakai saat chunking."""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ExtractError("File teks harus berenkode UTF-8.") from exc
    return clean_text(text)
