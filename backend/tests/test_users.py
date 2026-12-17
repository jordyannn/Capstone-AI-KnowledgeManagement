"""Manajemen pengguna (F-03): daftar, ubah peran, nonaktifkan, siapkan akun, sandi baru."""

import re

import pytest

from app.models import AuditLog, StaffPresence, User
from tests.conftest import PASSWORD


def login(client, email, password=PASSWORD):
    client.cookies.clear()
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    return r.status_code


@pytest.fixture
def admin(client, make_user):
    user = make_user(email="admin@example.test", role="admin")
    assert login(client, "admin@example.test") == 200
    return user


def audits(db, action):
    return [a for a in db.query(AuditLog).order_by(AuditLog.id) if a.action == action]


# ---------- hak akses ----------


def test_hanya_admin_yang_bisa_mengelola_pengguna(client, make_user):
    assert client.get("/api/admin/users").status_code == 401
    make_user(email="mhs@example.test", role="mahasiswa")
    assert login(client, "mhs@example.test") == 200
    assert client.get("/api/admin/users").status_code == 403
    assert client.post("/api/admin/users", json={"email": "x@example.test", "full_name": "X"}).status_code == 403
    assert client.patch("/api/admin/users/1", json={"is_active": False}).status_code == 403
    assert client.post("/api/admin/users/1/password").status_code == 403


def test_staf_juga_admin(client, make_user):
    make_user(email="staf@example.test", role="staf")
    assert login(client, "staf@example.test") == 200
    assert client.get("/api/admin/users").status_code == 200


# ---------- daftar ----------


def test_daftar_cari_dan_saring(client, admin, make_user, db):
    make_user(email="budi@student.example.test", role="mahasiswa")
    make_user(email="siti@student.example.test", role="mahasiswa", active=False)
    make_user(email="staf@example.test", role="staf")
    db.query(User).filter_by(email="budi@student.example.test").one().full_name = "Budi Santoso"
    db.commit()

    r = client.get("/api/admin/users").json()
    assert r["total"] == 4
    assert r["counts"] == {"semua": 4, "aktif": 3, "nonaktif": 1, "staf": 2, "mahasiswa": 2}
    assert r["roles"] == {"mahasiswa": "Mahasiswa", "admin": "Admin/Staf"}
    budi = next(u for u in r["items"] if u["email"].startswith("budi"))
    assert budi == {**budi, "role": "mahasiswa", "role_name": "Mahasiswa", "is_staff": False, "is_active": True, "login": "sandi"}
    staf = next(u for u in r["items"] if u["email"].startswith("staf"))
    assert (staf["role_name"], staf["is_staff"]) == ("Admin/Staf", True)

    assert [u["full_name"] for u in client.get("/api/admin/users", params={"q": "SANTOSO"}).json()["items"]] == ["Budi Santoso"]
    assert client.get("/api/admin/users", params={"q": "student.example"}).json()["total"] == 2
    assert client.get("/api/admin/users", params={"q": "%"}).json()["total"] == 0  # karakter LIKE di-escape
    assert client.get("/api/admin/users", params={"role": "staf"}).json()["total"] == 2
    assert client.get("/api/admin/users", params={"role": "mahasiswa", "status": "nonaktif"}).json()["total"] == 1
    page = client.get("/api/admin/users", params={"limit": 3, "offset": 3}).json()
    assert (page["total"], len(page["items"])) == (4, 1)
    assert client.get("/api/admin/users", params={"role": "dosen"}).status_code == 422


# ---------- siapkan akun ----------


def test_siapkan_akun_sandi_lokal(client, admin, db):
    r = client.post(
        "/api/admin/users",
        json={"email": "  Penguji.UAT@Gmail.com ", "full_name": "  Penguji   UAT ", "role": "mahasiswa", "method": "sandi"},
    )
    assert r.status_code == 201
    body = r.json()
    password = body["password"]
    assert re.fullmatch(r"([A-HJ-NP-Za-km-z2-9]{4}-){3}[A-HJ-NP-Za-km-z2-9]{4}", password)
    assert body["user"] == {**body["user"], "email": "penguji.uat@gmail.com", "full_name": "Penguji UAT", "login": "sandi"}

    (entry,) = audits(db, "akun_tambah")
    assert entry.detail == {"email": "penguji.uat@gmail.com", "peran": "Mahasiswa", "login": "sandi lokal"}
    assert password not in str(entry.detail)

    assert login(client, "penguji.uat@gmail.com", password) == 200
    assert client.get("/api/auth/me").json()["email"] == "penguji.uat@gmail.com"


def test_siapkan_akun_sso_tanpa_sandi(client, admin, db):
    r = client.post(
        "/api/admin/users",
        json={"email": "staf.baru@telkomuniversity.ac.id", "full_name": "Staf Baru", "role": "admin", "method": "sso"},
    )
    assert r.status_code == 201
    assert r.json()["password"] is None
    user = r.json()["user"]
    assert (user["login"], user["sso_linked"], user["is_staff"]) == ("sso", False, True)
    assert db.query(User).filter_by(email="staf.baru@telkomuniversity.ac.id").one().password_hash is None
    # Tidak bisa masuk dengan sandi apa pun.
    assert login(client, "staf.baru@telkomuniversity.ac.id", "dummy-password") == 401


def test_akun_sso_hanya_untuk_domain_kampus(client, admin):
    r = client.post("/api/admin/users", json={"email": "orang@gmail.com", "full_name": "Orang Luar", "method": "sso"})
    assert r.status_code == 422
    assert "pilih sandi lokal" in r.json()["detail"]


def test_email_ganda_ditolak(client, admin, make_user):
    make_user(email="ada@example.test", role="mahasiswa")
    r = client.post("/api/admin/users", json={"email": "ADA@example.test", "full_name": "Ada Lagi"})
    assert r.status_code == 409
    assert "sudah terdaftar" in r.json()["detail"]


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ({"email": "bukan-email", "full_name": "Nama Benar"}, "Email: format email tidak valid."),
        ({"email": "a@example.test", "full_name": " x "}, "Nama: minimal 2 karakter."),
        ({"email": "a@example.test", "full_name": "Nama Benar", "role": "dosen"}, "Peran: pilihan tidak dikenal."),
        ({"full_name": "Nama Benar"}, "Email: wajib diisi."),
    ],
)
def test_pesan_validasi_bisa_dibaca(client, admin, payload, message):
    r = client.post("/api/admin/users", json=payload)
    assert r.status_code == 422
    assert r.json()["detail"] == message
    assert r.json()["errors"]  # rincian teknis tetap ada


# ---------- ubah peran dan status ----------


def test_naikkan_dan_turunkan_peran(client, admin, make_user, db):
    mhs = make_user(email="mhs@example.test", role="mahasiswa")
    r = client.patch(f"/api/admin/users/{mhs.id}", json={"role": "admin"})
    assert (r.status_code, r.json()["role_name"]) == (200, "Admin/Staf")
    assert audits(db, "peran_ubah")[-1].detail == {"email": "mhs@example.test", "dari": "Mahasiswa", "ke": "Admin/Staf"}

    other = client.__class__(client.app)  # sesi terpisah untuk pengguna yang diubah
    other.post("/api/auth/login", json={"email": "mhs@example.test", "password": PASSWORD})
    assert other.get("/api/admin/users").status_code == 200
    assert other.put("/api/admin/support/presence", json={"online": True}).json()["online"] is True

    assert client.patch(f"/api/admin/users/{mhs.id}", json={"role": "mahasiswa"}).status_code == 200
    assert other.get("/api/admin/users").status_code == 403  # berlaku di request berikutnya
    db.expire_all()
    assert db.get(StaffPresence, mhs.id).online is False  # tidak lagi dianggap staf online
    assert len(audits(db, "peran_ubah")) == 2


def test_nonaktifkan_langsung_memutus_sesi(client, admin, make_user, db):
    mhs = make_user(email="mhs@example.test", role="mahasiswa")
    other = client.__class__(client.app)
    assert other.post("/api/auth/login", json={"email": "mhs@example.test", "password": PASSWORD}).status_code == 200
    assert other.get("/api/auth/me").status_code == 200

    r = client.patch(f"/api/admin/users/{mhs.id}", json={"is_active": False})
    assert (r.status_code, r.json()["is_active"]) == (200, False)
    assert other.get("/api/auth/me").status_code == 401
    assert other.post("/api/auth/login", json={"email": "mhs@example.test", "password": PASSWORD}).status_code == 401
    assert audits(db, "akun_nonaktif")[-1].detail == {"email": "mhs@example.test"}

    assert client.patch(f"/api/admin/users/{mhs.id}", json={"is_active": True}).status_code == 200
    assert other.post("/api/auth/login", json={"email": "mhs@example.test", "password": PASSWORD}).status_code == 200
    assert len(audits(db, "akun_aktif")) == 1


def test_perubahan_tanpa_efek_tidak_dicatat(client, admin, make_user, db):
    mhs = make_user(email="mhs@example.test", role="mahasiswa")
    assert client.patch(f"/api/admin/users/{mhs.id}", json={"role": "mahasiswa", "is_active": True}).status_code == 200
    assert audits(db, "peran_ubah") == [] and audits(db, "akun_aktif") == []


def test_admin_tidak_bisa_mengunci_diri_sendiri(client, admin, db):
    for body in ({"role": "mahasiswa"}, {"is_active": False}, {"role": "mahasiswa", "is_active": True}):
        r = client.patch(f"/api/admin/users/{admin.id}", json=body)
        assert r.status_code == 409
        assert "akun sendiri" in r.json()["detail"]
    assert client.patch(f"/api/admin/users/{admin.id}", json={"role": "admin"}).status_code == 200  # tanpa efek
    db.expire_all()
    assert db.get(User, admin.id).is_active is True


def test_pengguna_tidak_ada(client, admin):
    assert client.patch("/api/admin/users/9999", json={"is_active": False}).status_code == 404
    assert client.post("/api/admin/users/9999/password").status_code == 404


# ---------- sandi baru ----------


def test_buat_sandi_baru(client, admin, make_user, db):
    mhs = make_user(email="mhs@example.test", role="mahasiswa")
    r = client.post(f"/api/admin/users/{mhs.id}/password")
    assert r.status_code == 200
    password = r.json()["password"]
    assert login(client, "mhs@example.test", PASSWORD) == 401
    assert login(client, "mhs@example.test", password) == 200
    (entry,) = audits(db, "sandi_reset")
    assert entry.detail == {"email": "mhs@example.test"} and password not in str(entry.detail)


def test_akun_sso_tidak_punya_sandi_lokal(client, admin, make_user):
    sso = make_user(email="sso@student.telkomuniversity.ac.id", role="mahasiswa", password=None, external_id="oid-1")
    r = client.post(f"/api/admin/users/{sso.id}/password")
    assert r.status_code == 409
    assert "SSO Microsoft" in r.json()["detail"]


# ---------- ganti sandi sendiri ----------


def test_ganti_sandi_sendiri(client, make_user, db):
    make_user(email="mhs@example.test", role="mahasiswa")
    assert login(client, "mhs@example.test") == 200
    assert client.get("/api/auth/me").json()["local_login"] is True

    r = client.post("/api/auth/password", json={"current_password": "salah", "new_password": "sandi-baru-123"})
    assert (r.status_code, r.json()["detail"]) == (400, "Sandi saat ini salah.")
    r = client.post("/api/auth/password", json={"current_password": PASSWORD, "new_password": "pendek"})
    assert (r.status_code, r.json()["detail"]) == (422, "Sandi baru: minimal 10 karakter.")
    r = client.post("/api/auth/password", json={"current_password": PASSWORD, "new_password": PASSWORD})
    assert r.status_code == 422

    assert client.post("/api/auth/password", json={"current_password": PASSWORD, "new_password": "sandi-baru-123"}).status_code == 204
    assert login(client, "mhs@example.test") == 401
    assert login(client, "mhs@example.test", "sandi-baru-123") == 200
    (entry,) = audits(db, "sandi_ganti")
    assert entry.actor_email == "mhs@example.test" and "sandi-baru" not in str(entry.detail)


def test_akun_sso_tidak_bisa_ganti_sandi(client, make_user, db):
    from app.api.deps import set_auth_cookie  # noqa: F401 (memastikan modul termuat)
    from app.core.security import create_access_token
    from app.core.config import get_settings

    user = make_user(email="sso@student.telkomuniversity.ac.id", role="mahasiswa", password=None, external_id="oid-9")
    client.cookies.clear()
    client.cookies.set(get_settings().cookie_name, create_access_token(user.id))
    assert client.get("/api/auth/me").json()["local_login"] is False
    r = client.post("/api/auth/password", json={"current_password": "apa-saja", "new_password": "sandi-baru-123"})
    assert r.status_code == 409
