# -*- coding: utf-8 -*-
"""T04 权限与归属 —— 401/403 断言（复用 A 的 conftest 夹具，无需改 conftest）

夹具：auth['student']/auth['admin']（JWT 头）、ids（demo 账号 id）、client（TestClient）
对齐 openapi.json：POST /admin/units 建设备（管理员 201），GET /equipment-types 要求登录
注意：ids['student'] 是 user_id 整数不是邮箱，登录用例使用字面量邮箱。
"""
from app.core.security import create_access_token

PROTECTED_GET = "/equipment-types"
ADMIN_POST = "/admin/units"
ME_GET = "/auth/me"
STUDENT_EMAIL = "student.a@example.invalid"
STUDENT_PASSWORD = "StudentA_DSC5003!2026"   # 依据 docs/demo-accounts.json


class TestUnauthenticated:
    """未登录：一律 401"""

    def test_protected_get_requires_auth(self, client):
        resp = client.get(PROTECTED_GET)
        assert resp.status_code == 401, f"期望401实际{resp.status_code}: {resp.text}"

    def test_admin_post_requires_auth(self, client):
        resp = client.post(ADMIN_POST, json={
            "type_id": 1, "asset_code": "T04-NO-AUTH", "location": "测试"})
        assert resp.status_code == 401, f"期望401实际{resp.status_code}: {resp.text}"


class TestStudentForbidden:
    """学生 token：管理员接口 403"""

    def test_student_cannot_create_unit(self, client, auth, ids):
        resp = client.post(ADMIN_POST, headers=auth['student'], json={
            "type_id": ids['types'][0], "asset_code": "T04-FORBID",
            "location": "测试位置-权限用例"})
        assert resp.status_code == 403, f"期望403实际{resp.status_code}: {resp.text}"


class TestAdminAllowed:
    """管理员：反向 sanity——证明 403 是权限拦截而非接口故障"""

    def test_admin_can_create_unit(self, client, auth, ids):
        resp = client.post(ADMIN_POST, headers=auth['admin'], json={
            "type_id": ids['types'][0], "asset_code": "T04-ADMIN-OK",
            "location": "测试位置-权限用例"})
        assert resp.status_code == 201, f"期望201实际{resp.status_code}: {resp.text}"

    def test_admin_can_read_protected(self, client, auth):
        resp = client.get(PROTECTED_GET, headers=auth['admin'])
        assert resp.status_code == 200


class TestAuthenticatedIdentity:
    """登录身份：/auth/me 返回当前用户"""

    def test_me_returns_student(self, client, auth):
        resp = client.get(ME_GET, headers=auth['student'])
        assert resp.status_code == 200
        body = resp.json()
        assert body.get("email") == STUDENT_EMAIL, \
            f"/auth/me 应返回学生本人：{body}"


class TestLoginEndpoint:
    """登录接口本身（走真实 HTTP 登录路径，与 auth 夹具的直接签发互补）"""

    def test_login_success_returns_bearer_token(self, client):
        resp = client.post("/auth/login", json={
            "email": STUDENT_EMAIL, "password": STUDENT_PASSWORD})
        assert resp.status_code == 200, f"登录失败: {resp.text}"
        body = resp.json()
        assert body["access_token"], body
        assert body["token_type"] == "bearer", body

    def test_login_wrong_password_rejected(self, client):
        resp = client.post("/auth/login", json={
            "email": STUDENT_EMAIL, "password": "wrong-password"})
        assert resp.status_code == 401, f"错密码应401实际{resp.status_code}: {resp.text}"


def test_student_cannot_cancel_other_students_reservation(client, auth, ids, settings):
    own = client.get("/reservations/me", params={"status": "RESERVED"}, headers=auth["student"])
    assert own.status_code == 200
    reservation_id = own.json()["items"][0]["reservation_id"]
    other_id = ids["users"]["student.b@example.invalid"]
    other = {"Authorization": "Bearer " + create_access_token(other_id, settings)}
    response = client.post(f"/reservations/{reservation_id}/cancel", headers=other)
    assert response.status_code == 403
    after = client.get("/reservations/me", params={"status": "RESERVED"}, headers=auth["student"])
    assert reservation_id in [item["reservation_id"] for item in after.json()["items"]]
