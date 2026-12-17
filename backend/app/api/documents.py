"""Pengelolaan basis pengetahuan oleh admin/staf (F-04).

GET    /api/admin/documents                 daftar, saringan, dan ringkasan status indeks
GET    /api/admin/documents/{id}            detail beserta cuplikan tiap halaman
POST   /api/admin/documents/upload          unggah PDF/Markdown/teks + metadata (multipart)
POST   /api/admin/documents/url             impor satu halaman web resmi
PATCH  /api/admin/documents/{id}            ubah metadata
PUT    /api/admin/documents/{id}/file       ganti isi dokumen unggahan dengan file baru
POST   /api/admin/documents/{id}/refresh    ambil ulang isi halaman web dari URL sumbernya
POST   /api/admin/documents/{id}/reindex    index ulang
DELETE /api/admin/documents/{id}            hapus dokumen beserta potongan dan vektornya

Perubahan isi atau metadata membuat status kembali "pending": ingest worker meng-index-nya dalam beberapa
detik, dan layanan rag memperbarui indeks kata kuncinya sendiri (app/rag_service.py). Semua perubahan
dicatat di log audit (F-15).

Catatan: ETL (load_corpus, load_pdfs) tidak tahu dokumen yang dihapus di sini. Menjalankannya ulang akan
memasukkan lagi file/halaman yang masih ada di folder data.
"""

import hashlib
import logging
import re
import uuid
from pathlib import PurePath
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from pydantic import ValidationError
from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.support import require_staff
from app.core import audit
from app.core.config import get_settings
from app.core.db import get_db
from app.etl.extract import MIN_PAGE_CHARS, ExtractError, numbered_pages, pdf_pages, plain_text
from app.etl.web import FetchError, check_url, fetch_page, normalize_url
from app.models import Document, DocumentPage, User
from app.models.audit import DOC_ADD, DOC_DELETE, DOC_REINDEX, DOC_UPDATE
from app.models.document import ROLE_PUBLIC, STATUS_FAILED, STATUS_INDEXED, STATUS_PENDING
from app.schemas.document import (
    AdminDocument,
    AdminDocumentDetail,
    DocumentList,
    DocumentMeta,
    DocumentPagePreview,
    DocumentUpdate,
    RefreshResult,
    UrlImport,
)

log = logging.getLogger("documents")

router = APIRouter(prefix="/admin/documents", tags=["documents-admin"])

PDF_MAGIC = b"%PDF-"
TEXT_SUFFIXES = {".md", ".markdown", ".txt"}
# Sumber yang isinya halaman web: bisa diambil ulang dari URL-nya.
WEB_SOURCES = ("web", "seed")
# Istilah sumber di log audit, sama dengan saat dokumen ditambahkan ("unggah" / "url").
_AUDIT_SOURCE = {"upload": "unggah", "web": "url"}
FIELD_LABELS = {
    "title": "Judul",
    "category": "Kategori",
    "tier": "Tingkat",
    "published_at": "Tanggal terbit",
    "source_url": "URL sumber",
    "url": "URL",
}


# --- bantuan ---


def _get(db: Session, document_id: uuid.UUID) -> Document:
    document = db.get(Document, document_id)
    if document is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Dokumen tidak ditemukan.")
    return document


def _page_counts(db: Session, ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    if not ids:
        return {}
    rows = db.execute(
        select(DocumentPage.document_id, func.count()).where(DocumentPage.document_id.in_(ids)).group_by(DocumentPage.document_id)
    )
    return dict(rows.all())


def _out(db: Session, document: Document) -> AdminDocument:
    count = _page_counts(db, [document.id]).get(document.id, 0)
    return AdminDocument.model_validate(document).model_copy(update={"page_count": count})


def _validation_message(err: ValidationError) -> str:
    fields = []
    for e in err.errors():
        label = FIELD_LABELS.get(str(e["loc"][-1]) if e["loc"] else "", "Isian")
        if label not in fields:
            fields.append(label)
    return f"{', '.join(fields)} tidak valid."


def _domain(url: str | None) -> str | None:
    return (urlsplit(url).hostname or None) if url else None


def _same_hash(db: Session, content_hash: str, exclude: uuid.UUID | None = None) -> Document | None:
    q = select(Document).where(Document.content_hash == content_hash)
    if exclude is not None:
        q = q.where(Document.id != exclude)
    return db.scalar(q)


def _same_url(db: Session, url: str, exclude: uuid.UUID | None = None) -> tuple[uuid.UUID, str] | None:
    """Halaman web yang sudah ada dengan alamat yang sama (http/https, garis miring akhir, dan #fragmen diabaikan)."""
    target = normalize_url(url)
    rows = db.execute(
        select(Document.id, Document.title, Document.source_url).where(
            Document.source_type.in_(WEB_SOURCES), Document.source_url.is_not(None)
        )
    )
    for doc_id, title, source_url in rows:
        if doc_id != exclude and normalize_url(source_url) == target:
            return doc_id, title
    return None


def _conflict(message: str) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, message)


def _duplicate(document: Document) -> HTTPException:
    return _conflict(f'Isi yang sama sudah ada di basis pengetahuan: "{document.title}".')


def _read_upload(file: UploadFile) -> bytes:
    limit = get_settings().kb_upload_max_mb * 1024 * 1024
    data = file.file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE, f"Ukuran file melebihi batas {get_settings().kb_upload_max_mb} MB."
        )
    if not data:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "File kosong.")
    return data


def _extract(filename: str, data: bytes) -> list[tuple[int, str]]:
    """(nomor halaman, teks) dari file unggahan. Jenis ditentukan dari isi file, bukan hanya nama."""
    suffix = PurePath(filename or "").suffix.lower()
    try:
        if PDF_MAGIC in data[:1024]:
            pages = numbered_pages(pdf_pages(data))
            if not pages:
                raise ExtractError(
                    "Tidak ada teks yang bisa dibaca di PDF ini (kemungkinan hasil pindaian/gambar). "
                    "Unggah versi PDF yang teksnya bisa disalin."
                )
            return pages
        if suffix == ".pdf":
            raise ExtractError("File bukan PDF yang valid atau rusak.")
        if suffix not in TEXT_SUFFIXES:
            raise HTTPException(
                status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Format tidak didukung. Unggah PDF, Markdown (.md), atau teks (.txt)."
            )
        text = plain_text(data)
        if len(text) < MIN_PAGE_CHARS:
            raise ExtractError("Isi file terlalu pendek untuk dijadikan dokumen.")
        return [(1, text)]
    except ExtractError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc


def _title_from_filename(filename: str) -> str:
    stem = PurePath(filename or "dokumen").stem
    return re.sub(r"[_\-\s]+", " ", stem).strip()[:500] or "Dokumen tanpa judul"


def _set_pages(db: Session, document: Document, pages: list[tuple[int, str]]) -> None:
    """Ganti seluruh halaman dokumen. Potongan dan vektor lama dibersihkan worker saat index ulang."""
    db.execute(delete(DocumentPage).where(DocumentPage.document_id == document.id))
    db.expire(document, ["pages"])
    for number, text in pages:
        document.pages.append(DocumentPage(page_number=number, text=text))


def _queue(document: Document) -> None:
    document.status = STATUS_PENDING
    document.error_message = None


def _commit(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError as exc:  # dua unggahan isi yang sama pada saat bersamaan
        db.rollback()
        raise _conflict("Isi yang sama baru saja ditambahkan ke basis pengetahuan.") from exc


def _fetch(url: str):
    try:
        return fetch_page(url, get_settings().kb_url_domains)
    except FetchError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc


def _purge_vectors(document_id: uuid.UUID) -> None:
    """Hapus vektor dokumen di ChromaDB lewat layanan rag (backend tidak terhubung langsung ke Chroma).
    Dipanggil sebelum baris dokumen dihapus: bila gagal, dokumen tetap utuh dan bisa dicoba lagi."""
    try:
        r = httpx.post(f"{get_settings().rag_url}/purge", json={"document_id": str(document_id)}, timeout=30)
        r.raise_for_status()
    except httpx.HTTPError as exc:
        log.error("purge vektor %s gagal: %s", document_id, exc)
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Layanan pencarian tidak dapat dihubungi; dokumen belum dihapus. Coba lagi nanti."
        ) from exc


# --- endpoint ---


@router.get("", response_model=DocumentList)
def list_documents(
    q: str | None = Query(None, max_length=200),
    status_: str | None = Query(None, alias="status", pattern="^(pending|indexed|failed)$"),
    category: str | None = Query(None, max_length=64),
    source_type: str | None = Query(None, max_length=16),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    _: User = Depends(require_staff),
    db: Session = Depends(get_db),
) -> DocumentList:
    query = select(Document)
    if q and q.strip():
        pattern = "%" + re.sub(r"([\\%_])", r"\\\1", q.strip()) + "%"
        query = query.where(or_(Document.title.ilike(pattern, escape="\\"), Document.source_url.ilike(pattern, escape="\\")))
    if status_:
        query = query.where(Document.status == status_)
    if category:
        query = query.where(Document.category == category)
    if source_type:
        query = query.where(Document.source_type == source_type)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    docs = list(db.scalars(query.order_by(Document.updated_at.desc(), Document.id).limit(limit).offset(offset)))
    counts = _page_counts(db, [d.id for d in docs])
    status_counts = {STATUS_PENDING: 0, STATUS_INDEXED: 0, STATUS_FAILED: 0}
    status_counts.update(dict(db.execute(select(Document.status, func.count()).group_by(Document.status)).all()))
    return DocumentList(
        items=[AdminDocument.model_validate(d).model_copy(update={"page_count": counts.get(d.id, 0)}) for d in docs],
        total=total,
        status_counts=status_counts,
        categories=sorted(c for c in db.scalars(select(Document.category).distinct()) if c),
        source_types=sorted(s for s in db.scalars(select(Document.source_type).distinct()) if s),
    )


@router.get("/{document_id}", response_model=AdminDocumentDetail)
def get_document(document_id: uuid.UUID, _: User = Depends(require_staff), db: Session = Depends(get_db)) -> AdminDocumentDetail:
    document = _get(db, document_id)
    pages = [DocumentPagePreview(page_number=p.page_number, chars=len(p.text), preview=p.text[:300]) for p in document.pages]
    base = AdminDocument.model_validate(document).model_dump()
    return AdminDocumentDetail(**{**base, "page_count": len(pages)}, pages=pages)


@router.post("/upload", response_model=AdminDocument, status_code=status.HTTP_201_CREATED)
def upload_document(
    file: UploadFile = File(...),
    title: str = Form(""),
    category: str = Form(...),
    tier: str = Form("inti"),
    published_at: str = Form(""),
    source_url: str = Form(""),
    staff: User = Depends(require_staff),
    db: Session = Depends(get_db),
) -> AdminDocument:
    try:
        meta = DocumentMeta.model_validate(
            {"title": title or None, "category": category, "tier": tier or "inti",
             "published_at": published_at or None, "source_url": source_url or None}
        )
    except ValidationError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, _validation_message(exc)) from exc
    filename = file.filename or ""
    data = _read_upload(file)
    pages = _extract(filename, data)
    content_hash = hashlib.sha256(data).hexdigest()  # sama dengan app/etl/load_pdfs.py
    if (existing := _same_hash(db, content_hash)) is not None:
        raise _duplicate(existing)

    document = Document(
        title=meta.title or _title_from_filename(filename),
        source_type="upload",
        source_url=meta.source_url,
        domain=_domain(meta.source_url),
        category=meta.category,
        tier=meta.tier,
        published_at=meta.published_at,
        content_hash=content_hash,
        allowed_roles=[ROLE_PUBLIC],
        status=STATUS_PENDING,
    )
    for number, text in pages:
        document.pages.append(DocumentPage(page_number=number, text=text))
    db.add(document)
    db.flush()
    audit.record(db, DOC_ADD, staff, target_type="document", target_id=document.id,
                 detail={"judul": document.title, "sumber": "unggah", "file": filename[:200], "halaman": len(pages)})
    _commit(db)
    return _out(db, document)


@router.post("/url", response_model=AdminDocument, status_code=status.HTTP_201_CREATED)
def import_url(body: UrlImport, staff: User = Depends(require_staff), db: Session = Depends(get_db)) -> AdminDocument:
    try:
        url = check_url(body.url, get_settings().kb_url_domains)
    except FetchError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    if (same := _same_url(db, url)) is not None:
        raise _conflict(f'Halaman ini sudah ada di basis pengetahuan: "{same[1]}". Ambil ulang atau hapus dokumen itu.')
    page = _fetch(url)
    if page.url != url and (same := _same_url(db, page.url)) is not None:
        raise _conflict(f'Halaman ini sudah ada di basis pengetahuan: "{same[1]}". Ambil ulang atau hapus dokumen itu.')
    content_hash = hashlib.sha256(page.text.encode("utf-8")).hexdigest()
    if (existing := _same_hash(db, content_hash)) is not None:
        raise _duplicate(existing)

    document = Document(
        title=(body.title or page.title or page.url)[:500],
        source_type="web",
        source_url=page.url,
        domain=_domain(page.url),
        category=body.category,
        tier=body.tier,
        published_at=body.published_at or page.published_at,
        content_hash=content_hash,
        allowed_roles=[ROLE_PUBLIC],
        status=STATUS_PENDING,
    )
    document.pages.append(DocumentPage(page_number=1, text=page.text))
    db.add(document)
    db.flush()
    audit.record(db, DOC_ADD, staff, target_type="document", target_id=document.id,
                 detail={"judul": document.title, "sumber": "url", "url": page.url[:300]})
    _commit(db)
    return _out(db, document)


@router.patch("/{document_id}", response_model=AdminDocument)
def update_document(
    document_id: uuid.UUID, body: DocumentUpdate, staff: User = Depends(require_staff), db: Session = Depends(get_db)
) -> AdminDocument:
    document = _get(db, document_id)
    changed: list[str] = []
    for field in ("title", "category", "tier", "published_at", "source_url"):
        if field not in body.model_fields_set:
            continue
        value = getattr(body, field)
        if field in ("title", "category", "tier") and value is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{FIELD_LABELS[field]} tidak boleh kosong.")
        if getattr(document, field) != value:
            setattr(document, field, value)
            changed.append(field)
    if "source_url" in changed:
        document.domain = _domain(document.source_url)
    if changed:
        # Semua metadata ikut disimpan di ChromaDB (judul juga masuk teks embedding), jadi perlu index ulang.
        _queue(document)
        audit.record(db, DOC_UPDATE, staff, target_type="document", target_id=document.id,
                     detail={"judul": document.title, "diubah": ", ".join(FIELD_LABELS[f].lower() for f in changed)})
        db.commit()
    return _out(db, document)


@router.put("/{document_id}/file", response_model=AdminDocument)
def replace_file(
    document_id: uuid.UUID, file: UploadFile = File(...), staff: User = Depends(require_staff), db: Session = Depends(get_db)
) -> AdminDocument:
    document = _get(db, document_id)
    if document.source_type in WEB_SOURCES:
        raise _conflict("Dokumen ini berasal dari halaman web. Gunakan \"Ambil ulang\" untuk memperbarui isinya.")
    if document.source_type != "upload":
        raise _conflict("Isi dokumen kurasi diperbarui lewat file kurasi tim, bukan dari halaman ini.")
    filename = file.filename or ""
    data = _read_upload(file)
    pages = _extract(filename, data)
    content_hash = hashlib.sha256(data).hexdigest()
    if content_hash == document.content_hash:
        raise _conflict("File ini sama persis dengan isi dokumen sekarang.")
    if (existing := _same_hash(db, content_hash, exclude=document.id)) is not None:
        raise _duplicate(existing)
    _set_pages(db, document, pages)
    document.content_hash = content_hash
    _queue(document)
    audit.record(db, DOC_UPDATE, staff, target_type="document", target_id=document.id,
                 detail={"judul": document.title, "diubah": "isi (file baru)", "file": filename[:200], "halaman": len(pages)})
    _commit(db)
    return _out(db, document)


@router.post("/{document_id}/refresh", response_model=RefreshResult)
def refresh_from_url(document_id: uuid.UUID, staff: User = Depends(require_staff), db: Session = Depends(get_db)) -> RefreshResult:
    document = _get(db, document_id)
    if document.source_type not in WEB_SOURCES or not document.source_url:
        raise _conflict("Hanya dokumen dari halaman web yang bisa diambil ulang dari URL-nya.")
    page = _fetch(document.source_url)
    current = document.pages[0].text if len(document.pages) == 1 else None
    if current == page.text:
        return RefreshResult(document=_out(db, document), changed=False)
    content_hash = hashlib.sha256(page.text.encode("utf-8")).hexdigest()
    if (existing := _same_hash(db, content_hash, exclude=document.id)) is not None:
        raise _duplicate(existing)
    _set_pages(db, document, [(1, page.text)])
    document.content_hash = content_hash
    # Setelah diambil ulang, dokumen dikelola dari halaman admin (bukan lagi salinan korpus awal).
    document.source_type = "web"
    if page.url != document.source_url and _same_url(db, page.url, exclude=document.id) is None:
        document.source_url, document.domain = page.url, _domain(page.url)
    if document.published_at is None:
        document.published_at = page.published_at
    _queue(document)
    audit.record(db, DOC_UPDATE, staff, target_type="document", target_id=document.id,
                 detail={"judul": document.title, "diubah": "isi (diambil ulang dari URL)"})
    _commit(db)
    return RefreshResult(document=_out(db, document), changed=True)


@router.post("/{document_id}/reindex", response_model=AdminDocument)
def reindex_document(document_id: uuid.UUID, staff: User = Depends(require_staff), db: Session = Depends(get_db)) -> AdminDocument:
    document = _get(db, document_id)
    if document.status != STATUS_PENDING:
        _queue(document)
        audit.record(db, DOC_REINDEX, staff, target_type="document", target_id=document.id, detail={"judul": document.title})
        db.commit()
    return _out(db, document)


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(document_id: uuid.UUID, staff: User = Depends(require_staff), db: Session = Depends(get_db)) -> None:
    document = _get(db, document_id)
    _purge_vectors(document.id)
    audit.record(db, DOC_DELETE, staff, target_type="document", target_id=document.id,
                 detail={"judul": document.title, "sumber": _AUDIT_SOURCE.get(document.source_type, document.source_type),
                         "kategori": document.category or ""})
    db.delete(document)
    db.commit()
