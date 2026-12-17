from functools import lru_cache

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://kms:kms@postgres:5432/kms"

    # Wajib diisi lewat environment. Tidak ada nilai bawaan agar secret tidak ikut repo.
    secret_key: str = Field(min_length=32)
    jwt_algorithm: str = "HS256"
    # Sesi berakhir bila tidak ada aktivitas selama nilai ini (token diperbarui tiap request terautentikasi).
    access_token_minutes: int = 60  # NFR Bab III: sesi berakhir setelah 60 menit tanpa aktivitas
    cookie_name: str = "access_token"
    cookie_secure: bool = False

    # ChromaDB (vector DB). Hanya dijangkau dari jaringan Docker, tidak dibuka ke host.
    chroma_host: str = "chromadb"
    chroma_port: int = 8000
    chroma_collection: str = "kms_chunks"

    # Ingest worker. Model bisa diganti lewat env; ganti model = index ulang semua dokumen.
    embedding_model: str = "intfloat/multilingual-e5-small"
    embedding_batch_size: int = 32
    worker_poll_seconds: float = 5.0

    # Pengelolaan basis pengetahuan oleh admin (F-04). Batas ukuran unggahan juga diatur di nginx
    # (client_max_body_size), yang harus sedikit lebih besar dari nilai ini.
    kb_upload_max_mb: int = 20
    # Impor dari URL hanya untuk domain resmi ini dan subdomainnya (dipisah koma). Sekaligus mencegah
    # server diminta mengambil alamat internal (SSRF).
    kb_url_allowed_domains: str = "telkomuniversity.ac.id"

    @property
    def kb_url_domains(self) -> list[str]:
        return [d.strip().lower().lstrip(".") for d in self.kb_url_allowed_domains.split(",") if d.strip()]

    # Chat RAG versi awal. Retrieval lewat layanan internal "rag" (image worker, punya model embedding);
    # jawaban dari Ollama di host. Skor = kemiripan cosine; di bawah ambang tidak dipakai sebagai konteks.
    rag_url: str = "http://rag:8001"
    ollama_url: str = "http://host.docker.internal:11434"
    ollama_model: str = "qwen2.5:7b"
    ollama_num_ctx: int = 8192
    ollama_timeout_seconds: float = 180.0
    # Model tetap di memori GPU selama ini setelah dipakai terakhir. Tanpa ini Ollama melepasnya
    # setelah 5 menit dan pertanyaan berikutnya menunggu +-2 menit untuk memuat ulang.
    ollama_keep_alive: str = "30m"
    chat_top_k: int = 4  # 4 potongan: akurasi sama dengan 6, waktu baca model turun (eval 10 Nov)
    chat_min_score: float = 0.80
    # Memori percakapan: jumlah tanya-jawab terakhir yang dipakai memahami pertanyaan lanjutan (0 = mati).
    chat_memory_turns: int = 3
    # Cari sekali lagi dengan istilah lain sebelum mengeskalasi ke staf.
    chat_retry_search: bool = True
    # Cache jawaban untuk pertanyaan + potongan dokumen yang sama (lihat app/answer_cache.py).
    chat_cache_enabled: bool = True
    chat_cache_ttl_hours: float = 72.0
    chat_cache_max_entries: int = 1000

    # Pilihan model (seperti proyek KP): lokal (Ollama) selalu ada dan menjadi bawaan. Model komersial
    # hanya muncul bila COMMERCIAL_LLM_ENABLED=true DAN API key penyedianya terisi. Pertanyaan yang
    # memuat data pribadi atau kata sensitif selalu dijawab model lokal, apa pun pilihan pengguna.
    commercial_llm_enabled: bool = False
    # Model yang dipakai bila pengguna tidak memilih (kode: lokal, groq, gemini, mistral, cloudflare, openrouter,
    # kustom).
    # Bila model itu tidak tersedia (komersial belum diaktifkan atau API key kosong), dipakai model lokal.
    llm_default: str = "lokal"
    commercial_max_tokens: int = 1024
    commercial_timeout_seconds: float = 60.0
    # Batas menunggu data pertama dari model cloud pada langkah yang ditunggu pengguna: jawaban bertahap (stream),
    # memahami pertanyaan lanjutan, dan kueri alternatif. Lewat dari ini, model berikutnya di rantai cadangan dicoba
    # dan model yang diam diistirahatkan 60 detik. Uji 16 Des malam: dua model Gemini menggantung sampai batas
    # 60 detik masing-masing, sehingga kata pertama baru muncul setelah 121 detik (dijawab Groq).
    llm_first_token_seconds: float = 12.0
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-flash-lite-latest"
    mistral_api_key: str = ""
    mistral_model: str = "mistral-small-latest"
    cloudflare_api_token: str = ""
    cloudflare_account_id: str = ""
    cloudflare_model: str = "@cf/meta/llama-3.3-70b-instruct-fp8-fast"
    # OpenRouter: pilih model berakhiran ":free" supaya tidak memotong saldo. Kosong = tidak dipakai.
    openrouter_api_key: str = ""
    openrouter_model: str = ""
    # Satu penyedia bergaya OpenAI lain tanpa mengubah kode: URL lengkap endpoint /chat/completions.
    custom_llm_url: str = ""
    custom_llm_api_key: str = ""
    custom_llm_model: str = ""
    custom_llm_label: str = ""
    # Rantai cadangan bila model pilihan gagal (kuota habis, server sibuk), dicoba berurutan sebelum model lokal.
    # Format: kode penyedia, opsional ":model" lain dari penyedia yang sama, dipisah koma. Contoh:
    # "gemini:gemini-3.1-flash-lite,gemini:gemini-flash-latest,groq". Kuota harian Gemini dihitung per model.
    llm_fallbacks: str = ""
    # Dipisah koma, dicocokkan sebagai bagian kata (huruf kecil).
    sensitive_keywords: str = "rahasia,pribadi,sakit,hamil,psikolog,depresi,kekerasan,pelecehan,disabilitas,kesehatan mental"

    @property
    def sensitive_keyword_list(self) -> list[str]:
        return [k.strip().lower() for k in self.sensitive_keywords.split(",") if k.strip()]

    # Akun admin awal. Dibuat oleh seed hanya jika kedua nilai terisi dan belum ada user.
    seed_admin_email: str = ""
    seed_admin_password: str = ""
    seed_admin_name: str = "Administrator"

    # Login SSO Microsoft Entra ID (OIDC). Mati bawaannya; login lokal tetap ada.
    # Client secret hanya boleh ada di environment/.env, tidak pernah di kode.
    sso_enabled: bool = False
    sso_client_id: str = ""
    sso_client_secret: str = ""
    # ID tenant Entra ID Tel-U (publik, bukan rahasia). Login dari tenant lain ditolak.
    sso_tenant_id: str = "90affe0f-c2a3-4108-bb98-6ceb4e94ef15"
    sso_redirect_uri: str = "http://localhost:8080/api/auth/sso/callback"
    # Dipisah koma. Dicocokkan persis dengan bagian setelah "@", bukan sekadar akhiran.
    sso_allowed_domains: str = "telkomuniversity.ac.id,student.telkomuniversity.ac.id"

    @property
    def sso_domains(self) -> set[str]:
        return {d.strip().lower() for d in self.sso_allowed_domains.split(",") if d.strip()}

    @model_validator(mode="after")
    def _sso_needs_credentials(self) -> "Settings":
        # Gagal saat start, bukan saat pengguna pertama menekan tombolnya.
        if self.sso_enabled and not (self.sso_client_id and self.sso_client_secret):
            raise ValueError("SSO_ENABLED=true membutuhkan SSO_CLIENT_ID dan SSO_CLIENT_SECRET.")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
