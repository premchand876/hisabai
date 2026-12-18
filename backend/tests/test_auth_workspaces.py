"""Phase 2: auth, refresh rotation, workspace flow, cross-tenant isolation."""
from sqlalchemy import select

from app.models import AuditLog, RefreshSession

PW = "StrongPass123"


def register(client, email="owner@example.pk", name="Test Owner"):
    r = client.post("/api/v1/auth/register",
                    json={"full_name": name, "email": email, "password": PW})
    assert r.status_code == 201, r.text
    return r


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def make_business(client, token, name="Ali Traders"):
    r = client.post("/api/v1/businesses", headers=auth(token),
                    json={"name": name, "business_type": "wholesaler"})
    assert r.status_code == 201, r.text
    return r.json()


def test_register_login_me_and_cookie(client):
    r = register(client)
    body = r.json()
    assert body["user"]["email"] == "owner@example.pk"
    assert body["active_business_id"] is None
    assert body["dev_verification_token"]  # dev adapter only
    assert "hisabai_refresh" in r.cookies
    assert "httponly" in r.headers["set-cookie"].lower()
    me = client.get("/api/v1/auth/me", headers=auth(body["access_token"]))
    assert me.status_code == 200 and me.json()["user"]["full_name"] == "Test Owner"
    login = client.post("/api/v1/auth/login",
                        json={"email": "OWNER@example.pk", "password": PW})
    assert login.status_code == 200


def test_wrong_password_generic_and_duplicate_email(client):
    register(client)
    bad = client.post("/api/v1/auth/login",
                      json={"email": "owner@example.pk", "password": "wrong-password"})
    ghost = client.post("/api/v1/auth/login",
                        json={"email": "nobody@example.pk", "password": "wrong-password"})
    assert bad.status_code == ghost.status_code == 401
    assert bad.json() == ghost.json()  # no user enumeration
    dup = client.post("/api/v1/auth/register",
                      json={"full_name": "Copy", "email": "owner@example.pk", "password": PW})
    assert dup.status_code == 409


def test_refresh_rotation_reuse_and_logout(client):
    register(client)
    first_cookie = client.cookies.get("hisabai_refresh")
    r = client.post("/api/v1/auth/refresh")
    assert r.status_code == 200 and r.json()["access_token"]
    assert client.cookies.get("hisabai_refresh") != first_cookie
    # Reusing the rotated-out token is rejected (and revokes sessions).
    client.cookies.set("hisabai_refresh", first_cookie)
    assert client.post("/api/v1/auth/refresh").status_code == 401
    # Fresh login, then logout revokes.
    client.cookies.clear()
    client.post("/api/v1/auth/login", json={"email": "owner@example.pk", "password": PW})
    assert client.post("/api/v1/auth/logout").status_code == 200
    assert client.post("/api/v1/auth/refresh").status_code == 401


def test_verify_email_and_reset_password(client):
    body = register(client).json()
    token = body["dev_verification_token"]
    assert client.post("/api/v1/auth/verify-email", json={"token": token}).status_code == 200
    assert client.post("/api/v1/auth/verify-email", json={"token": token}).status_code == 400
    me = client.get("/api/v1/auth/me", headers=auth(body["access_token"])).json()
    assert me["user"]["email_verified_at"] is not None

    forgot = client.post("/api/v1/auth/forgot-password", json={"email": "owner@example.pk"})
    ghost = client.post("/api/v1/auth/forgot-password", json={"email": "ghost@example.pk"})
    assert forgot.json()["message"] == ghost.json()["message"]
    assert ghost.json()["dev_token"] is None
    reset = client.post("/api/v1/auth/reset-password",
                        json={"token": forgot.json()["dev_token"],
                              "new_password": "NewStrongPass456"})
    assert reset.status_code == 200
    assert client.post("/api/v1/auth/login",
                       json={"email": "owner@example.pk", "password": PW}).status_code == 401
    assert client.post("/api/v1/auth/login",
                       json={"email": "owner@example.pk",
                             "password": "NewStrongPass456"}).status_code == 200


def test_workspace_flow_zero_one_multiple_and_switch(client):
    token = register(client).json()["access_token"]
    assert client.get("/api/v1/businesses", headers=auth(token)).json() == []
    first = make_business(client, token, "Ali Traders")
    assert first["role"] == "owner" and first["business"]["currency_code"] == "PKR"
    assert first["business"]["timezone"] == "Asia/Karachi"
    second = make_business(client, token, "Bilal Distributors")
    assert len(client.get("/api/v1/businesses", headers=auth(token)).json()) == 2

    sel = client.post("/api/v1/auth/select-business", headers=auth(token),
                      json={"business_id": first["business"]["id"]})
    assert sel.status_code == 200
    assert sel.json()["active_business_id"] == first["business"]["id"]
    sel2 = client.post("/api/v1/auth/select-business", headers=auth(sel.json()["access_token"]),
                       json={"business_id": second["business"]["id"]})
    assert sel2.json()["active_business_id"] == second["business"]["id"]
    # Refresh preserves the selected workspace.
    refreshed = client.post("/api/v1/auth/refresh")
    assert refreshed.json()["active_business_id"] == second["business"]["id"]


def test_cross_tenant_isolation(client):
    token_a = register(client, "a@example.pk", "User A").json()["access_token"]
    biz_a = make_business(client, token_a, "A Traders")["business"]["id"]
    client.cookies.clear()
    token_b = register(client, "b@example.pk", "User B").json()["access_token"]
    assert client.get("/api/v1/businesses", headers=auth(token_b)).json() == []
    for method, url, payload in [
        ("GET", f"/api/v1/businesses/{biz_a}", None),
        ("PATCH", f"/api/v1/businesses/{biz_a}", {"name": "Hijacked"}),
        ("GET", f"/api/v1/businesses/{biz_a}/members", None),
        ("POST", f"/api/v1/businesses/{biz_a}/members",
         {"email": "b@example.pk", "role": "owner"}),
    ]:
        r = client.request(method, url, headers=auth(token_b), json=payload)
        assert r.status_code == 404, (method, url, r.text)
        assert "A Traders" not in r.text
    sel = client.post("/api/v1/auth/select-business", headers=auth(token_b),
                      json={"business_id": biz_a})
    assert sel.status_code == 404
    assert client.get("/api/v1/businesses", headers=auth(token_a)).json()[0]["business"]["name"] == "A Traders"


def test_members_roles_and_last_owner(client, db_session):
    token_owner = register(client, "owner@example.pk").json()["access_token"]
    biz = make_business(client, token_owner)
    biz_id = biz["business"]["id"]
    client.cookies.clear()
    register(client, "staff@example.pk", "Staff One")
    client.cookies.clear()
    staff_login = client.post("/api/v1/auth/login",
                              json={"email": "staff@example.pk", "password": PW}).json()
    added = client.post(f"/api/v1/businesses/{biz_id}/members", headers=auth(token_owner),
                        json={"email": "staff@example.pk", "role": "staff"})
    assert added.status_code == 201, added.text
    staff_member_id = added.json()["membership_id"]

    # Staff cannot add members, patch business, or change roles.
    assert client.post(f"/api/v1/businesses/{biz_id}/members",
                       headers=auth(staff_login["access_token"]),
                       json={"email": "owner@example.pk", "role": "admin"}).status_code == 403
    assert client.patch(f"/api/v1/businesses/{biz_id}",
                        headers=auth(staff_login["access_token"]),
                        json={"name": "Nope"}).status_code == 403
    assert client.patch(f"/api/v1/businesses/{biz_id}/members/{staff_member_id}",
                        headers=auth(staff_login["access_token"]),
                        json={"role": "owner"}).status_code == 403

    # Owner promotes staff to admin; admin still cannot change roles.
    promoted = client.patch(f"/api/v1/businesses/{biz_id}/members/{staff_member_id}",
                            headers=auth(token_owner), json={"role": "admin"})
    assert promoted.status_code == 200 and promoted.json()["role"] == "admin"
    owner_member_id = biz["membership_id"]
    assert client.patch(f"/api/v1/businesses/{biz_id}/members/{staff_member_id}",
                        headers=auth(staff_login["access_token"]),
                        json={"role": "staff"}).status_code == 403

    # Last owner cannot be demoted or suspended.
    assert client.patch(f"/api/v1/businesses/{biz_id}/members/{owner_member_id}",
                        headers=auth(token_owner), json={"role": "staff"}).status_code == 409
    assert client.patch(f"/api/v1/businesses/{biz_id}/members/{owner_member_id}",
                        headers=auth(token_owner), json={"status": "suspended"}).status_code == 409

    actions = {row.action for row in db_session.scalars(select(AuditLog)).all()}
    assert {"auth.register", "business.create", "member.add", "member.update"} <= actions
    # Raw refresh tokens are never stored.
    hashes = [row.token_hash for row in db_session.scalars(select(RefreshSession)).all()]
    assert hashes and all(len(h) == 64 for h in hashes)
