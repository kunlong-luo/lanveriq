"""Real browser-only positive admin actions for the existing disposable PF-01 probe."""
import atexit
import json
import os
import re
import sys

from playwright.sync_api import sync_playwright, expect

ORIGIN = "https://console.lanveriq.internal"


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

    def action(self, path, method, status, click):
        with self.page.expect_response(lambda r: r.url == ORIGIN + path and r.request.method == method) as response:
            click()
        r = response.value
        assert r.status == status and "no-store" in r.headers.get("cache-control", "")
        assert not self.rejected
        return r.json()

    def selection(self):
        result = self.action("/api/v1/enrollments/selection", "GET", 200,
                             lambda: self.page.get_by_role("button", name="加载授权设备组与待审核设备").click())
        expect(self.page.get_by_text("已获取当前授权分页。", exact=True)).to_be_visible()
        expect(self.page.locator('[aria-label="注册分页"]')).to_be_visible()
        return result

    def issue(self, group):
        self.page.get_by_role("combobox", name="授权设备组").click()
        self.page.get_by_role("option", name="SyntheticQA", exact=True).click()
        result = self.action("/api/v1/enrollments", "POST", 201,
                             lambda: self.page.get_by_role("button", name="生成五分钟一次性注册凭据").click())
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
        return result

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

    def finish(self, device):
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
