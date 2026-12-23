from tests.conftest import PASSWORD


def test_tour_requires_auth(client):
    assert client.post("/api/auth/tour").status_code == 401
    assert client.delete("/api/auth/tour").status_code == 401


def test_tour_lifecycle(client, make_user):
    user = make_user(email="mhs.tour@example.test", role="mahasiswa")
    login_res = client.post("/api/auth/login", json={"email": user.email, "password": PASSWORD})
    assert login_res.status_code == 200
    assert login_res.json()["tour_done"] is False

    me_res = client.get("/api/auth/me")
    assert me_res.status_code == 200
    assert me_res.json()["tour_done"] is False

    done_res = client.post("/api/auth/tour")
    assert done_res.status_code == 204
    assert client.get("/api/auth/me").json()["tour_done"] is True

    reset_res = client.delete("/api/auth/tour")
    assert reset_res.status_code == 204
    assert client.get("/api/auth/me").json()["tour_done"] is False
