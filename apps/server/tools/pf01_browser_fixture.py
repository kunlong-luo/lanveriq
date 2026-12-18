"""Real browser-only positive admin actions for the existing disposable PF-01 probe."""
import atexit
import json
import os
import re
import sys
import time

from playwright.sync_api import sync_playwright, expect

ORIGIN = "https://console.lanveriq.internal"
# Match the existing per-actor greedy refill of 12 requests/minute.
# Pace only the pagination fixture; never retry a rejected operation.
PAGINATION_INTERVAL_SECONDS = 5.25


def safe_failure(kind, value, traceback):
    # Playwright action diagnostics can include input values. Never expose them.
    # Only report line numbers from our own known fixture modules, never
    # exception values, source lines, user data, or Playwright diagnostics.
    known = {"pf01_browser_fixture.py", "verify-pf01-pairing.py"}
    locations = []
    while traceback is not None:
        module = os.path.basename(traceback.tb_frame.f_code.co_filename)
        if module in known:
            locations.append(f"{module}:{traceback.tb_lineno}")
        traceback = traceback.tb_next
    print("FAIL: PF-01 browser fixture " + kind.__name__ + " " + " -> ".join(locations),
          file=sys.stderr)


class BrowserEnrollment:
    def __init__(self, password):
        if (os.environ.get("GITHUB_ACTIONS"), os.environ.get("RUNNER_ENVIRONMENT"),
                os.environ.get("RUNNER_OS"), os.environ.get("LANVERIQ_SYNTHETIC_PF01_PAIRING"),
                os.environ.get("LANVERIQ_SYNTHETIC_PF01_BROWSER"),
                os.environ.get("LANVERIQ_SYNTHETIC_BROWSER_PROBE"),
                os.environ.get("LANVERIQ_SYNTHETIC_NEXTJS_PROBE")) != (
                    "true", "github-hosted", "Linux", "1", "1", "1", "1"):
            raise RuntimeError("explicit isolated browser fixture required")
        sys.excepthook = safe_failure
        self.playwright = sync_playwright().start()
        self.browser = self.playwright.chromium.launch(headless=True, args=[
            "--host-resolver-rules=MAP console.lanveriq.internal 127.0.0.1",
            "--no-proxy-server"])
        atexit.register(self.close)
        self.context = self.browser.new_context(ignore_https_errors=False,
                                                accept_downloads=False, service_workers="block")
        self.rejected = []
        self.context.route(re.compile(r"^(?!https://console\.lanveriq\.internal(?::443)?(?:/|$)).+"),
                           self.deny_external)
        self.page = self.context.new_page()
        self.page.set_default_timeout(15000)
        self.page.on("websocket", lambda _: self.rejected.append("websocket"))
        response = self.page.goto(ORIGIN + "/synthetic-pf01-enrollment", wait_until="domcontentloaded")
        assert response is not None and response.status == 200
        expect(self.page.get_by_role("heading", name="设备注册管理候选")).to_be_visible()
        expect(self.page.locator("main[data-candidate-status='signed_out']")).to_be_visible()
        self.page.get_by_label("合成管理员账号").fill("synthetic-owner")
        self.page.get_by_label("一次性合成密码").fill(password)
        self.page.get_by_role("button", name="安全登录并获取授权设备").click()
        expect(self.page.locator("main[data-candidate-status='ready']")).to_be_visible(timeout=30000)
        print("PASS: actual Chromium console login", flush=True)

    def deny_external(self, route):
        self.rejected.append("external origin")
        route.abort()

    def close(self):
        try:
            self.browser.close()
        finally:
            self.playwright.stop()

    @staticmethod
    def require_response(response, expected):
        # Preserve the HTTP contract and emit only bounded status/booleans.
        # No request URLs, header values, response body or credentials.
        no_store = "no-store" in response.headers.get("cache-control", "")
        if response.status != expected or not no_store:
            print(f"FAIL: PF-01 response status={response.status} expected={expected} "
                  f"no_store={no_store} retry_after_present={'retry-after' in response.headers}",
                  file=sys.stderr, flush=True)
            raise AssertionError("unexpected enrollment response")

    def action(self, path, method, status, click, expected_body=None):
        with self.page.expect_response(lambda r: r.url == ORIGIN + path and r.request.method == method) as response:
            click()
        r = response.value
        self.require_response(r, status)
        if expected_body is not None:
            assert r.request.post_data_json == expected_body
        assert not self.rejected
        return r.json()

    def assert_group_unselected(self):
        expect(self.page.get_by_role("combobox", name="授权设备组")).to_have_text("请选择授权设备组")
        expect(self.page.get_by_role("button", name="生成五分钟一次性注册凭据")).to_be_disabled()
        expect(self.page.locator("output[aria-label='一次性注册凭据']")).to_have_count(0)

    def choose_group(self, group):
        self.page.get_by_role("combobox", name="授权设备组").click()
        self.page.get_by_role("option", name=group["name"], exact=True).click()
        expect(self.page.get_by_text("签发目标：" + group["name"] + " · " + group["id"],
                                     exact=True)).to_be_visible()
        expect(self.page.get_by_role("button", name="生成五分钟一次性注册凭据")).to_be_enabled()

    def selection(self):
        result = self.action("/api/v1/enrollments/selection", "GET", 200,
                             lambda: self.page.get_by_role("button", name="加载授权设备组与待审核设备").click())
        expect(self.page.get_by_text("已获取当前授权分页。", exact=True)).to_be_visible()
        expect(self.page.locator('[aria-label="注册分页"]')).to_be_visible()
        if result["groups"]:
            self.assert_group_unselected()
        return result

    def issue(self, group):
        self.assert_group_unselected()
        self.choose_group({"name": "SyntheticQA", "id": group})
        self.page.get_by_role("combobox", name="授权设备组").click()
        self.page.get_by_role("option", name="请选择授权设备组", exact=True).click()
        self.assert_group_unselected()
        self.choose_group({"name": "SyntheticQA", "id": group})
        result = self.action("/api/v1/enrollments", "POST", 201,
                             lambda: self.page.get_by_role("button", name="生成五分钟一次性注册凭据").click(),
                             expected_body={"group_id": group})
        expect(self.page.get_by_text("签发目标：SyntheticQA · " + group, exact=True)).to_be_visible()
        print("PASS: browser requires explicit group choice and displays exact issuance target", flush=True)
        expect(self.page.locator("output[aria-label='一次性注册凭据']")).to_be_visible()
        assert self.page.locator("output[aria-label='一次性注册凭据']").inner_text() == result["token"]
        self.page.get_by_role("button", name="清除显示").click()
        expect(self.page.locator("output[aria-label='一次性注册凭据']")).to_have_count(0)
        return result

    def review(self, device):
        self.page.get_by_role("combobox", name="待审核设备").click()
        self.page.get_by_role("option", name="SyntheticQA · " + device, exact=True).click()
        result = self.action("/api/v1/devices/" + device + "/enrollment-csr", "GET", 200,
                             lambda: self.page.get_by_role("button", name="读取公有 CSR").click())
        expect(self.page.locator("#pf01-public-csr")).to_be_visible()
        assert self.page.locator("#pf01-public-csr").input_value() == result["publicPem"]
        public_review = json.loads(self.page.locator("#so01-public-review").input_value())
        assert public_review == result
        return public_review

    def reject_wrong_digest(self, device, digest, pem):
        # A deliberate negative request from the same real browser session,
        # not an intercepted response or a second login.
        status = self.page.evaluate("""async ([path, body]) => {
            const csrf = await fetch('/api/v1/auth/csrf', {cache:'no-store', credentials:'same-origin'});
            if (!csrf.ok) return 0;
            const value = await csrf.json();
            const response = await fetch(path, {method:'POST', cache:'no-store', credentials:'same-origin',
                redirect:'error', headers:{'Content-Type':'application/json','X-CSRF-TOKEN':value.csrfToken},
                body:JSON.stringify(body)});
            return response.status;
        }""", ["/api/v1/devices/" + device + "/client-certificates",
               {"csr_sha256": digest, "certificate_chain_pem": pem}])
        assert status == 404

    def register(self, device, pem):
        self.page.locator("#pf01-public-leaf").fill(pem)
        result = self.action("/api/v1/devices/" + device + "/client-certificates", "POST", 201,
                             lambda: self.page.get_by_role("button", name="登记已审核证书").click())
        expect(self.page.get_by_text("证书已登记，等待设备 mTLS 激活。指纹：" + result["fingerprint"],
                                    exact=True)).to_be_visible()
        expect(self.page.locator("#pf01-public-leaf")).to_have_count(0)
        handoff = self.page.locator("#pf01-public-handoff")
        expect(handoff).to_be_visible()
        assert json.loads(handoff.input_value()) == {
            "fingerprint": result["fingerprint"], "pem": pem.strip() + "\n"
        }
        self.page.get_by_role("button", name="清除交付材料").click()
        expect(handoff).to_have_count(0)
        print("PASS: browser displayed exact registered public leaf handoff and cleared it", flush=True)
        return result

    def pagination(self, sql):
        """Actual selection buttons against disposable PG18 metadata only."""
        assert sql("SELECT count(*) FROM device_groups WHERE name LIKE 'PF01Page-%'") == "0"
        assert sql("SELECT count(*) FROM devices") == "1"
        # Start with a refill interval even if the preceding registration was
        # fast. A longer native run must not be required for the browser to pass.
        next_page_at = time.monotonic() + PAGINATION_INTERVAL_SECONDS

        def pace_page():
            remaining = next_page_at - time.monotonic()
            if remaining > 0:
                time.sleep(remaining)

        def paced(action):
            nonlocal next_page_at
            pace_page()
            result = action()
            # Measure from completion, not start: each successful request gets
            # a full refill interval before the next explicit page operation.
            next_page_at = time.monotonic() + PAGINATION_INTERVAL_SECONDS
            return result

        before = paced(self.selection)
        assert len(before["groups"]) == 1 and not before["pending"]
        # Reuse the server integration test's synthetic metadata pattern.
        # No real CSR, token, credential, signer or additional registration.
        try:
            sql("""
                WITH added AS (
                    INSERT INTO device_groups(name)
                    SELECT 'PF01Page-' || i FROM generate_series(1,101) i RETURNING id
                )
                INSERT INTO user_role_scopes(user_id,role_id,device_group_id)
                SELECT u.id,r.id,added.id FROM added CROSS JOIN roles r CROSS JOIN users u
                WHERE r.code='owner_security_admin' AND u.normalized_login='synthetic-owner'
            """)
            owned = sql("""
                SELECT id FROM device_groups WHERE name LIKE 'PF01Page-%' ORDER BY id
            """).splitlines()
            assert len(owned) == 101
            assert all(re.fullmatch(r"[0-9a-f-]{36}", item) for item in owned)
            for group in (owned[0], owned[-1]):
                sql(f"""
                    WITH added AS (
                        INSERT INTO devices(group_id,enrollment_state)
                        SELECT '{group}','pending_certificate' FROM generate_series(1,101)
                        RETURNING id
                    )
                    INSERT INTO device_enrollment_csrs(device_id,csr_pem_public,
                        csr_sha256_digest,csr_spki_digest,pending_expires_at)
                    SELECT id,'synthetic-csr-public-only',repeat(md5(id::text),2),
                        repeat(md5('spki-' || id::text),2),clock_timestamp()+INTERVAL '1 hour'
                    FROM added
                """)
            outside = sql("""
                INSERT INTO device_groups(name) VALUES ('PF01Page-outside') RETURNING id
            """)
            assert re.fullmatch(r"[0-9a-f-]{36}", outside)

            def request_page(label, group_after=None, pending_after=None):
                with self.page.expect_response(
                        lambda r: r.url == ORIGIN + "/api/v1/enrollments/selection"
                        and r.request.method == "GET") as response:
                    self.page.get_by_role("button", name=label, exact=True).click()
                r = response.value
                self.require_response(r, 200)
                request_headers = r.request.all_headers()
                assert request_headers.get("x-enrollment-groups-after") == group_after
                assert request_headers.get("x-enrollment-pending-after") == pending_after
                expect(self.page.get_by_text("已获取当前授权分页。", exact=True)).to_be_visible()
                assert not self.rejected
                data = r.json()
                if data["groups"]:
                    self.assert_group_unselected()
                return data

            def click_page(label, group_after=None, pending_after=None):
                return paced(lambda: request_page(label, group_after, pending_after))

            first = paced(self.selection)
            first_groups = [g["id"] for g in first["groups"]]
            first_pending = [p["deviceId"] for p in first["pending"]]
            expected_groups = sorted([before["groups"][0]["id"], *owned])
            assert first_groups == expected_groups[:100]
            assert len(first_pending) == 100 and first["groupsTruncated"] and first["pendingTruncated"]
            assert all(p["groupId"] == owned[0] for p in first["pending"])
            # Select a real returned row, then use the actual pagination button.
            self.choose_group(first["groups"][0])
            selected = first["pending"][0]
            self.page.get_by_role("combobox", name="待审核设备").click()
            self.page.get_by_role("option", name=selected["groupName"] + " · " + selected["deviceId"],
                                  exact=True).click()
            expect(self.page.get_by_role("button", name="读取公有 CSR")).to_be_enabled()
            more = click_page("本组页更多待审核设备", pending_after=first_pending[-1])
            assert more["groups"] == first["groups"] and not more["pendingTruncated"]
            assert len(more["pending"]) == 1
            assert more["pending"][0]["deviceId"] not in first_pending
            assert more["pending"][0]["groupId"] == owned[0]
            expect(self.page.get_by_role("button", name="读取公有 CSR")).to_be_disabled()
            expect(self.page.locator("#pf01-public-csr")).to_have_count(0)
            self.choose_group(more["groups"][0])
            second = click_page("下一页设备组", group_after=first_groups[-1])
            assert [g["id"] for g in second["groups"]] == expected_groups[100:]
            assert not second["groupsTruncated"] and second["pendingTruncated"]
            assert len(second["pending"]) == 100
            assert all(p["groupId"] == owned[-1] for p in second["pending"])
            self.choose_group(second["groups"][0])
            second_more = click_page("本组页更多待审核设备", group_after=first_groups[-1],
                                     pending_after=second["pending"][-1]["deviceId"])
            assert second_more["groups"] == second["groups"]
            assert len(second_more["pending"]) == 1 and not second_more["pendingTruncated"]
            assert second_more["pending"][0]["deviceId"] not in {p["deviceId"] for p in second["pending"]}
            # Revoke a scope while the browser is open, then traverse again.
            sql(f"DELETE FROM user_role_scopes WHERE device_group_id='{owned[-1]}'")
            home = click_page("返回首页")
            assert [g["id"] for g in home["groups"]] == first_groups
            revoked = click_page("下一页设备组", group_after=first_groups[-1])
            assert [g["id"] for g in revoked["groups"]] == expected_groups[100:-1]
            assert not revoked["pending"] and not revoked["pendingTruncated"]
            assert outside not in {g["id"] for g in first["groups"] + second["groups"] + revoked["groups"]}
            print("PASS: actual Chromium group/pending pagination, combined headers, cleared selection and live scope denial",
                  flush=True)
        finally:
            sql("""
                BEGIN;
                DELETE FROM device_enrollment_csrs WHERE device_id IN (
                    SELECT d.id FROM devices d JOIN device_groups g ON d.group_id=g.id
                    WHERE g.name LIKE 'PF01Page-%');
                DELETE FROM devices WHERE group_id IN (
                    SELECT id FROM device_groups WHERE name LIKE 'PF01Page-%');
                DELETE FROM user_role_scopes WHERE device_group_id IN (
                    SELECT id FROM device_groups WHERE name LIKE 'PF01Page-%');
                DELETE FROM device_groups WHERE name LIKE 'PF01Page-%';
                COMMIT;
            """)
            assert sql("SELECT count(*) FROM device_groups WHERE name LIKE 'PF01Page-%'") == "0"
            assert sql("SELECT count(*) FROM devices") == "1"
        restored = paced(self.selection)
        assert restored == before
        print("PASS: browser pagination fixture cleanup restored original one-device scope", flush=True)

    def expect_connectivity(self, device, status, label, *, heartbeat_received):
        self.page.get_by_role("button", name="手动刷新").click()
        expect(self.page.locator("main[data-candidate-status='ready']")).to_be_visible(timeout=30000)
        result = self.page.evaluate("""async (id) => {
            const r = await fetch('/api/v1/devices', {cache:'no-store', credentials:'same-origin'});
            if (!r.ok) return null;
            return (await r.json()).items.find(item => item.device_id === id);
        }""", device)
        assert result is not None and result["enrollment_state"] == "active"
        assert result["connectivity_status"] == status
        assert (result["heartbeat_received_at"] is not None) == heartbeat_received
        row = self.page.get_by_role("row").filter(has=self.page.get_by_text(result["label"], exact=True))
        expect(row.get_by_text(label, exact=True)).to_be_visible(timeout=30000)

    def finish(self, device):
        # This module is only the dedicated hosted probe's browser adapter.
        # Reuse its existing scoped database executor rather than adding a
        # second DB access path or changing the in-flight core TLS probe.
        parent = sys.modules["__main__"]
        if os.path.basename(getattr(parent, "__file__", "")) != "verify-pf01-pairing.py":
            raise RuntimeError("dedicated disposable probe required")
        self.pagination(parent.sql)
        self.page.get_by_role("button", name="手动刷新").click()
        expect(self.page.locator("main[data-candidate-status='ready']")).to_be_visible(timeout=30000)
        # The same existing directory is used; verify its actual authorized API
        # response without making a second registration request.
        result = self.page.evaluate("""async () => {
            const r = await fetch('/api/v1/devices', {cache:'no-store',credentials:'same-origin'});
            return r.ok ? await r.json() : null;
        }""")
        assert result is not None and device in str(result)
        self.page.get_by_role("button", name="登出并清除数据").click()
        expect(self.page.locator("main[data-candidate-status='signed_out']")).to_be_visible(timeout=30000)
        expect(self.page.locator("output[aria-label='一次性注册凭据']")).to_have_count(0)
        assert self.page.evaluate("""async () => (await fetch('/api/v1/enrollments/selection',
            {cache:'no-store',credentials:'same-origin'})).status""") == 401
        assert not self.rejected
        atexit.unregister(self.close)
        self.close()
