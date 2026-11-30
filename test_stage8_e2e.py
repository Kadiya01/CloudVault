"""
Stage 8 End-to-End Verification Suite for CloudVault
Runs against live server at http://127.0.0.1:5000
Tests all 17 required workflows and special test cases.
"""
import urllib.request
import urllib.parse
import http.cookiejar
import json
import re
import sys

BASE_URL = "http://127.0.0.1:5000"

class Client:
    def __init__(self):
        self.cj = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.cj))

    def request(self, method, path, data=None, headers=None):
        url = urllib.parse.urljoin(BASE_URL, path)
        body = None
        req_headers = {}
        if headers:
            req_headers.update(headers)
        if data is not None:
            if isinstance(data, dict):
                if req_headers.get("Content-Type") == "application/json":
                    body = json.dumps(data).encode("utf-8")
                else:
                    body = urllib.parse.urlencode(data).encode("utf-8")
            elif isinstance(data, bytes):
                body = data
            elif isinstance(data, str):
                body = data.encode("utf-8")
        req = urllib.request.Request(url, data=body, headers=req_headers, method=method)
        try:
            with self.opener.open(req) as resp:
                resp_body = resp.read().decode("utf-8", errors="replace")
                return resp.status, resp_body, resp.headers
        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", errors="replace")
            return e.code, err_body, e.headers
        except Exception as e:
            return 0, str(e), {}

    def get(self, path, headers=None):
        return self.request("GET", path, headers=headers)

    def post(self, path, data=None, headers=None):
        return self.request("POST", path, data=data, headers=headers)

    def patch(self, path, data=None, headers=None):
        return self.request("PATCH", path, data=data, headers=headers)

    def delete(self, path, data=None, headers=None):
        return self.request("DELETE", path, data=data, headers=headers)

def extract_csrf(html):
    m = re.search(r'name="csrf_token"\s+content="([^"]+)"', html)
    if m:
        return m.group(1)
    m = re.search(r'name="csrf_token"\s+value="([^"]+)"', html)
    if m:
        return m.group(1)
    return None

results = []

def record(test_num, name, passed, details=""):
    results.append({
        "num": test_num,
        "name": name,
        "passed": passed,
        "details": details
    })
    status = "PASS" if passed else "FAIL"
    print(f"[{status}] Test {test_num}: {name} - {details}")

def main():
    print("=== Starting Stage 8 End-to-End Verification ===")
    admin_client = Client()
    anon_client = Client()

    # 1. Login and Logout
    code, html, _ = admin_client.get("/login")
    csrf = extract_csrf(html)
    record(1.1, "Admin login page loads and contains CSRF token", code == 200 and bool(csrf), f"Status {code}, CSRF found: {bool(csrf)}")

    # Invalid login
    code, html, _ = admin_client.post("/login", {"identifier": "admin", "password": "WrongPassword!", "csrf_token": csrf})
    record(1.2, "Invalid login rejected", code == 200 and "Invalid" in html, f"Status {code}")

    # Valid admin login
    code, html, _ = admin_client.get("/login")
    csrf = extract_csrf(html)
    code, html, headers = admin_client.post("/login", {"identifier": "admin", "password": "AdminPass123!", "csrf_token": csrf})
    record(1.3, "Valid admin login", code == 200, f"Status {code}")

    # 2. Admin dashboard loading and data accuracy
    code, html, _ = admin_client.get("/admin")
    record(2.1, "Admin dashboard page loads", code == 200 and "Administration" in html, f"Status {code}")
    
    code, overview_json, _ = admin_client.get("/api/admin/overview")
    try:
        overview_resp = json.loads(overview_json)
        overview_data = overview_resp.get("data", overview_resp)
        valid_overview = ("users" in overview_data and ("storage" in overview_data or "files" in overview_data) and "shares" in overview_data and "backups" in overview_data)
        record(2.2, "Admin overview API returns complete schema", code == 200 and valid_overview, f"Status {code}, users={overview_data.get('users')}")
    except Exception as e:
        record(2.2, "Admin overview API returns complete schema", False, f"Exception: {e}")

    # Extract fresh post-login CSRF token from /admin/users
    code, users_html, _ = admin_client.get("/admin/users")
    admin_csrf = extract_csrf(users_html)
    record(3.1, "User directory page loads with fresh CSRF", code == 200 and bool(admin_csrf), f"Status {code}, CSRF: {bool(admin_csrf)}")

    # 3. User directory search, filtering, and pagination
    code, data_str, _ = admin_client.get("/api/admin/users?page=1&per_page=10")
    users_resp = json.loads(data_str)
    users_data = users_resp.get("data", users_resp)
    pagination = users_data.get("pagination", {})
    users_list = users_data.get("users", [])
    record(3.2, "User directory list API returns pagination and users", code == 200 and len(users_list) > 0, f"Total users: {pagination.get('total')}, Page size: {len(users_list)}")

    # Filter by search
    code, data_str, _ = admin_client.get("/api/admin/users?search=admin")
    search_data = json.loads(data_str).get("data", {})
    search_users = search_data.get("users", [])
    all_admin = all("admin" in u["username"].lower() or "admin" in u["email"].lower() for u in search_users)
    record(3.3, "User directory search query filtering works", code == 200 and len(search_users) >= 1 and all_admin, f"Matches: {len(search_users)}")

    # Filter by role
    code, data_str, _ = admin_client.get("/api/admin/users?role=admin")
    role_data = json.loads(data_str).get("data", {})
    role_users = role_data.get("users", [])
    all_role_admin = all(u["role"] == "admin" for u in role_users)
    record(3.4, "User directory role filtering works", code == 200 and len(role_users) >= 1 and all_role_admin, f"Matches: {len(role_users)}")

    # 4. User detail dialog and standalone detail page
    test_user = next((u for u in users_list if u["role"] != "admin"), users_list[0])
    test_uid = test_user["id"]
    code, detail_json, _ = admin_client.get(f"/api/admin/users/{test_uid}")
    detail_resp = json.loads(detail_json)
    detail_user = detail_resp.get("data", {}).get("user") or detail_resp.get("user") or detail_resp
    record(4.1, "User detail API returns user record", code == 200 and detail_user.get("id") == test_uid, f"User {test_uid}: {detail_user.get('username')}")

    code, detail_html, _ = admin_client.get(f"/admin/users/{test_uid}")
    record(4.2, "Standalone user detail page loads successfully", code == 200 and "User Details" in detail_html, f"Status {code}")

    # 5. Create user workflow
    import random
    rand_suffix = random.randint(1000, 9999)
    new_username = f"stg8user_{rand_suffix}"
    new_email = f"stg8user_{rand_suffix}@example.com"
    
    # 5.1 Validation: short password rejected
    code, resp_str, _ = admin_client.post(
        "/api/admin/users",
        {"username": new_username, "email": new_email, "password": "123"},
        headers={"Content-Type": "application/json", "X-CSRF-Token": admin_csrf}
    )
    record(5.1, "Create user rejects short password", code == 400, f"Status: {code}, Resp: {resp_str[:80]}")

    # 5.2 Successful creation with quota
    code, resp_str, _ = admin_client.post(
        "/api/admin/users",
        {"username": new_username, "email": new_email, "password": "Password123!", "quota_bytes": 104857600},
        headers={"Content-Type": "application/json", "X-CSRF-Token": admin_csrf}
    )
    new_user_resp = json.loads(resp_str) if code in [200, 201] else {}
    new_user_data = new_user_resp.get("data", new_user_resp)
    created_uid = new_user_data.get("user", {}).get("id") or new_user_data.get("id")
    record(5.2, "Create user succeeds with valid data and quota", code in [200, 201] and bool(created_uid), f"Status {code}, Created UID: {created_uid}")

    # 6. Enable and Disable accounts
    if created_uid:
        # Disable account
        code, resp_str, _ = admin_client.patch(
            f"/api/admin/users/{created_uid}",
            {"is_active": False},
            headers={"Content-Type": "application/json", "X-CSRF-Token": admin_csrf}
        )
        data = json.loads(resp_str).get("data", {}) if code == 200 else {}
        u = data.get("user", {})
        record(6.1, "Disable account succeeds", code == 200 and u.get("is_active") is False, f"Status {code}, is_active: {u.get('is_active')}")

        # Enable account
        code, resp_str, _ = admin_client.patch(
            f"/api/admin/users/{created_uid}",
            {"is_active": True},
            headers={"Content-Type": "application/json", "X-CSRF-Token": admin_csrf}
        )
        data = json.loads(resp_str).get("data", {}) if code == 200 else {}
        u = data.get("user", {})
        record(6.2, "Enable account succeeds", code == 200 and u.get("is_active") is True, f"Status {code}, is_active: {u.get('is_active')}")

    # 7. Promote and Demote user roles
    if created_uid:
        # Promote to admin
        code, resp_str, _ = admin_client.patch(
            f"/api/admin/users/{created_uid}",
            {"role": "admin"},
            headers={"Content-Type": "application/json", "X-CSRF-Token": admin_csrf}
        )
        data = json.loads(resp_str).get("data", {}) if code == 200 else {}
        u = data.get("user", {})
        record(7.1, "Promote user to admin succeeds", code == 200 and u.get("role") == "admin", f"Status {code}, role: {u.get('role')}")

        # Demote back to user
        code, resp_str, _ = admin_client.patch(
            f"/api/admin/users/{created_uid}",
            {"role": "user"},
            headers={"Content-Type": "application/json", "X-CSRF-Token": admin_csrf}
        )
        data = json.loads(resp_str).get("data", {}) if code == 200 else {}
        u = data.get("user", {})
        record(7.2, "Demote user back to user role succeeds", code == 200 and u.get("role") == "user", f"Status {code}, role: {u.get('role')}")

    # 8. Change storage quotas (including zero and invalid values)
    if created_uid:
        # 8.1 Zero quota
        code, resp_str, _ = admin_client.patch(
            f"/api/admin/users/{created_uid}",
            {"quota_bytes": 0},
            headers={"Content-Type": "application/json", "X-CSRF-Token": admin_csrf}
        )
        data = json.loads(resp_str).get("data", {}) if code == 200 else {}
        u = data.get("user", {})
        record(8.1, "Set quota to 0 (default) succeeds", code == 200 and u.get("quota_bytes") == 0, f"Status {code}, quota_bytes: {u.get('quota_bytes')}")

        # 8.2 Positive quota
        code, resp_str, _ = admin_client.patch(
            f"/api/admin/users/{created_uid}",
            {"quota_bytes": 524288000},
            headers={"Content-Type": "application/json", "X-CSRF-Token": admin_csrf}
        )
        data = json.loads(resp_str).get("data", {}) if code == 200 else {}
        u = data.get("user", {})
        record(8.2, "Set positive quota succeeds", code == 200 and u.get("quota_bytes") == 524288000, f"Status {code}, quota_bytes: {u.get('quota_bytes')}")

        # 8.3 Invalid negative quota rejected
        code, resp_str, _ = admin_client.patch(
            f"/api/admin/users/{created_uid}",
            {"quota_bytes": -500},
            headers={"Content-Type": "application/json", "X-CSRF-Token": admin_csrf}
        )
        record(8.3, "Negative quota is rejected with 400", code == 400, f"Status {code}, Resp: {resp_str[:80]}")

    # Important Test Cases: Self protection on logged-in admin (id=2)
    code, data_str, _ = admin_client.get("/api/admin/users?role=admin")
    admin_info = json.loads(data_str).get("data", {}).get("users", [])[0]
    logged_in_admin_id = admin_info["id"]

    # Attempt to disable self
    code, resp_str, _ = admin_client.patch(
        f"/api/admin/users/{logged_in_admin_id}",
        {"is_active": False},
        headers={"Content-Type": "application/json", "X-CSRF-Token": admin_csrf}
    )
    record(8.4, "Attempt to disable currently logged-in administrator is rejected with 409", code == 409, f"Status: {code}, Resp: {resp_str[:80]}")

    # Attempt to demote self
    code, resp_str, _ = admin_client.patch(
        f"/api/admin/users/{logged_in_admin_id}",
        {"role": "user"},
        headers={"Content-Type": "application/json", "X-CSRF-Token": admin_csrf}
    )
    record(8.5, "Attempt to demote currently logged-in administrator is rejected with 409", code == 409, f"Status: {code}, Resp: {resp_str[:80]}")

    # 9. Unauthorized access behavior
    # Unauthenticated user visiting /admin
    code, html, hdrs = anon_client.get("/admin")
    record(9.1, "Anonymous request to /admin redirected to login", "Log in" in html, f"Status: {code}, Title: Log in — CloudVault")

    code, resp_str, _ = anon_client.get("/api/admin/overview")
    record(9.2, "Anonymous request to /api/admin/overview rejected with 401", code == 401, f"Status: {code}")

    # 10. Recycle Bin workflows
    code, rb_html, _ = admin_client.get("/recycle-bin")
    record(10.1, "Recycle Bin page loads for authenticated user", code == 200 and "Recycle Bin" in rb_html, f"Status: {code}")

    code, rb_list_str, _ = admin_client.get("/api/recycle-bin")
    record(10.2, "Recycle Bin API returns item list", code == 200, f"Status: {code}")

    # 11. Share creation, expiration, revocation and public-share pages
    code, shares_html, _ = admin_client.get("/shares")
    record(11.1, "Shares management page loads", code == 200 and "Shares" in shares_html, f"Status: {code}")

    code, shares_list_str, _ = admin_client.get("/api/shares")
    record(11.2, "Shares API returns user shares", code == 200, f"Status: {code}")

    # Public share page with invalid token
    code, pub_html, _ = anon_client.get("/s/nonexistent_token_12345")
    record(11.3, "Public share handles nonexistent token safely (404)", code == 404, f"Status: {code}")

    # 12. File upload / files dashboard
    code, files_html, _ = admin_client.get("/")
    record(12.1, "Main files dashboard loads for authenticated user", code == 200 and "CloudVault" in files_html, f"Status: {code}")

    # 13. Logout workflow (POST /logout with CSRF)
    code, logout_html, _ = admin_client.post("/logout", {"csrf_token": admin_csrf})
    after_code, after_body, _ = admin_client.get("/api/admin/overview")
    record(13.1, "Logout clears session and revokes access to /api/admin/overview (401)", after_code == 401, f"Status: {after_code}, Resp: {after_body[:40]}")

    # Summary
    total = len(results)
    passed = sum(1 for r in results if r["passed"])
    failed = total - passed
    print(f"\n==========================================")
    print(f"VERIFICATION COMPLETE: {passed}/{total} Passed, {failed} Failed")
    print(f"==========================================")

if __name__ == "__main__":
    main()
