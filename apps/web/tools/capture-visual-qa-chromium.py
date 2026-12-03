#!/usr/bin/env python3
"""NXT-18: deterministic, synthetic-safe screenshot and visual-layout checks.

Runs exclusively against the *ordinary disconnected* production-built Next.js
preview at 127.0.0.1:3100, BEFORE any temporary synthetic test route exists.
Screen captures contain no credentials, devices, session cookies or real data.
A screenshot is REVIEW EVIDENCE, not a pixel-perfect golden-image assertion.
"""
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

BASE = "http://127.0.0.1:3100"
# Keep this explicit disconnected route set aligned with verify-preview-chromium.
# The format-valid UUID is an existing synthetic path, not a real device.
ROUTES = ("overview", "devices", "monitoring", "alerts", "enrollment",
          "policies", "reports", "settings", "design-system", "login",
          "devices/00000000-0000-7000-8000-000000000001")
VIEWPORTS = (
    (320, 720, "compact-mobile"),
    (390, 844, "mobile"),
    (768, 1024, "tablet"),
    (1280, 900, "desktop-1280"),
    (1440, 900, "desktop"),
)


def require(ok, reason):
    if not ok:
        raise AssertionError("NXT-18 visual gate: " + reason)


def allowed(url):
    try:
        parsed = urlsplit(url)
        return (
            parsed.scheme == "http" and parsed.hostname == "127.0.0.1"
            and parsed.port == 3100 and parsed.username is None
            and parsed.password is None
            and not parsed.path.startswith(("/api/", "/actuator/", "//"))
        )
    except ValueError:
        return False


def measure(page):
    return page.evaluate("""() => {
      const read = (selector) => {
        const el = document.querySelector(selector);
        if (!el) return null;
        const bounds = el.getBoundingClientRect();
        const style = getComputedStyle(el);
        return {
          width: Math.round(bounds.width),
          height: Math.round(bounds.height),
          x: Math.round(bounds.x),
          y: Math.round(bounds.y),
          display: style.display,
          color: style.color,
          background: style.backgroundColor
        };
      };
      return {
        rootBackground: getComputedStyle(document.documentElement)
          .getPropertyValue('--background').trim(),
        rootViolet: getComputedStyle(document.documentElement)
          .getPropertyValue('--lan-violet').trim(),
        viewportWidth: window.innerWidth,
        documentWidth: document.documentElement.scrollWidth,
        main: read('main'),
        heading: read('h1'),
        sidebar: read('.bc-console .sidebar'),
        topbar: read('.bc-console .topbar'),
        hero: read('.bc-overview .overview-hero'),
        directory: read('.directory-panel')
      };
    }""")


def measure_primary_contrast(page, route):
    # Measure actual opaque computed colors for essential text, not disabled
    # controls, decorative icons or marketing graphics. This is a targeted
    # WCAG AA regression check, not a full accessibility certification.
    selectors = (".bc-login-form h1", ".bc-login-form .login-intro",
                 ".bc-login-form .login-fields label", ".bc-login-boundary",
                 ".bc-login-form .warning-banner > span") if route == "login" else (
                     "h1", ".bc-console .breadcrumb strong",
                     ".bc-console .footer", ".bc-console .nav-item.selected",
                     ".bc-console .directory-feedback p", ".bc-nav-planned",
                     ".bc-state-tag", ".bc-design-rule",
                     ".bc-module-description", ".bc-planned-empty p",
                     ".bc-module-next p", ".bc-feature-number",
                     ".metric-hint", ".metric-card-unconnected",
                     ".bc-chart-footnote", ".lv-evidence-description",
                     ".bc-assets-footnote", ".section-aside",
                     ".sidebar-notice small", ".disabled-actions p")
    results = page.evaluate("""(selectors) => {
      const parse = value => {
        const match = value.match(/^rgba?\\(([^)]+)\\)$/);
        return match ? match[1].split(',').map(Number) : null;
      };
      const lum = rgb => rgb.slice(0, 3).map(c => {
        const v = c / 255;
        return v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4;
      }).reduce((n, c, i) => n + c * [.2126,.7152,.0722][i], 0);
      return selectors.flatMap(selector => [...document.querySelectorAll(selector)]
        .filter(el => el.getClientRects().length > 0)
        .map(el => {
          const fg = parse(getComputedStyle(el).color);
          let bg = null;
          for (let node = el; node; node = node.parentElement) {
            const style = getComputedStyle(node);
            if (style.backgroundImage !== 'none') break;
            const color = parse(style.backgroundColor);
            if (color && (color.length === 3 || color[3] === 1)) { bg = color; break; }
            if (color && color[3] !== 0) break;
          }
          if (!fg || !bg || (fg.length === 4 && fg[3] !== 1))
            return {selector, ratio: null};
          const a = lum(fg), b = lum(bg);
          return {selector, ratio: (Math.max(a,b)+.05)/(Math.min(a,b)+.05)};
        }));
    }""", list(selectors))
    require(results, "no primary text contrast samples on " + route)
    for result in results:
        require(result["ratio"] is not None and result["ratio"] >= 4.5,
                "primary text contrast below 4.5:1 or unmeasurable on "
                + route + " " + result["selector"] + " " + str(result["ratio"]))
    return results


def run():
    from playwright.sync_api import sync_playwright

    directory = os.environ.get("LANVERIQ_NXT18_VISUAL_DIR")
    require(directory and os.environ.get("GITHUB_ACTIONS") == "true",
            "screenshots are only permitted inside isolated GitHub Actions")
    output = Path(directory)
    output.mkdir(parents=True, exist_ok=True)

    records = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            for width, height, label in VIEWPORTS:
                context = browser.new_context(
                    viewport={"width": width, "height": height},
                    device_scale_factor=1,
                    reduced_motion="reduce", service_workers="block",
                    accept_downloads=False,
                )
                rejected = []
                context.route("**/*", lambda route: route.continue_()
                              if allowed(route.request.url) else
                              (rejected.append("non-preview request"), route.abort()))
                try:
                    page = context.new_page()
                    page.on("websocket", lambda _: rejected.append("websocket"))
                    for route in ROUTES:
                        response = page.goto(BASE + "/" + route,
                                             wait_until="networkidle", timeout=25000)
                        require(response is not None and response.status == 200,
                                "missing " + route + " at " + label)
                        require(page.locator("h1").first.is_visible(),
                                "hidden heading on " + route + " at " + label)
                        if route == "login":
                            require(page.locator("#login-username").is_disabled()
                                    and page.locator("#login-password").is_disabled()
                                    and page.locator("form").count() == 0,
                                    "credentials were enabled during capture")
                        else:
                            require(page.get_by_role("status").filter(
                                has_text="独立预览 · 不含真实数据").count() >= 1,
                                "missing preview-only warning")
                        page.evaluate("async () => { await document.fonts.ready; return true; }")
                        metrics = measure(page)
                        metrics["primaryTextContrast"] = measure_primary_contrast(page, route)
                        if route.startswith("devices/"):
                            # Each real Base UI detail tab has a distinct absence
                            # of evidence message; test every visible state.
                            tab_samples = {}
                            for tab_label, status in (("网络", "restricted"),
                                                  ("健康", "unverified"),
                                                  ("硬件", "unconnected")):
                                page.get_by_role("tab", name=tab_label, exact=True).click()
                                require(page.locator(
                                    '[role="note"][data-evidence-status="' + status + '"]'
                                ).is_visible(), "detail evidence state missing: " + status)
                                tab_samples[status] = measure_primary_contrast(page, route)
                            metrics["detailTabContrast"] = tab_samples
                        require(metrics["rootBackground"] == "#f5f7fa" and
                                metrics["rootViolet"] == "#4d5fc9",
                                "brand tokens changed on " + route)
                        require(metrics["documentWidth"] <= width + 2,
                                "document horizontal overflow on " + route + " " + label)
                        require(metrics["heading"] is not None and
                                metrics["heading"]["width"] > 80,
                                "collapsed page title on " + route + " " + label)
                        if route != "login":
                            if 751 <= width <= 950:
                                # Tablet keeps desktop navigation, but the title
                                # must not wrap or collide with the search trigger.
                                header = page.locator(".breadcrumb strong").evaluate("""el => {
                                  const range = document.createRange();
                                  range.selectNodeContents(el);
                                  const search = document.querySelector(".bc-global-search");
                                  return {
                                    lines: range.getClientRects().length,
                                    titleRight: el.getBoundingClientRect().right,
                                    searchLeft: search.getBoundingClientRect().left,
                                    searchWidth: search.getBoundingClientRect().width
                                  };
                                }""")
                                require(header["lines"] == 1 and
                                        header["titleRight"] < header["searchLeft"] and
                                        header["searchWidth"] >= 44,
                                        "tablet header title/search collision on " + route)
                                metrics["tabletHeader"] = header
                            require(metrics["main"] is not None and
                                    metrics["main"]["width"] <= width + 2,
                                    "console main exceeds " + label)
                            if width <= 750:
                                require(metrics["sidebar"]["display"] == "none" and
                                        page.get_by_role(
                                            "button", name="打开导航").is_visible(),
                                        "mobile layout failed to use native Dialog trigger")
                            else:
                                require(metrics["sidebar"]["display"] != "none" and
                                        metrics["sidebar"]["width"] >= 220,
                                        "tablet/desktop nav unexpectedly hidden")
                            if route == "devices":
                                require(metrics["directory"] is not None,
                                        "missing operational directory card")
                                if width == 1440:
                                    require(metrics["directory"]["y"] < 750,
                                            "asset list fell below desktop first viewport")
                        filename = label + "-" + route.replace("/", "-") + ".png"
                        page.screenshot(
                            path=str(output / filename),
                            full_page=True,
                            animations="disabled", caret="hide",
                        )
                        records.append({
                            "viewport": label,
                            "width": width,
                            "height": height,
                            "route": "/" + route,
                            "screenshot": filename,
                            "metrics": metrics,
                            "disconnectedOnly": True,
                        })
                    require(context.cookies() == [], "unexpected browser cookies")
                    require(not rejected, "unexpected non-preview network request")
                finally:
                    context.close()
        finally:
            browser.close()

    # A manifest count alone cannot prove that distinct screenshots exist.
    # Reject overwritten filenames, missing viewport/route pairs or stale PNGs.
    expected_pairs = {(label, "/" + route) for _, _, label in VIEWPORTS
                      for route in ROUTES}
    actual_pairs = {(record["viewport"], record["route"]) for record in records}
    names = [record["screenshot"] for record in records]
    require(actual_pairs == expected_pairs and len(records) == len(expected_pairs),
            "incomplete or duplicated viewport/route matrix")
    require(len(set(names)) == len(records), "duplicate screenshot filenames")
    require(set(names) == {path.name for path in output.glob("*.png")},
            "missing or unexpected screenshot files")
    require(all((output / name).stat().st_size > 0 for name in names),
            "empty screenshot file")
    (output / "manifest.json").write_text(
        json.dumps({
            "scope": "NXT-18 disconnected-only design review",
            "productionData": False,
            "visualDiffGoldenBaseline": False,
            "captures": records,
        }, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (output / "README.txt").write_text(
        "Lanveriq NXT-18 isolated UI screenshots.\n"
        f"All {len(records)} captures are disconnected public-preview pages only; "
        "no synthetic device fixtures, credentials or business data.\n"
        "The accompanying manifest contains layout geometry and design tokens.\n"
        "Screenshots are for visual review, NOT automated pixel-diff approval.\n",
        encoding="utf-8",
    )
    require(len(records) == len(ROUTES) * len(VIEWPORTS),
            "not all visual captures completed")
    print(f"NXT-18 VISUAL QA PASS: {len(records)} screenshot captures, "
          f"{len(ROUTES)} routes, {len(VIEWPORTS)} responsive viewports, "
          "isolated requests, disconnected states and layout metrics.")


if __name__ == "__main__":
    run()
