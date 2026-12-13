#!/usr/bin/env python3
"""CI-only real Chromium proof for one Rust-origin device on the SAME PG18.

No dummy API, screenshots, traces, deployed UI route, TLS bypass or real user
data. The temporary test page renders the existing StagedConsoleWorkspace.
"""
import json
import os
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import math

from playwright.sync_api import sync_playwright

ORIGIN = "https://console.lanveriq.internal"
DEVICE = "00000000-0000-7000-8000-000000000001"
UNSCOPED = "00000000-0000-7000-8000-000000000099"

HEARTBEAT_HTTP_ROUNDS = 3
HEARTBEAT_HTTP_CALLERS = (1, 4)
HEARTBEAT_HTTP_WARMUPS = 4
HEARTBEAT_HTTP_SAMPLES = 32
HEARTBEAT_HTTP_RECEIPTS = (HEARTBEAT_HTTP_ROUNDS * len(HEARTBEAT_HTTP_CALLERS)
                           * (HEARTBEAT_HTTP_WARMUPS + HEARTBEAT_HTTP_SAMPLES))


class BrowserGateFailure(Exception):
    """Only fixed source-authored gate names; never underlying request details."""


def require(value, name):
    if not value:
        raise BrowserGateFailure(name)


def verify_pf05_realtime(page, password, container):
    """Real Chromium WebSocket and actual Spring frames; no fake API or socket."""
    print("STAGE: PF-05 real TLS WSS admission and subscription", flush=True)
    def probe(device_id):
        return page.evaluate("""id => new Promise(resolve => {
          const ws=new WebSocket('wss://console.lanveriq.internal/ws');
          const result={opened:false,ready:false,accepted:false,rejected:false,code:0};
          let done=false;
          const finish=()=>{if(done)return;done=true;clearTimeout(timer);
            try{ws.close();}catch{}resolve(result);};
          const timer=setTimeout(finish,8000);
          ws.onopen=()=>{result.opened=true;};
          ws.onmessage=event=>{
            const m=JSON.parse(event.data);
            if(m.type==='system.ready'){result.ready=true;
              if(id)ws.send(JSON.stringify({protocol_version:1,type:'subscribe',
                request_id:'negative',device_ids:[id]}));else finish();}
            if(m.type==='subscription.accepted'){result.accepted=true;finish();}
            if(m.type==='subscription.rejected')result.rejected=true;
          };
          ws.onclose=event=>{result.code=event.code;finish();};
          ws.onerror=()=>{};
        })""", device_id)
    anonymous = probe(None)
    require(not anonymous["opened"] and not anonymous["ready"] and
            anonymous["code"] != 0, "pf05_anonymous_upgrade_denied")
    page.locator("#candidate-username").fill("synthetic-owner")
    page.locator("#candidate-password").fill(password)
    page.get_by_role("button", name="安全登录并获取授权设备").click()
    page.locator("main[data-candidate-status='ready']").wait_for(timeout=30000)
    denied = probe(UNSCOPED)
    require(denied["opened"] and denied["ready"] and denied["rejected"] and
            not denied["accepted"] and denied["code"] == 1008,
            "pf05_real_cross_group_subscription_denied")
    # Capture real native sockets solely to close one on demand.
    page.add_init_script("""(() => {
      const Native=window.WebSocket;
      const sockets=[];
      window.__pf05Sockets=sockets;
      window.__pf05CloseCodes=[];
      window.WebSocket=class extends Native{
        constructor(...args){super(...args);sockets.push(this);
          this.addEventListener('close',event=>window.__pf05CloseCodes.push(event.code));}
      };
    })()""")
    events=[]
    def observe(ws):
        def received(raw):
            try:
                frame=json.loads(raw)
                if frame.get("type") in ("system.ready","subscription.accepted",
                                           "system.resync_required"):
                    events.append(frame["type"])
            except (TypeError, ValueError):
                pass
        ws.on("framereceived", received)
    page.on("websocket", observe)
    page.on("request", lambda request: events.append("REST_LIST")
            if request.url.endswith("/api/v1/devices?limit=10") else None)
    response=page.goto(ORIGIN+"/synthetic-console-route/monitoring",
                       wait_until="domcontentloaded", timeout=30000)
    require(response is not None and response.status == 200,
            "pf05_edge_authorized_monitoring")
    feed=page.locator("[data-monitoring-feed='synchronized']")
    feed.wait_for(timeout=30000)
    require(page.locator(".device-table tbody th[scope='row'] strong").all_text_contents()
            == ["RustToConsoleSynthetic"] and
            page.get_by_test_id("route-metric-已授权设备总数").text_content()=="1",
            "pf05_authoritative_scope_dom")
    def check_order(sequence):
        require("system.ready" in sequence and "subscription.accepted" in sequence,
                "pf05_real_ready_and_ack")
        a=sequence.index("system.ready")
        b=sequence.index("subscription.accepted",a+1)
        require("REST_LIST" in sequence[a+1:b] and "REST_LIST" in sequence[b+1:],
                "pf05_post_subscription_rest_order")
    check_order(events)
    page.locator(".device-detail-link").first.click()
    page.get_by_role("region",name="当前已授权设备详情").wait_for(timeout=30000)
    require(page.get_by_role("region",name="当前已授权设备详情").get_by_text(
            "RustToConsoleSynthetic",exact=True).count()==1,"pf05_scoped_detail")
    page.get_by_role("button",name="返回监控列表").click()
    feed.wait_for(timeout=30000)
    require(page.locator(".device-table tbody tr").count()==1,"pf05_return_to_list")
    before=len(events)
    require(page.evaluate("""() => {
      const s=window.__pf05Sockets.filter(x=>x.readyState===1);
      if(s.length!==1)return false;s[0].close(4000,'synthetic reconnect');return true;
    }"""),"pf05_close_one_live_socket")
    page.locator("[data-monitoring-feed='reconnecting']").wait_for(timeout=10000)
    require(page.locator(".device-table tbody tr").count()==0,"pf05_disconnect_clears_rows")
    feed.wait_for(timeout=30000)
    check_order(events[before:])
    require(page.locator(".device-table tbody tr").count()==1,"pf05_reconnected_scope")
    before=len(events)
    deadline=time.monotonic()+85
    while time.monotonic()<deadline:
        page.wait_for_timeout(250)
        tail=events[before:]
        if "system.resync_required" in tail and "REST_LIST" in tail[tail.index("system.resync_required")+1:]:
            break
    else:
        raise BrowserGateFailure("pf05_periodic_real_hint_and_rest")
    feed.wait_for(timeout=30000)
    page.get_by_role("button",name="安全登出").click()
    page.locator("main[data-route-state='signed_out']").wait_for(timeout=30000)
    require(page.locator(".device-table tbody tr").count()==0 and
            page.locator("[data-monitoring-feed]").count()==0,"pf05_logout_clears_feed")
    print("PASS: PF-05 native WSS anonymous/cross-group denial, exact real subscription, "
          "post-ACK REST, scoped detail, actual reconnect, periodic hint and logout",flush=True)
    verify_pf05_live_scope_revocation(page, password, container)

def verify_pf05_live_scope_revocation(page, password, container):
    """Remove exactly one disposable grant while a real browser is subscribed.
    Restore the exact original grant only after the browser has logged out or
    been closed. No real account, installed device, or certificate is modified.
    """
    require(os.environ.get("GITHUB_ACTIONS") == "true" and
            os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted" and
            os.environ.get("LANVERIQ_SYNTHETIC_PF05_WSS") == "1" and
            re.fullmatch(r"[0-9a-f]{12,64}", container) is not None,
            "pf05_live_revoke_disposable_scope")
    def sql(statement):
        result = subprocess.run(
            ["docker", "exec", "-i", container, "psql", "-U", "lanveriq",
             "-d", "lanveriq", "-XAtq", "-v", "ON_ERROR_STOP=1"],
            input=statement, text=True, capture_output=True, timeout=20, check=False)
        require(result.returncode == 0, "pf05_live_revoke_sql")
        return result.stdout.strip()
    scope = ("s.user_id=u.id AND s.role_id=r.id AND s.device_group_id=g.id "
             "AND u.normalized_login='synthetic-owner' AND r.code='it_operator' "
             "AND g.name='synthetic-batch-a-http'")
    from_scope = " FROM user_role_scopes s, users u, roles r, device_groups g WHERE " + scope
    require(sql("SELECT count(*)" + from_scope + ";") == "1",
            "pf05_exact_original_grant")
    original = sql("SELECT to_char(s.granted_at AT TIME ZONE 'UTC',"
                   """'YYYY-MM-DD"T"HH24:MI:SS.US"Z"')""" + from_scope + ";")
    require(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{6}Z",
                         original) is not None, "pf05_original_grant_timestamp")
    page.goto(ORIGIN+"/synthetic-rust-chain", wait_until="domcontentloaded", timeout=30000)
    page.locator("main[data-candidate-status='signed_out']").wait_for(timeout=30000)
    page.locator("#candidate-username").fill("synthetic-owner")
    page.locator("#candidate-password").fill(password)
    page.get_by_role("button", name="安全登录并获取授权设备").click()
    page.locator("main[data-candidate-status='ready']").wait_for(timeout=30000)
    page.goto(ORIGIN+"/synthetic-console-route/monitoring",
              wait_until="domcontentloaded", timeout=30000)
    page.locator("[data-monitoring-feed='synchronized']").wait_for(timeout=30000)
    require(page.locator(".device-table tbody tr").count()==1,
            "pf05_live_revoke_initial_scope")
    count = page.evaluate("window.__pf05Sockets.length")
    require(count == 1, "pf05_live_revoke_one_connection")
    removed = False
    logged_out = False
    try:
        affected = sql("WITH removed AS (DELETE FROM user_role_scopes s USING "
                       "users u, roles r, device_groups g WHERE " + scope +
                       " RETURNING s.user_id) SELECT count(*) FROM removed;")
        removed = affected == "1"
        require(removed, "pf05_live_revoke_exactly_one")
        page.locator("main[data-route-state='locked']").wait_for(timeout=25000)
        require(page.evaluate("window.__pf05CloseCodes.includes(1008)"),
                "pf05_live_revoke_policy_close")
        require(page.locator(".device-table tbody tr").count()==0 and
                page.get_by_test_id("route-metric-已授权设备总数").count()==0 and
                page.locator("[data-monitoring-feed]").count()==0,
                "pf05_live_revoke_erases_data")
        page.wait_for_timeout(2200)
        require(page.evaluate("window.__pf05Sockets.length") == count,
                "pf05_live_revoke_no_retry")
        denied = page.evaluate("""async id=>{
          const r=await fetch('/api/v1/devices/'+id,{credentials:'same-origin',
            cache:'no-store',redirect:'error',mode:'same-origin'});
          return r.status;
        }""", DEVICE)
        require(denied==404, "pf05_live_revoke_detail_denied")
        page.get_by_role("button",name="验证安全登出").click()
        page.locator("main[data-route-state='signed_out']").wait_for(timeout=30000)
        logged_out = True
    finally:
        if not logged_out:
            page.close()
        if removed:
            restored = sql("WITH restored AS (INSERT INTO user_role_scopes "
                           "(user_id,role_id,device_group_id,granted_at) "
                           "SELECT u.id,r.id,g.id,TIMESTAMPTZ '" + original + "' "
                           "FROM users u,roles r,device_groups g "
                           "WHERE u.normalized_login='synthetic-owner' "
                           "AND r.code='it_operator' AND g.name='synthetic-batch-a-http' "
                           "RETURNING user_id) SELECT count(*) FROM restored;")
            require(restored=="1" and sql("SELECT count(*)"+from_scope+";")=="1",
                    "pf05_restore_exact_synthetic_grant")
    print("PASS: PF-05 real PG18 grant removal closes subscribed WSS with 1008, "
          "clears DOM, denies detail and prevents automatic retry; exact fixture grant restored",flush=True)




def measure_pf05_authorized_http(page, first_ids, cursor, last_id):
    """Bounded diagnostic baseline, not load, heartbeat API or INP."""
    require(len(first_ids)==10 and first_ids[0]==DEVICE and
            cursor==first_ids[-1], "pf05_http_baseline_scope")
    specs=[
        {"name":"list_first","path":"/api/v1/devices?limit=10","ids":first_ids},
        {"name":"list_next","path":"/api/v1/devices?limit=10&cursor="+cursor,"ids":[last_id]},
        {"name":"detail","path":"/api/v1/devices/"+DEVICE,"id":DEVICE},
        {"name":"overview","path":"/api/v1/monitoring/overview","total":11},
    ]
    print("PF05_HTTP_ENV="+json.dumps({
        "runner_os":os.environ.get("RUNNER_OS","unknown"),
        "image_os":os.environ.get("ImageOS","unknown"),
        "image_version":os.environ.get("ImageVersion","unknown"),
        "logical_cpus":os.cpu_count(),
        "kernel":os.uname().release,
        "browser":page.context.browser.version,
        "visible_devices":11,"page_size":10,"concurrent_measurement_callers":1,
        "rounds":3,"warmups_per_endpoint":5,"samples_per_endpoint":30,
        "timing":"browser performance.now through JSON decode; existing live socket may reconcile"
    },separators=(",",":")),flush=True)
    for round_no in range(1,4):
        results=page.evaluate("""async specs=>{
          async function read(spec){
            const start=performance.now();
            let status=0, valid=false;
            try{
              const response=await fetch(spec.path,{credentials:'same-origin',
                cache:'no-store',redirect:'error',mode:'same-origin',
                signal:AbortSignal.timeout(10000)});
              status=response.status;
              const body=await response.json();
              const elapsed_ms=performance.now()-start;
              if(status===200 && /no-store/i.test(response.headers.get('cache-control')||'')){
                if(spec.ids)valid=Array.isArray(body.items)&&
                  JSON.stringify(body.items.map(d=>d.device_id))===JSON.stringify(spec.ids);
                else if(spec.id)valid=body.device_id===spec.id;
                else valid=body.total===spec.total;
              }
              return {status,valid,elapsed_ms};
            }catch{return {status,valid:false,elapsed_ms:performance.now()-start};}
          }
          const result=[];
          for(const spec of specs){
            const warmups=[],samples=[];
            for(let i=0;i<5;i++)warmups.push(await read(spec));
            for(let i=0;i<30;i++)samples.push(await read(spec));
            result.push({name:spec.name,warmups,samples});
          }
          return result;
        }""",specs)
        require(len(results)==4,"pf05_http_baseline_result_count")
        all_valid=True
        for spec,result in zip(specs,results):
            require(result["name"]==spec["name"] and len(result["warmups"])==5 and
                    len(result["samples"])==30,"pf05_http_baseline_samples")
            errors=sum(1 for sample in result["warmups"]+result["samples"]
                       if sample["status"]!=200 or not sample["valid"])
            ordered=sorted(sample["elapsed_ms"] for sample in result["samples"])
            # Nearest rank; do not pool attempts or discard failed requests.
            record={"round":round_no,"endpoint":spec["name"],"n":30,"errors":errors,
                    "p50_ms":round(ordered[14],3),"p95_ms":round(ordered[28],3),
                    "p99_ms":round(ordered[29],3),
                    "warmups":result["warmups"],"samples":result["samples"]}
            print("PF05_HTTP_BASELINE="+json.dumps(record,separators=(",",":")),flush=True)
            all_valid=all_valid and errors==0
        require(all_valid,"pf05_http_baseline_exact_authorized_responses")


def install_pf07_web_observer(page):
    # CI-only, passive observation; never capture DOM content, URLs or payloads.
    page.add_init_script("""(() => {
      const supported = PerformanceObserver.supportedEntryTypes || [];
      const state = {lcp: null, cls: 0, shiftStart: null, shiftLast: null,
        shiftWindow: 0, interactions: new Map(), interactionOverflow: false,
        resourceOverflow: false, observers: []};
      performance.setResourceTimingBufferSize(512);
      performance.addEventListener('resourcetimingbufferfull',
        () => { state.resourceOverflow = true; });
      function observe(type, consume, extra = {}) {
        if (!supported.includes(type)) return;
        const observer = new PerformanceObserver(list => {
          for (const entry of list.getEntries()) consume(entry);
        });
        observer.observe({type, buffered: true, ...extra});
        state.observers.push({observer, consume});
      }
      observe('largest-contentful-paint', e => {state.lcp = e.startTime;});
      observe('layout-shift', e => {
        if (e.hadRecentInput) return;
        if (state.shiftStart === null || e.startTime-state.shiftLast >= 1000 ||
            e.startTime-state.shiftStart >= 5000) {
          state.shiftStart = e.startTime;
          state.shiftWindow = 0;
        }
        state.shiftLast = e.startTime;
        state.shiftWindow += e.value;
        state.cls = Math.max(state.cls, state.shiftWindow);
      });
      observe('event', e => {
        if (!e.interactionId) return;
        const key = e.interactionId;
        if (!state.interactions.has(key) && state.interactions.size >= 64) {
          state.interactionOverflow = true;
          return;
        }
        state.interactions.set(key, Math.max(state.interactions.get(key) || 0, e.duration));
      }, {durationThreshold: 16});
      window.__pf07WebMetrics = () => {
        for (const {observer, consume} of state.observers)
          for (const entry of observer.takeRecords()) consume(entry);
        const resources = performance.getEntriesByType('resource');
        let api = 0, scriptBytes = 0, scriptCount = 0;
        const apiKinds = {session: 0, csrf: 0, directory: 0, overview: 0,
          detail: 0, other: 0};
        for (const entry of resources) {
          const url = new URL(entry.name);
          if (url.origin !== location.origin) continue;
          if (url.pathname.startsWith('/api/v1/')) {
            api++;
            const path = url.pathname;
            const kind = path === '/api/v1/auth/session' ? 'session' :
              path === '/api/v1/auth/csrf' ? 'csrf' :
              path === '/api/v1/devices' ? 'directory' :
              path === '/api/v1/monitoring/overview' ? 'overview' :
              path.startsWith('/api/v1/devices/') && path.split('/').length === 5 ? 'detail' : 'other';
            apiKinds[kind]++;
          }
          if (entry.initiatorType === 'script' ||
              (url.pathname.startsWith('/_next/static/') && url.pathname.endsWith('.js'))) {
            scriptCount++;
            scriptBytes += entry.encodedBodySize;
          }
        }
        const nav = performance.getEntriesByType('navigation')[0];
        const durations = [...state.interactions.values()].sort((a,b) => a-b);
        return {lcp_ms: state.lcp, cls_window: supported.includes('layout-shift') ? state.cls : null,
          event_timing_supported: supported.includes('event'),
          observed_interactions: durations.length,
          browser_interaction_count: typeof performance.interactionCount === 'number' ? performance.interactionCount : null,
          max_observed_interaction_ms: durations.length ? durations.at(-1) : null,
          interaction_overflow: state.interactionOverflow,
          resource_overflow: state.resourceOverflow,
          resources: resources.length, api_resources: api, api_kinds: apiKinds,
          script_resources: scriptCount, script_encoded_bytes: scriptBytes,
          dom_content_loaded_ms: nav ? nav.domContentLoadedEventEnd : null};
      };
    })()""")


def report_pf07_web_observation(page, phase, round_no, first_authoritative_ms):
    # Two frames allow pending paint/event records to settle, with a fixed
    # fallback so instrumentation cannot wait indefinitely on a hidden page.
    result = page.evaluate("""async () => {
      await new Promise(resolve => {
        const timer = setTimeout(resolve, 1000);
        requestAnimationFrame(() => requestAnimationFrame(() => {
          clearTimeout(timer); resolve();
        }));
      });
      return window.__pf07WebMetrics();
    }""")
    print("PF07_WEB_OBSERVATION="+json.dumps({"phase":phase, "round":round_no,
          "first_authoritative_ms":first_authoritative_ms, **result},
          separators=(",",":"), allow_nan=False), flush=True)


def verify_pf05_paginated_scope(page, password, container):
    """Real page transitions and same-count scope replacement.
    Only extra pending-certificate synthetic rows; no identity, telemetry,
    credentials or actual administrator authorization writes.
    """
    require(os.environ.get("GITHUB_ACTIONS") == "true" and
            os.environ.get("RUNNER_OS") == "Linux" and
            os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted" and
            os.environ.get("LANVERIQ_SYNTHETIC_PF05_WSS") == "1" and
            os.getuid() != 0 and re.fullmatch(r"[0-9a-f]{12,64}", container) is not None,
            "pf05_page_disposable_scope")
    def sql(statement):
        result = subprocess.run(
            ["docker", "exec", "-i", container, "psql", "-U", "lanveriq",
             "-d", "lanveriq", "-XAtq", "-v", "ON_ERROR_STOP=1"],
            input=statement, text=True, capture_output=True, timeout=20, check=False)
        require(result.returncode == 0, "pf05_page_sql")
        return result.stdout.strip()
    added = [f"00000000-0000-7000-8000-{n:012d}" for n in range(101,112)]
    scoped = "synthetic-batch-a-http"
    other = "synthetic-out-of-scope"
    ids_sql = ",".join("'" + device + "'" for device in added)
    require(sql("SELECT count(*) FROM devices WHERE id IN ("+ids_sql+");")=="0" and
            sql("SELECT count(*) FROM devices d JOIN device_groups g ON g.id=d.group_id "
                "WHERE g.name='"+scoped+"';")=="1",
            "pf05_page_exact_original_scope")
    values = ",".join(
        f"('{device}'::uuid,'PF05Page{i+1:02d}','{scoped if i<10 else other}')"
        for i,device in enumerate(added))
    inserted = False
    logged_out = False
    try:
        result = sql("WITH inserted AS (INSERT INTO devices(id,device_label,group_id,enrollment_state) "
                     "SELECT v.id,v.label,g.id,'pending_certificate' FROM (VALUES "+values+
                     ") v(id,label,group_name) JOIN device_groups g ON g.name=v.group_name "
                     "RETURNING id) SELECT count(*) FROM inserted;")
        inserted = result!="0"
        require(result=="11", "pf05_page_exact_seed")
        accepted=[]
        def observe(ws):
            def frame(raw):
                try:
                    msg=json.loads(raw)
                    if msg.get("type")=="subscription.accepted":
                        accepted.append(msg["payload"]["device_ids"])
                except (TypeError,ValueError,KeyError):
                    pass
            ws.on("framereceived",frame)
        page.on("websocket",observe)
        page.goto(ORIGIN+"/synthetic-rust-chain",wait_until="domcontentloaded",timeout=30000)
        page.locator("main[data-candidate-status='signed_out']").wait_for(timeout=30000)
        page.locator("#candidate-username").fill("synthetic-owner")
        page.locator("#candidate-password").fill(password)
        page.get_by_role("button",name="安全登录并获取授权设备").click()
        page.locator("main[data-candidate-status='ready']").wait_for(timeout=30000)
        install_pf07_web_observer(page)
        # Same browser, session and disposable rows; each navigation resets
        # document metrics and the native socket instrumentation. No new DB writes.
        for round_no in range(1,4):
            accepted.clear()
            navigation_start=time.monotonic_ns()
            page.goto(ORIGIN+"/synthetic-console-route/monitoring",
                      wait_until="domcontentloaded",timeout=30000)
            feed=page.locator("[data-monitoring-feed='synchronized']")
            labels=page.locator(".device-table tbody th[scope='row'] strong")
            total=page.get_by_test_id("route-metric-已授权设备总数")
            first_ids=[DEVICE]+added[:9]
            first_labels=["RustToConsoleSynthetic"]+[f"PF05Page{i:02d}" for i in range(1,10)]
            def verify(expected_ids,expected_labels,connection_count):
                feed.wait_for(timeout=30000)
                require(accepted and accepted[-1]==expected_ids and
                        labels.all_text_contents()==expected_labels and total.text_content()=="11",
                        "pf05_page_exact_subscription_and_dom")
                page.wait_for_function("""n=>window.__pf05Sockets.length===n&&
                    window.__pf05Sockets.slice(0,-1).every(s=>s.readyState===3)&&
                    window.__pf05Sockets.at(-1).readyState===1""", arg=connection_count, timeout=10000)
            verify(first_ids,first_labels,1)
            first_authoritative_ms=round((time.monotonic_ns()-navigation_start)/1_000_000,3)
            report_pf07_web_observation(page, "initial_authorized_page", round_no, first_authoritative_ms)
            require(page.get_by_role("button",name="上一页").is_disabled() and
                    page.get_by_role("button",name="下一页").is_enabled(),
                    "pf05_page_first_controls")
            transitions=[]
            def turn(button, expected_ids, expected_labels, count):
                start=time.monotonic_ns()
                control=page.get_by_role("button",name=button)
                if round_no==3:
                    control.press("Enter")
                else:
                    control.click()
                # Wait for the new authoritative page rather than a potentially
                # still-visible synchronized marker from the old generation.
                page.wait_for_function("""names=>{
                    const root=document.querySelector('[data-monitoring-feed="synchronized"]');
                    if(!root)return false;
                    const actual=Array.from(root.querySelectorAll(".device-table tbody th[scope='row'] strong"),e=>e.textContent);
                    return JSON.stringify(actual)===JSON.stringify(names);
                }""",arg=expected_labels,timeout=30000)
                transitions.append({"direction":button,"rows":len(expected_ids),
                                    "elapsed_ms":round((time.monotonic_ns()-start)/1_000_000,3)})
                verify(expected_ids,expected_labels,count)
                page.wait_for_function("""()=>{
                    const heading=document.querySelector(\'[data-monitoring-feed="synchronized"] h2\');
                    return heading?.textContent==="终端健康列表"&&document.activeElement===heading;
                }""",timeout=10000)
            turn("下一页",[added[9]],["PF05Page10"],2)
            require(page.get_by_role("button",name="下一页").is_disabled() and
                    page.get_by_role("button",name="上一页").is_enabled(),
                    "pf05_page_last_controls")
            turn("上一页",first_ids,first_labels,3)
            turn("下一页",[added[9]],["PF05Page10"],4)
            turn("首页",first_ids,first_labels,5)
            turn("下一页",[added[9]],["PF05Page10"],6)
            report_pf07_web_observation(page, "after_five_page_turns", round_no, first_authoritative_ms)
            print("PF07_WEB_PAGE_TURNS="+json.dumps({"round":round_no,"turns":transitions},
                  separators=(",",":"),allow_nan=False),flush=True)
        print("PF05_PAGE_TRANSITIONS="+json.dumps(transitions,ensure_ascii=True,separators=(",",":")),flush=True)
        # Explicit keyboard detail open/return after the performance samples.
        # Keep the same subscription and verify the authoritative page again.
        page.get_by_role("button",name="查看PF05Page10的详情").press("Enter")
        page.wait_for_function("""()=>document.activeElement?.tagName==='H2'&&
            document.activeElement.textContent==='PF05Page10'&&
            !!document.querySelector('[data-monitoring-feed="synchronized"]')""",timeout=30000)
        page.get_by_role("button",name="返回监控列表").press("Enter")
        page.wait_for_function("""()=>document.activeElement?.tagName==='H2'&&
            document.activeElement.textContent==='终端健康列表'&&
            !!document.querySelector('[data-monitoring-feed="synchronized"]')""",timeout=30000)
        verify([added[9]],["PF05Page10"],6)
        print("PASS: PF-07 explicit pagination and detail result keyboard focus",flush=True)
        # Three bounded, warm single-caller HTTP rounds, using the very same
        # Chromium cookie/TLS/PG18 path. No additional process, user or DB.
        # Raw per-attempt times and status retained; p99 at n=30 is max.
        measure_pf05_authorized_http(page,first_ids,added[8],added[9])
        verify([added[9]],["PF05Page10"],6)
        # Same account/session, same total: replace one subscribed device
        # with a formerly out-of-scope pending row in one real transaction.
        changed=sql("WITH changed AS (UPDATE devices d SET group_id=g.id FROM device_groups g "
                    "WHERE (d.id='"+added[9]+"' AND g.name='"+other+"') OR "
                    "(d.id='"+added[10]+"' AND g.name='"+scoped+"') RETURNING d.id) "
                    "SELECT count(*) FROM changed;")
        require(changed=="2" and
                sql("SELECT count(*) FROM devices d JOIN device_groups g ON g.id=d.group_id "
                    "WHERE g.name='"+scoped+"';")=="11",
                "pf05_page_same_count_replacement")
        page.locator("main[data-route-state='locked']").wait_for(timeout=25000)
        require(page.evaluate("window.__pf05CloseCodes.includes(1008)") and
                labels.count()==0 and total.count()==0 and page.locator("[data-monitoring-feed]").count()==0,
                "pf05_page_same_count_revoked_subscription_erases")
        page.wait_for_timeout(2200)
        require(page.evaluate("window.__pf05Sockets.length")==6,
                "pf05_page_no_automatic_retry_after_replacement")
        facts=page.evaluate("""async ([lost,replacement,cursor])=>{
          const get=async path=>{
            const r=await fetch(path,{credentials:'same-origin',cache:'no-store',
              redirect:'error',mode:'same-origin'});
            return {status:r.status,body:r.status===200?await r.json():null};
          };
          return [await get('/api/v1/devices/'+lost),
            await get('/api/v1/devices/'+replacement),
            await get('/api/v1/devices?limit=10&cursor='+cursor),
            await get('/api/v1/monitoring/overview')];
        }""",[added[9],added[10],added[8]])
        require([f["status"] for f in facts]==[404,200,200,200] and
                facts[1]["body"]["device_id"]==added[10] and
                [d["device_id"] for d in facts[2]["body"]["items"]]==[added[10]] and
                facts[3]["body"]["total"]==11,
                "pf05_page_replacement_exact_live_rest")
        page.get_by_role("button",name="验证安全登出").click()
        page.locator("main[data-route-state='signed_out']").wait_for(timeout=30000)
        logged_out=True
    finally:
        try:
            if not logged_out:
                page.close()
        finally:
            if inserted:
                require(sql("WITH removed AS (DELETE FROM devices WHERE id IN ("+ids_sql+
                            ") RETURNING id) SELECT count(*) FROM removed;")=="11" and
                        sql("SELECT count(*) FROM devices WHERE id IN ("+ids_sql+");")=="0",
                        "pf05_page_exact_cleanup")
    print("PASS: PF-05 real cursor pages 10+1, exact native subscriptions, old sockets closed, "
          "same-count scope replacement closes 1008 and clears data; scoped REST and cleanup",flush=True)


def verify_pf05_committed_heartbeat(root_arg):
    """Actual hosted PG18 -> committed WSS hint -> Chromium REST/DOM.
    The synthetic sender reuses durable telemetry values, not the Rust
    runtime: only this additional single-attempt request ID/time are new.
    Run BEFORE expiry/revocation, never reactivate a credential.
    """
    required = ("LANVERIQ_SYNTHETIC_CADDY_BRIDGE", "LANVERIQ_SYNTHETIC_LINUX_CSR",
                "LANVERIQ_SYNTHETIC_AGENT_BUSINESS_LOOP", "LANVERIQ_SYNTHETIC_CHAIN_READ",
                "LANVERIQ_SYNTHETIC_CHAIN_UI", "LANVERIQ_SYNTHETIC_CONSOLE_SESSION",
                "LANVERIQ_SYNTHETIC_BROWSER_PROBE", "LANVERIQ_SYNTHETIC_NEXTJS_PROBE",
                "LANVERIQ_SYNTHETIC_PF05_WSS")
    require(os.environ.get("GITHUB_ACTIONS") == "true" and
            os.environ.get("RUNNER_OS") == "Linux" and
            os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted" and
            os.getuid() != 0 and all(os.environ.get(key) == "1" for key in required),
            "pf05_commit_hosted_scope")
    root = Path(root_arg)
    require(root.is_absolute() and root.parent == Path("/tmp") and
            root.name.startswith("tmp.") and root.is_dir() and not root.is_symlink() and
            root.stat().st_uid == os.getuid() and root.stat().st_mode & 0o077 == 0,
            "pf05_commit_private_root")
    ca, cert, key = (root/"public-caddy-root.crt", root/"pki/agent.crt", root/"pki/agent.key")
    require(all(path.is_file() and not path.is_symlink() for path in (ca, cert, key))
            and key.stat().st_mode & 0o077 == 0 and
            Path(os.environ.get("HOME", "")) == root/"chromium-private-home",
            "pf05_commit_private_trust")
    container = os.environ.get("LANVERIQ_SYNTHETIC_CHAIN_DB_CID", "")
    require(re.fullmatch(r"[0-9a-f]{12,64}", container) is not None,
            "pf05_commit_database_id")
    with os.fdopen(3, "r", encoding="utf-8") as secret:
        password = secret.readline().rstrip("\r\n")
    require(re.fullmatch(r"[0-9a-f]{48}", password) is not None, "pf05_commit_secret")

    def sql(statement):
        result = subprocess.run(
            ["docker", "exec", "-i", container, "psql", "-U", "lanveriq", "-d",
             "lanveriq", "-XAtq", "-v", "ON_ERROR_STOP=1"],
            input=statement, text=True, capture_output=True, timeout=15, check=False)
        require(result.returncode == 0, "pf05_commit_sql")
        return result.stdout.strip()

    # Read the current accepted telemetry unchanged; bind it to the already
    # registered device and valid disposable leaf. No SQL business write.
    projection = ("SELECT json_build_object('schema_version',1,'device_id',device_id,"
                  "'agent_version',agent_version,'policy_version',policy_version,"
                  "'status',agent_status,'capabilities',capabilities_json,"
                  "'queue_count',queue_count,'queue_bytes',queue_bytes,"
                  "'oldest_pending_at',CASE WHEN oldest_pending_at IS NULL THEN NULL "
                  """ELSE to_char(oldest_pending_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.US"Z"') END,"""
                  "'last_successful_upload_at',CASE WHEN last_successful_upload_at IS NULL THEN NULL "
                  """ELSE to_char(last_successful_upload_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.US"Z"') END,"""
                  "'dropped_count',dropped_count,'integrity_degraded',integrity_degraded,"
                  "'collection_errors',collection_errors_json) FROM device_heartbeat_latest "
                  f"WHERE device_id='{DEVICE}';")
    payload = json.loads(sql(projection))
    require(payload["device_id"] == DEVICE and payload["schema_version"] == 1,
            "pf05_commit_existing_telemetry")
    def receipt():
        return json.loads(sql(
            """SELECT json_build_object('time',to_char(h.received_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.US"Z"'),"""
            # Directory's native query casts epoch seconds to BIGINT (PG
            # rounds, not truncates); Java maps with Instant.ofEpochSecond.
            # Compare the exact same server projection, separately retaining
            # full PG microseconds for durability and replay assertions.
            """'display_time',to_char(to_timestamp(CAST(EXTRACT(EPOCH FROM h.received_at) AS BIGINT)) AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'),"""
            "'count',(SELECT count(*) FROM device_heartbeat_request_ids r WHERE r.device_id=h.device_id)) "
            f"FROM device_heartbeat_latest h WHERE h.device_id='{DEVICE}';"))
    before = receipt()
    request_id = str(uuid.uuid4())
    wire = None

    def submit():
        nonlocal wire
        # Construct immediately before first POST; the replay must send
        # byte-for-byte the same body and retain the same request ID.
        if wire is None:
            body = dict(payload, request_id=request_id,
                        sent_at=datetime.now(timezone.utc).isoformat().replace("+00:00","Z"))
            wire = json.dumps(body, separators=(",",":"))
        return post_wire(wire)

    def post_wire(body):
        response = subprocess.run(
            ["curl","--disable","--silent","--show-error","--noproxy","*","--http2",
             "--tlsv1.3","--tls-max","1.3","--max-time","12","--cacert",str(ca),
             "--resolve","agent.lanveriq.internal:443:127.0.0.1",
             "--cert",str(cert),"--key",str(key),"-H","Content-Type: application/json",
             "--data-binary","@-","--write-out","\n%{http_code}",
             f"https://agent.lanveriq.internal/api/v1/devices/{DEVICE}/heartbeats"],
            input=body,text=True,capture_output=True,timeout=15,check=False)
        require(response.returncode == 0, "pf05_commit_real_mtls")
        content, sep, status = response.stdout.rpartition("\n")
        require(bool(sep) and status in ("200","409"), "pf05_commit_http_status")
        return status, content

    def measure_heartbeat_http():
        # Same disposable registered device and fixed payload. No new trust,
        # no direct SQL business write, no retry on ambiguous transport.
        # A fresh curl process/connection per request is intentionally part
        # of the latency sample; this is not a pooled Agent benchmark.
        print("PF07_HEARTBEAT_HTTP_ENV="+json.dumps({
            "runner_os":os.environ.get("RUNNER_OS","unknown"),
            "image_os":os.environ.get("ImageOS","unknown"),
            "image_version":os.environ.get("ImageVersion","unknown"),
            "logical_cpus":os.cpu_count(),"kernel":os.uname().release,
            "rounds":HEARTBEAT_HTTP_ROUNDS,"callers":list(HEARTBEAT_HTTP_CALLERS),"devices":1,
            "warmups_per_cell":HEARTBEAT_HTTP_WARMUPS,"samples_per_cell":HEARTBEAT_HTTP_SAMPLES,
            "payload_bytes":len(json.dumps(payload,separators=(",",":")).encode("utf-8")),
            "timing":"wall clock per fresh curl process including TLS and JSON ACK; throughput uses batch wall clock"
        },separators=(",",":")),flush=True)

        def send(rid):
            body = dict(payload, request_id=rid,
                        sent_at=datetime.now(timezone.utc).isoformat().replace("+00:00","Z"))
            encoded = json.dumps(body,separators=(",",":"))
            start = time.monotonic()
            status, valid = 0, False
            try:
                code, content = post_wire(encoded)
                status = int(code)
                if status == 200:
                    ack = json.loads(content)
                    valid = (isinstance(ack,dict) and set(ack)=={"request_id","server_time"}
                             and ack["request_id"]==rid and isinstance(ack["server_time"],str)
                             and ack["server_time"].endswith("Z"))
            except (BrowserGateFailure, subprocess.TimeoutExpired, ValueError, OSError):
                # Keep failed attempts in the sample, never print credentials,
                # request IDs, response bodies or subprocess diagnostics.
                pass
            return {"status":status,"valid":valid,
                    "elapsed_ms":round((time.monotonic()-start)*1000,3)}

        for round_no in range(1,HEARTBEAT_HTTP_ROUNDS+1):
            # Alternate order to reduce systematic warm-cache bias.
            order = HEARTBEAT_HTTP_CALLERS if round_no%2 else HEARTBEAT_HTTP_CALLERS[::-1]
            for callers in order:
                start_receipt = receipt()
                warm_ids = [str(uuid.uuid4()) for _ in range(HEARTBEAT_HTTP_WARMUPS)]
                sample_ids = [str(uuid.uuid4()) for _ in range(HEARTBEAT_HTTP_SAMPLES)]
                ids = warm_ids+sample_ids
                with ThreadPoolExecutor(max_workers=callers) as pool:
                    warmups = list(pool.map(send,warm_ids))
                    start = time.monotonic()
                    samples = list(pool.map(send,sample_ids))
                    elapsed = time.monotonic()-start
                errors = sum(1 for sample in warmups+samples
                             if sample["status"]!=200 or not sample["valid"])
                ordered = sorted(sample["elapsed_ms"] for sample in samples)
                def quantile(p):
                    return ordered[math.ceil(p*len(ordered))-1]
                # Exact set membership and count delta, not just HTTP 200.
                after = receipt()
                ids_sql = ",".join("'"+rid+"'::uuid" for rid in ids)
                durable = int(sql("SELECT count(*) FROM device_heartbeat_request_ids "
                                  f"WHERE device_id='{DEVICE}' AND request_id IN ({ids_sql});"))
                unchanged = json.loads(sql(projection))==payload
                record = {"round":round_no,"callers":callers,"n":len(samples),
                          "errors":errors,"p50_ms":quantile(.50),"p95_ms":quantile(.95),
                          "p99_ms":quantile(.99),"batch_seconds":round(elapsed,6),
                          "accepted_per_second":round(sum(x["valid"] for x in samples)/max(elapsed,1e-9),3),
                          "durable_ids":durable,"ledger_delta":after["count"]-start_receipt["count"],
                          "telemetry_unchanged":unchanged,"warmups":warmups,"samples":samples}
                print("PF07_HEARTBEAT_HTTP="+json.dumps(record,separators=(",",":")),flush=True)
                require(errors==0 and durable==len(ids) and
                        after["count"]==start_receipt["count"]+len(ids) and
                        after["time"]>start_receipt["time"] and unchanged,
                        "pf07_heartbeat_http_exact_durable_receipts")

    events = []
    rejected = []
    def observe(ws):
        if ws.url != "wss://console.lanveriq.internal/ws":
            rejected.append("external_socket")
            return
        def frame(raw):
            try:
                m = json.loads(raw)
                if m.get("type") == "system.resync_required":
                    if m.get("payload") == {"reason":"committed_health_change"}:
                        events.append("COMMITTED")
                    elif m.get("payload") != {"reason":"periodic_reconciliation"}:
                        rejected.append("unexpected_hint_payload")
            except (TypeError, ValueError):
                rejected.append("malformed_frame")
        ws.on("framereceived", frame)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, args=[
            "--host-resolver-rules=MAP console.lanveriq.internal 127.0.0.1",
            "--no-proxy-server"])
        try:
            context = browser.new_context(ignore_https_errors=False, accept_downloads=False,
                                          service_workers="block")
            outside = re.compile(r"^(?!https://console\.lanveriq\.internal(?::443)?(?:/(?!/)|$)[^#]*$).+")
            def deny(route):
                rejected.append("outbound_origin")
                route.abort()
            context.route(outside, deny)
            page = context.new_page()
            page.on("websocket", observe)
            list_responses = []
            page.on("response", lambda r: list_responses.append(r)
                    if r.url.endswith("/api/v1/devices?limit=10") else None)
            page.on("request", lambda r: events.append("REST_LIST")
                    if r.url.endswith("/api/v1/devices?limit=10") else None)
            def verify_projection(expected):
                require(len(list_responses)>=2 and list_responses[-1].status==200,
                        "pf05_commit_authorized_list_response")
                items=list_responses[-1].json()["items"]
                require(len(items)==1 and items[0]["device_id"]==DEVICE,
                        "pf05_commit_exact_scope")
                received=datetime.fromisoformat(items[0]["heartbeat_received_at"].replace("Z","+00:00"))
                require(received.isoformat(timespec="milliseconds").replace("+00:00","Z")==expected["display_time"],
                        "pf05_commit_exact_rest_projection")
            page.goto(ORIGIN+"/synthetic-rust-chain",wait_until="domcontentloaded",timeout=30000)
            page.locator("main[data-candidate-status='signed_out']").wait_for(timeout=30000)
            page.locator("#candidate-username").fill("synthetic-owner")
            page.locator("#candidate-password").fill(password)
            page.get_by_role("button",name="安全登录并获取授权设备").click()
            page.locator("main[data-candidate-status='ready']").wait_for(timeout=30000)
            page.goto(ORIGIN+"/synthetic-console-route/monitoring",
                      wait_until="domcontentloaded",timeout=30000)
            feed = page.locator("[data-monitoring-feed='synchronized']")
            feed.wait_for(timeout=30000)
            row = page.locator(".device-table tbody tr")
            verify_projection(before)
            require(row.count()==1 and row.get_by_text(before["display_time"],exact=True).count()==1,
                    "pf05_commit_initial_receipt_dom")
            require(receipt()==before and "COMMITTED" not in events,
                    "pf05_commit_stable_baseline")
            # Guarantee a distinct projected second without mutating DB
            # time or including this deliberate wait in the latency sample.
            page.wait_for_timeout(1100)
            baseline_responses=len(list_responses)
            start = time.monotonic()
            status, content = submit()
            require(status=="200", "pf05_commit_exact_ack_status")
            ack = json.loads(content)
            require(set(ack)=={"request_id","server_time"} and ack["request_id"]==request_id
                    and isinstance(ack["server_time"], str) and ack["server_time"].endswith("Z"),
                    "pf05_commit_exact_ack")
            after = receipt()
            require(after["count"]==before["count"]+1 and after["time"]>before["time"]
                    and after["display_time"]>before["display_time"]
                    and json.loads(sql(projection))==payload and sql(
                        f"SELECT count(*) FROM device_heartbeat_request_ids WHERE device_id='{DEVICE}' "
                        f"AND request_id='{request_id}';")=="1", "pf05_commit_exact_pg18_receipt")
            row.get_by_text(after["display_time"],exact=True).wait_for(timeout=10000)
            feed.wait_for(timeout=10000)
            require("COMMITTED" in events and "REST_LIST" in events[events.index("COMMITTED")+1:]
                    and len(list_responses)>baseline_responses,
                    "pf05_commit_hint_then_rest")
            verify_projection(after)
            require(row.count()==1 and row.get_by_text(before["display_time"],exact=True).count()==0,
                    "pf05_commit_new_authoritative_dom")
            # A single synthetic sample, not a p95/p99 or production SLO.
            print("PF05_COMMIT_TO_DOM_SAMPLE_MS=" + str(round((time.monotonic()-start)*1000)),
                  flush=True)
            seen = events.count("COMMITTED")
            require(seen==1, "pf05_commit_one_hint")
            status, content = submit()
            require(status=="409" and not content and receipt()==after,
                    "pf05_replay_no_mutation")
            page.wait_for_timeout(1200)
            require(events.count("COMMITTED")==seen and not rejected,
                    "pf05_replay_no_hint_or_external_origin")
            page.get_by_role("button",name="安全登出").click()
            page.locator("main[data-route-state='signed_out']").wait_for(timeout=30000)
            context.close()
        finally:
            browser.close()
    # Run only after the original browser/replay proof has closed, before
    # the shell expires/revokes this isolated credential and refreshes DB_BEFORE.
    measure_heartbeat_http()
    print("PASS: PF-05 valid synthetic Agent mTLS commit, exact PG18 receipt, real committed "
          "WSS hint -> REST -> new DOM timestamp; replay 409 without mutation/hint",flush=True)


# Only numeric timing metadata is retained; never print raw headers or bodies.
EQ02_CURL_PHASES = ("connect_ms", "tls_ms", "pretransfer_ms",
                   "request_to_first_byte_ms", "receive_ms", "outside_curl_ms")


def eq02_curl_timing(fields, wall_ms):
    """Fresh curl timing decomposition, not a Server-only service duration."""
    require(len(fields) == 5 and math.isfinite(wall_ms) and wall_ms >= 0,
            "eq02_timing_shape")
    require(all(re.fullmatch(r"[0-9]+\.[0-9]+", value) for value in fields),
            "eq02_timing_numeric")
    connect, tls, pretransfer, first, total = (float(v)*1000 for v in fields)
    require(all(math.isfinite(v) for v in (connect, tls, pretransfer, first, total))
            and 0 <= connect <= tls <= pretransfer <= first <= total
            and total <= wall_ms + 1, "eq02_timing_order")
    return dict(wall_ms=wall_ms, connect_ms=connect, tls_ms=tls-connect,
                pretransfer_ms=pretransfer-tls,
                request_to_first_byte_ms=first-pretransfer,
                receive_ms=total-first, outside_curl_ms=max(0, wall_ms-total))


def eq02_manual_mode(rust, http, queue, mixed, phase):
    return (all(flag in ("0", "1") for flag in (rust, http, queue)) and
            sum(flag == "1" for flag in (rust, http, queue)) == 1 and
            (not mixed or http == "1") and
            ((phase in ("fill", "offline", "drain")) if queue == "1"
             else phase is None))


def eq02_queue_diagnostic(raw):
    # Never relay raw worker stderr, identifiers, paths, response or panic text.
    # Only source-authored bounded batch/stage vocabulary can leave the fixture.
    pattern = rb"EQ02_QUEUE_DRAIN batch=([1-9]|1[0-9]|2[01]) stage=(send|accepted|retry|identity|quarantine|empty|timeout|connect|network|ack_invalid|response_oversized|store|other|readmit|checked|empty_check|reopen)"
    marker = "unclassified"
    for line in raw.splitlines():
        match = re.fullmatch(pattern, line)
        if match:
            marker = "batch="+match[1].decode("ascii")+" stage="+match[2].decode("ascii")
    return marker


def eq02_timing_selftest():
    sample = eq02_curl_timing(["0.001", "0.004", "0.005", "0.020", "0.022"], 25)
    expected = (1, 3, 1, 15, 2, 3)
    require(sample["wall_ms"] == 25 and all(
        abs(sample[key]-value) < 1e-6 for key,value in zip(EQ02_CURL_PHASES,expected)),
        "eq02_timing_selftest_positive")
    for fields,wall in (
            (["0.001","0.004","0.005","0.020"],25),
            (["0.001","NaN","0.005","0.020","0.022"],25),
            (["0.001","0.004","0.003","0.020","0.022"],25),
            (["0.001","0.004","0.005","0.020","0.022"],10),
            (["0.001","0.004","0.005","0.020","0.022"],float("inf"))):
        try:
            eq02_curl_timing(fields,wall)
        except BrowserGateFailure:
            continue
        require(False, "eq02_timing_selftest_invalid_accepted")
    for n,counts in ((4,[1]),(16,[4]),(32,[4,4])):
        ids=[str(uuid.UUID(int=i+1)) for i in range(n)]
        groups=eq02_socket_partitions(ids)
        require([len(v) for v in groups]==counts and
                [d for group in groups for part in group for d in part]==ids and
                all(len(part)==4 for group in groups for part in group),
                "eq02_mixed_partition_selftest")
    print("PASS: EQ02 curl timing decomposition, five fail-closed cases and three partition cases.",flush=True)
    for args in (("1","0","0",False,None), ("0","1","0",True,None),
                 ("0","0","1",False,"fill"), ("0","0","1",False,"offline"),
                 ("0","0","1",False,"drain")):
        require(eq02_manual_mode(*args), "eq02_queue_mode_positive")
    for args in (("0","0","0",False,None), ("1","0","1",False,"fill"),
                 ("0","1","1",False,"fill"), ("0","0","1",True,"fill"),
                 ("0","0","1",False,None), ("0","0","1",False,"unknown"),
                 ("1","0","0",False,"drain"), ("0","0","2",False,"fill")):
        require(not eq02_manual_mode(*args), "eq02_queue_mode_negative")
    print("PASS: EQ02 exclusive mode five positive and eight fail-closed cases.",flush=True)
    require(eq02_queue_diagnostic(
        b"EQ02_QUEUE_DRAIN batch=1 stage=send\n"
        b"EQ02_QUEUE_DRAIN batch=21 stage=timeout\nprivate panic detail") ==
        "batch=21 stage=timeout", "eq02_queue_diagnostic_positive")
    for raw in (b"private error", b"EQ02_QUEUE_DRAIN batch=22 stage=send",
                b"EQ02_QUEUE_DRAIN batch=1 stage=unknown",
                b"EQ02_QUEUE_DRAIN batch=1 stage=send extra"):
        require(eq02_queue_diagnostic(raw) == "unclassified",
                "eq02_queue_diagnostic_reject")
    print("PASS: EQ02 queue diagnostic allowlist (one positive, four negative).",flush=True)


def eq02_socket_partitions(devices):
    require(len(devices) in (4,16,32) and len(set(devices)) == len(devices),
            "eq02_mixed_device_count")
    return [[devices[i:i+4] for i in range(start,min(start+16,len(devices)),4)]
            for start in range(0,len(devices),16)]


def eq02_mixed_browser(stack, root, password, devices, all_devices):
    """Disposable real Chromium contexts. Two actors, never one shared session."""
    require(Path(os.environ.get("HOME","")) == root/"chromium-private-home" and
            (root/"chromium-private-home/.pki/nssdb").is_dir(),
            "eq02_mixed_private_nss")
    playwright = stack.enter_context(sync_playwright())
    browser = playwright.chromium.launch(headless=True, args=[
        "--host-resolver-rules=MAP console.lanveriq.internal 127.0.0.1",
        "--no-proxy-server"])
    stack.callback(browser.close)
    pages, rejected = [], []
    outside = re.compile(r"^(?!https://console\.lanveriq\.internal(?::443)?(?:/(?!/)|$)[^#]*$).+")
    def deny(route):
        rejected.append("outbound_origin")
        route.abort()
    for actor,partitions in enumerate(eq02_socket_partitions(devices)):
        context = browser.new_context(ignore_https_errors=False,accept_downloads=False,
                                      service_workers="block")
        stack.callback(context.close)
        context.route(outside,deny)
        page = context.new_page()
        page.on("websocket",lambda ws: rejected.append("outbound_socket")
                if ws.url != "wss://console.lanveriq.internal/ws" else None)
        page.goto(ORIGIN+"/synthetic-rust-chain",wait_until="domcontentloaded",timeout=30000)
        page.locator("main[data-candidate-status='signed_out']").wait_for(timeout=30000)
        login = f"synthetic-eq02-reader-{actor+1}"
        page.locator("#candidate-username").fill(login)
        page.locator("#candidate-password").fill(password)
        page.get_by_role("button",name="安全登录并获取授权设备").click()
        page.locator("main[data-candidate-status='ready']").wait_for(timeout=30000)
        require(page.locator("main").get_attribute("data-candidate-principal")==login,
                "eq02_mixed_exact_principal")
        admitted = page.evaluate("""async groups => {
          const slots=[];
          const wait=async predicate=>{
            const end=performance.now()+5000;
            while(!predicate()){
              if(performance.now()>=end)throw Error('bounded wait');
              await new Promise(r=>setTimeout(r,20));
            }
          };
          const open=async (i,ids)=>{
            const start=performance.now(), request='eq02-'+i;
            const ws=new WebSocket('wss://console.lanveriq.internal/ws');
            const state={ws,ids,ready:null,accepted:null,hints:0,periodic:0,
              firstHint:null,baseline:null,closed:false,code:0,error:false,intentional:false};
            slots[i]=state;
            ws.onmessage=e=>{
              try{
                const m=JSON.parse(e.data), p=m.payload;
                if(m.protocol_version!==1)throw Error('protocol');
                if(m.type==='system.ready' && state.ready===null &&
                    p.protocol_version===1){
                  state.ready=performance.now()-start;
                  ws.send(JSON.stringify({protocol_version:1,type:'subscribe',
                    request_id:request,device_ids:ids}));
                }else if(m.type==='subscription.accepted' && state.ready!==null &&
                    state.accepted===null && p.request_id===request &&
                    JSON.stringify(p.device_ids)===JSON.stringify([...ids].sort())){
                  state.accepted=performance.now()-start;
                }else if(m.type==='system.resync_required' && state.accepted!==null &&
                    Object.keys(p).length===1){
                  if(p.reason==='committed_health_change'){
                    state.hints++;
                    if(state.baseline!==null&&state.firstHint===null)
                      state.firstHint=performance.now()-state.baseline;
                  }else if(p.reason==='periodic_reconciliation')state.periodic++;
                  else state.error=true;
                }else state.error=true;
              }catch{state.error=true;}
            };
            ws.onclose=e=>{state.closed=true;state.code=e.code;
              if(!state.intentional)state.error=true;};
            ws.onerror=()=>{state.error=true;};
            await wait(()=>state.accepted!==null||state.error||state.closed);
            if(state.error||state.closed||state.accepted===null)throw Error('admission');
            return {ready_ms:state.ready,accepted_ms:state.accepted};
          };
          const healthy=()=>slots.every(s=>!s.error&&!s.closed&&s.ws.readyState===1);
          const read=async (path,check)=>{
            const t=performance.now();
            const r=await fetch(path,{credentials:'same-origin',cache:'no-store',
              redirect:'error',mode:'same-origin',signal:AbortSignal.timeout(4000)});
            if(r.status!==200||!/no-store/i.test(r.headers.get('cache-control')||''))
              throw Error('REST status');
            const body=await r.json();
            if(!check(body))throw Error('REST projection');
            return performance.now()-t;
          };
          const project=(row)=>row.heartbeat_received_at===null?null:
            Date.parse(row.heartbeat_received_at)/1000;
          const reads=async expected=>Promise.all(slots.map(async state=>{
            const first=state.ids[0];
            const [list,detail,overview]=await Promise.all([
              read('/api/v1/devices?limit=50',b=>Array.isArray(b.items)&&
                JSON.stringify(b.items.map(v=>v.device_id).sort())===
                  JSON.stringify(Object.keys(expected).sort())&&
                b.items.every(v=>project(v)===expected[v.device_id])),
              read('/api/v1/devices/'+first,b=>b.device_id===first&&
                project(b)===expected[first]),
              read('/api/v1/monitoring/overview',b=>b.total===Object.keys(expected).length)
            ]);
            return {list,detail,overview};
          }));
          window.__eq02={
            before:()=>{
              if(!healthy())throw Error('socket');
              const now=performance.now();
              for(const s of slots){s.baseline=now;s.firstHint=null;}
              return slots.map(s=>s.hints);
            },
            after:async (before,expected)=>{
              await wait(()=>!healthy()||slots.every((s,i)=>s.hints>before[i]&&s.firstHint!==null));
              if(!healthy())throw Error('socket');
              const readings=await reads(expected);
              if(!healthy())throw Error('socket after REST');
              const done=performance.now();
              const hintMs=slots.map(s=>s.firstHint);
              const readMs=slots.map(s=>done-s.baseline);
              for(const s of slots)s.baseline=null;
              return {reads:readings,hints:slots.map((s,i)=>s.hints-before[i]),
                hint_ms:hintMs,authoritative_ms:readMs[0]};
            },
            reconnect:async expected=>{
              if(!healthy())throw Error('socket');
              const state=slots[0],start=performance.now();
              state.intentional=true;state.ws.close(1000);
              await wait(()=>state.closed);
              if(state.code!==1000)throw Error('close code');
              const result=await open(0,state.ids);
              const readings=await reads(expected);
              return {...result,reconnect_ms:performance.now()-start,close_code:state.code,
                reads:readings};
            },
            finish:async ()=>{
              if(!healthy())throw Error('socket');
              for(const s of slots){s.intentional=true;s.ws.close(1000);}
              await wait(()=>slots.every(s=>s.closed));
              if(slots.some(s=>s.error||s.code!==1000))throw Error('close code');
              return slots.map(s=>s.code);
            }
          };
          return await Promise.all(groups.map((ids,i)=>open(i,ids)));
        }""",partitions)
        require(len(admitted)==len(partitions) and not rejected,"eq02_mixed_admission")
        print("EQ02_WSS_ADMISSION="+json.dumps(dict(devices=len(devices),actor=actor+1,
              connections=len(partitions),samples=admitted),separators=(",",":")),flush=True)
        if actor == 1:
            # Only the additional independent principal boundary; reuse the
            # already-passed PF05 anonymous/origin/ordinary scope negatives.
            # Fifth connection is within the per-user cap, so this specifically
            # tests scope rejection, not connection admission.
            denied = page.evaluate("""async id=>{
              const rest=await fetch('/api/v1/devices/'+id,{credentials:'same-origin',
                mode:'same-origin',cache:'no-store',redirect:'error',
                signal:AbortSignal.timeout(4000)});
              const result=await new Promise((resolve,reject)=>{
                const ws=new WebSocket('wss://console.lanveriq.internal/ws');
                let ready=false,rejected=false,accepted=false;
                const timer=setTimeout(()=>{ws.close();reject(Error('scope timeout'));},5000);
                ws.onmessage=e=>{
                  try{
                    const m=JSON.parse(e.data);
                    if(m.type==='system.ready'&&!ready){
                      ready=true;
                      ws.send(JSON.stringify({protocol_version:1,type:'subscribe',
                        request_id:'eq02-cross-scope',device_ids:[id]}));
                    }else if(m.type==='subscription.rejected'&&
                        m.payload.request_id==='eq02-cross-scope')rejected=true;
                    else if(m.type==='subscription.accepted')accepted=true;
                  }catch{clearTimeout(timer);ws.close();reject(Error('scope frame'));}
                };
                ws.onclose=e=>{clearTimeout(timer);resolve({ready,rejected,accepted,code:e.code});};
                ws.onerror=()=>{};
              });
              return {rest:rest.status,noStore:/no-store/i.test(rest.headers.get('cache-control')||''),
                ...result};
            }""",all_devices[0])
            require(denied==dict(rest=404,noStore=True,ready=True,rejected=True,
                                 accepted=False,code=1008) and not rejected,
                    "eq02_mixed_cross_principal_denied")
            print("EQ02_WSS_CROSS_PRINCIPAL_DENIAL=PASS",flush=True)
        pages.append((page,all_devices[actor*16:(actor+1)*16],len(partitions)))
    require(sum(p[2] for p in pages)==len(devices)//4,"eq02_mixed_exact_socket_count")
    return pages,rejected


def eq02_mixed_projection(sql, group_ids):
    # Exact same rounded epoch projection as JpaDeviceDirectoryRepository.
    quoted = ",".join("'"+str(uuid.UUID(d))+"'" for d in group_ids)
    return json.loads(sql("SELECT json_object_agg(d.id::text,"
        "CAST(EXTRACT(EPOCH FROM h.received_at) AS BIGINT)) FROM devices d "
        "LEFT JOIN device_heartbeat_latest h ON h.device_id=d.id "
        "WHERE d.id IN ("+quoted+");"))


def verify_eq02_http_load(root_arg, container, server_pid, queue_phase=None):
    """Opt-in multi-device transport diagnostic on the existing disposable stack.

    Reviewed pending rows are fixtures, not real registration. Real activation
    and every telemetry write go through the existing double-mTLS HTTP ingress.
    Exclusive explicit modes: fresh curl HTTP/2 (optional mixed Web/WSS)
    or a bounded Release Rust heartbeat/SQLite Client comparison or the
    explicit 32-device operational queue checkpoint. No mode proves installed
    runtime or production capacity.
    """
    import base64
    import hashlib
    import threading

    mixed = os.environ.get("LANVERIQ_SYNTHETIC_EQ02_MIXED","0")
    require(mixed in ("0","1"),"eq02_mixed_flag")
    mixed = mixed == "1"
    rust_flag = os.environ.get("LANVERIQ_SYNTHETIC_EQ02_RUST","0")
    http_flag = os.environ.get("LANVERIQ_SYNTHETIC_EQ02_HTTP","0")
    queue_flag = os.environ.get("LANVERIQ_SYNTHETIC_EQ02_QUEUE", "0")
    require(eq02_manual_mode(rust_flag, http_flag, queue_flag, mixed, queue_phase),
            "eq02_exclusive_manual_mode")
    continuing_queue = queue_phase in ("offline", "drain")
    rust = rust_flag == "1"
    require(os.environ.get("GITHUB_ACTIONS") == "true" and
            os.environ.get("GITHUB_REF") == "refs/heads/main" and
            os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch" and
            os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted" and
            os.environ.get("RUNNER_OS") == "Linux" and os.getuid() != 0 and
            all(os.environ.get(k) == "1" for k in (
                "LANVERIQ_SYNTHETIC_CADDY_BRIDGE", "LANVERIQ_SYNTHETIC_AGENT_BUSINESS_LOOP",
                "LANVERIQ_SYNTHETIC_PF08_EVENTS", "LANVERIQ_SYNTHETIC_PF03_ASSET_FIELDS",
                "LANVERIQ_SYNTHETIC_CHAIN_UI", "LANVERIQ_SYNTHETIC_PF05_WSS")) and
            all(os.environ.get(k, "0") == "0" for k in (
                "LANVERIQ_SYNTHETIC_EQ01_ACTIVE", "LANVERIQ_SYNTHETIC_EQ01_QUEUE")),
            "eq02_hosted_manual_scope")
    root = Path(root_arg)
    require(root.is_absolute() and root.parent == Path("/tmp") and
            root.name.startswith("tmp.") and root.is_dir() and not root.is_symlink() and
            root.stat().st_uid == os.getuid() and root.stat().st_mode & 0o077 == 0,
            "eq02_private_root")
    require(re.fullmatch(r"[0-9a-f]{64}", container) is not None and
            server_pid.isdecimal(), "eq02_process_identity")
    proc = Path("/proc") / server_pid
    require(proc.stat().st_uid == os.getuid() and
            (proc/"comm").read_text().strip() == "java", "eq02_own_spring_process")

    def command(args, body=None):
        run = subprocess.run(args, input=body, capture_output=True, timeout=12,
                             check=False)
        require(run.returncode == 0, "eq02_disposable_command")
        return run.stdout

    # Bind the passed container to THIS shell's private synthetic DB mount.
    # Do not inspect or print container environment/password values.
    mount = command(["docker", "inspect", "--format",
                     '{{range .Mounts}}{{if eq .Destination "/run/secrets/synthetic-password"}}{{.Source}}{{end}}{{end}}',
                     container]).decode().strip()
    require(mount == str(root/"postgres-password"), "eq02_exact_database_custody")

    def sql(statement):
        return command(["docker", "exec", "-i", container, "psql", "-U", "lanveriq",
                        "-d", "lanveriq", "-XAtq", "-v", "ON_ERROR_STOP=1"],
                       statement.encode()).decode().strip()

    require(sql("SHOW server_version_num;") == "180007" and
            sql("SELECT count(*) FROM device_groups WHERE name='synthetic-eq02-http-load';")
            == ("1" if continuing_queue else "0") and
            sql(f"SELECT count(*) FROM device_credentials WHERE device_id='{DEVICE}' AND status='revoked';") == "1",
            "eq02_after_original_fixture")
    ca = root/"public-caddy-root.crt"
    manifest = root/"eq02-identities"
    require(ca.is_file() and not ca.is_symlink() and manifest.is_file() and
            not manifest.is_symlink() and manifest.stat().st_mode & 0o077 == 0,
            "eq02_private_identity_manifest")
    lines = manifest.read_text().splitlines()
    require(len(lines) == 32, "eq02_distinct_manifest_count")
    identities = []
    seed = ["BEGIN;", "INSERT INTO device_groups(name) VALUES ('synthetic-eq02-http-load');"]
    password = None
    if mixed:
        with os.fdopen(3,"r",encoding="utf-8") as secret:
            password = secret.readline().rstrip("\r\n")
        require(re.fullmatch(r"[0-9a-f]{48}",password) is not None,"eq02_mixed_private_secret")
        require(sql("SELECT count(*) FROM device_groups WHERE name='synthetic-eq02-http-load-b';")=="0"
                and sql("SELECT count(*) FROM users WHERE normalized_login IN "
                        "('synthetic-eq02-reader-1','synthetic-eq02-reader-2');")=="0",
                "eq02_mixed_fresh_principals")
        seed.append("INSERT INTO device_groups(name) VALUES ('synthetic-eq02-http-load-b');")
        # Reuse disposable login hash only, with new independent user IDs and
        # disjoint least-privilege scopes. Original owner/grants unchanged.
        for actor,group in ((1,"synthetic-eq02-http-load"),(2,"synthetic-eq02-http-load-b")):
            seed.append(f"""
                INSERT INTO users(normalized_login,password_hash)
                SELECT 'synthetic-eq02-reader-{actor}',password_hash FROM users
                WHERE normalized_login='synthetic-owner';
                INSERT INTO user_role_scopes(user_id,role_id,device_group_id)
                SELECT u.id,r.id,g.id FROM users u CROSS JOIN roles r CROSS JOIN device_groups g
                WHERE u.normalized_login='synthetic-eq02-reader-{actor}' AND r.code='it_operator'
                  AND g.name='{group}';
            """)
    for i, line in enumerate(lines, 1):
        name, device = line.split()
        require(name == f"eq02-{i}" and str(uuid.UUID(device)) == device and
                device not in (DEVICE, UNSCOPED), "eq02_generated_identity")
        key, csr, cert = (root/"pki"/(name+suffix) for suffix in (".key", ".csr", ".crt"))
        require(all(p.is_file() and not p.is_symlink() and
                    p.stat().st_uid == os.getuid() for p in (key, csr, cert)) and
                key.stat().st_mode & 0o077 == 0, "eq02_private_leaf")
        command(["openssl", "req", "-in", str(csr), "-verify", "-noout"])
        command(["openssl", "verify", "-purpose", "sslclient", "-CAfile",
                 str(root/"pki/approved-client-ca.crt"), str(cert)])
        der = command(["openssl", "x509", "-in", str(cert), "-outform", "DER"])
        public = command(["openssl", "req", "-in", str(csr), "-pubkey", "-noout"])
        spki = command(["openssl", "pkey", "-pubin", "-outform", "DER"], public)
        leaf_public = command(["openssl", "x509", "-in", str(cert), "-pubkey", "-noout"])
        require(spki == command(["openssl", "pkey", "-pubin", "-outform", "DER"], leaf_public),
                "eq02_leaf_csr_spki")
        raw = csr.read_bytes()
        fp = hashlib.sha256(der).hexdigest()
        digest = hashlib.sha256(raw).hexdigest()
        spki_digest = hashlib.sha256(spki).hexdigest()
        public64 = base64.b64encode(raw).decode("ascii")
        serial = command(["openssl", "x509", "-in", str(cert), "-noout", "-serial"]).decode().strip()
        require(re.fullmatch(r"serial=[0-9A-Fa-f]+", serial) is not None,
                "eq02_leaf_serial")
        group = "synthetic-eq02-http-load-b" if mixed and i>16 else "synthetic-eq02-http-load"
        seed.append(f"""
            INSERT INTO devices(id,group_id,enrollment_state)
            VALUES ('{device}',(SELECT id FROM device_groups
                WHERE name='{group}'),'pending_certificate');
            INSERT INTO device_enrollment_csrs(device_id,csr_pem_public,csr_sha256_digest,
                csr_spki_digest,pending_expires_at,reviewed_by,reviewed_at)
            VALUES ('{device}',convert_from(decode('{public64}','base64'),'UTF8'),
                '{digest}','{spki_digest}',clock_timestamp()+INTERVAL '1 hour',
                '00000000-0000-7000-8000-000000000042',clock_timestamp());
            INSERT INTO device_credentials(device_id,client_cert_sha256_fingerprint,
                issuer_id,serial_number,csr_spki_digest,status,issued_at,expires_at)
            VALUES ('{device}','{fp}','synthetic-approved-agent-ca','{serial[7:]}',
                '{spki_digest}','pending',clock_timestamp()-INTERVAL '1 hour',
                clock_timestamp()+INTERVAL '1 hour');
        """)
        identities.append(dict(id=device, cert=cert, key=key, fp=fp,
                               heartbeats=[], events=[], revision=0, snapshot=None, last=None))
    require(len({d["id"] for d in identities}) == len({d["fp"] for d in identities}) == 32,
            "eq02_independent_device_and_leaf")
    if not continuing_queue:
        sql("\n".join(seed+["COMMIT;"]))
        require(sql("SELECT count(*) FROM devices d JOIN device_groups g ON g.id=d.group_id "
                    "WHERE g.name IN ('synthetic-eq02-http-load','synthetic-eq02-http-load-b') "
                    "AND d.enrollment_state='pending_certificate';") == "32",
                "eq02_pending_fixture_exact")

    if mixed:
        require(sql("SELECT count(*) FROM users u JOIN user_role_scopes s ON s.user_id=u.id "
                    "JOIN roles r ON r.id=s.role_id JOIN device_groups g ON g.id=s.device_group_id "
                    "WHERE r.code='it_operator' AND ((u.normalized_login='synthetic-eq02-reader-1' "
                    "AND g.name='synthetic-eq02-http-load') OR (u.normalized_login='synthetic-eq02-reader-2' "
                    "AND g.name='synthetic-eq02-http-load-b'));")=="2"
                and sql("SELECT count(*) FROM user_role_scopes s JOIN users u ON u.id=s.user_id "
                        "WHERE u.normalized_login IN ('synthetic-eq02-reader-1','synthetic-eq02-reader-2');")=="2",
                "eq02_mixed_exact_disjoint_grants")

    def new_id():
        return str(uuid.uuid4())

    def utc():
        return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

    def post(d, route, body, expected=200, path_id=None):
        require(route in ("activate", "heartbeats", "inventory", "event-batches"),
                "eq02_fixed_route")
        target = path_id or d["id"]
        encoded = json.dumps(body, separators=(",", ":")).encode()
        start = time.monotonic()
        result = subprocess.run(
            ["curl", "--disable", "--silent", "--show-error", "--noproxy", "*",
             "--proto", "=https", "--http2", "--tlsv1.3", "--tls-max", "1.3",
             "--max-time", "8", "--cacert", str(ca), "--cert", str(d["cert"]),
             "--key", str(d["key"]), "--resolve", "agent.lanveriq.internal:443:127.0.0.1",
             "-H", "Content-Type: application/json", "--data-binary", "@-",
             "--write-out", "\n%{http_code} %{http_version} %{time_connect} "
             "%{time_appconnect} %{time_pretransfer} %{time_starttransfer} %{time_total} "
             "%header{cache-control}",
             f"https://agent.lanveriq.internal/api/v1/devices/{target}/{route}"],
            input=encoded, capture_output=True, timeout=10, check=False)
        elapsed = (time.monotonic()-start)*1000
        require(result.returncode == 0, "eq02_transport_no_retry")
        raw, sep, meta = result.stdout.decode().rpartition("\n")
        require(bool(sep), "eq02_http_metadata")
        code, version, *remaining = meta.split(" ", 7)
        require(len(remaining) == 6, "eq02_http_timing_metadata")
        cache_control = remaining[-1]
        timing = eq02_curl_timing(remaining[:-1], elapsed)
        require(code == str(expected) and version == "2" and
                "no-store" in cache_control.lower(),
                "eq02_status_protocol_no_store")
        if expected != 200:
            require(not raw, "eq02_denied_empty")
            return None, timing
        ack = json.loads(raw)
        stamp = ack.get("server_time")
        require(isinstance(stamp, str) and stamp.endswith("Z") and
                datetime.fromisoformat(stamp.replace("Z", "+00:00")).tzinfo is not None,
                "eq02_ack_time")
        return ack, timing

    def activate(d):
        rid = new_id()
        ack, elapsed = post(d, "activate", dict(schema_version=1, device_id=d["id"],
                                               agent_version="0.1.0", request_id=rid))
        require(ack == dict(schema_version=1, device_id=d["id"], enrollment_state="active",
                            request_id=rid, server_time=ack["server_time"]), "eq02_activation_ack")
        return elapsed

    def heartbeat(d, rid):
        return dict(schema_version=1, device_id=d["id"], request_id=rid, sent_at=utc(),
                    agent_version="0.1.0", policy_version=1, status="running",
                    capabilities={}, queue_count=0, queue_bytes=0, oldest_pending_at=None,
                    last_successful_upload_at=None, dropped_count=0,
                    integrity_degraded=False, collection_errors=[])

    def event_ack(d, batch):
        ack, elapsed = post(d, "event-batches", batch)
        require(set(ack) == {"schema_version", "accepted_sequences", "server_time", "request_id"}
                and ack["schema_version"] == 1 and
                ack["accepted_sequences"] == [e["device_sequence"] for e in batch["events"]] and
                uuid.UUID(ack["request_id"]).int != 0, "eq02_exact_event_ack")
        return elapsed

    def pulse(d, inventory):
        rid = new_id()
        ack, ms = post(d, "heartbeats", heartbeat(d, rid))
        require(set(ack) == {"request_id", "server_time"} and ack["request_id"] == rid,
                "eq02_exact_heartbeat_ack")
        d["heartbeats"].append(rid)
        times = [("heartbeat", ms)]
        now = utc()
        events = [dict(event_id=new_id(), device_sequence=len(d["events"])+i+1,
                       schema_version=1, source="agent_transport", event_type="collection_gap",
                       policy_version=1, occurred_at=now, payload=dict(
                           affected_source="agent_transport", reason="quota_exceeded",
                           range_start=now, range_end=now)) for i in range(10)]
        batch = dict(schema_version=1, device_id=d["id"], batch_id=new_id(), events=events)
        times.append(("append10", event_ack(d, batch)))
        d["events"].extend([[e["device_sequence"], e["event_id"]] for e in events])
        d["last"] = batch
        if inventory:
            revision, snap = d["revision"]+1, new_id()
            body = dict(schema_version=1, device_id=d["id"], snapshot_id=snap,
                        inventory_revision=revision, observed_at=utc(),
                        hardware=dict(manufacturer="Synthetic", model="EQ02",
                                      cpu=dict(model="Synthetic CPU", arch="x86_64",
                                               physical_cores=4, logical_cores=8),
                                      memory=dict(total_bytes=8_000_000_000)),
                        os=dict(family="linux", name="Synthetic Linux", version="1", arch="x86_64"),
                        interfaces=[], volumes=[], capabilities={})
            ack, elapsed = post(d, "inventory", body)
            require(ack == dict(schema_version=1, device_id=d["id"], snapshot_id=snap,
                                inventory_revision=revision, outcome="applied",
                                server_time=ack["server_time"]), "eq02_exact_inventory_ack")
            d["revision"], d["snapshot"] = revision, snap
            times.append(("inventory", elapsed))
        return times

    def durable(d):
        did = d["id"]
        actual = json.loads(sql(f"""
            SELECT json_build_object(
                'heartbeats',coalesce((SELECT json_agg(request_id ORDER BY request_id)
                    FROM device_heartbeat_request_ids WHERE device_id='{did}'),'[]'::json),
                'events',coalesce((SELECT json_agg(json_build_array(device_sequence,event_id)
                    ORDER BY device_sequence) FROM endpoint_events WHERE device_id='{did}'),'[]'::json),
                'inventory',(SELECT json_build_array(inventory_revision,snapshot_id)
                    FROM device_inventory_current WHERE device_id='{did}'));
        """))
        require(actual == dict(heartbeats=sorted(d["heartbeats"]), events=d["events"],
                               inventory=[d["revision"],d["snapshot"]]
                               if d["snapshot"] else None), "eq02_exact_durable_membership")

    def proc_sample():
        fields = (proc/"stat").read_text().rsplit(")", 1)[1].split()
        memory = {line.split(":")[0]: int(line.split()[1])
                  for line in (proc/"smaps_rollup").read_text().splitlines()
                  if line.startswith(("Rss:", "Pss:"))}
        require(set(memory) == {"Rss","Pss"}, "eq02_server_resource_sample")
        return int(fields[11])+int(fields[12]), memory["Rss"], memory["Pss"]

    def database_sample():
        return json.loads(sql("""
            SELECT json_build_object(
                'wal',pg_wal_lsn_diff(pg_current_wal_lsn(),'0/0')::bigint,
                'bytes',pg_total_relation_size('endpoint_events')+
                        pg_total_relation_size('device_heartbeat_request_ids')+
                        pg_total_relation_size('device_inventory_current'),
                'sessions',(SELECT count(*) FROM pg_stat_activity
                    WHERE datname=current_database() AND pid<>pg_backend_pid()),
                'active',(SELECT count(*) FROM pg_stat_activity WHERE datname=current_database()
                    AND pid<>pg_backend_pid() AND state='active'),
                'locks',(SELECT count(*) FROM pg_stat_activity WHERE datname=current_database()
                    AND pid<>pg_backend_pid() AND wait_event_type='Lock'),
                'blocks_read',blks_read,'blocks_hit',blks_hit)
            FROM pg_stat_database WHERE datname=current_database();
        """))

    def report(label, n, round_no, values):
        require(bool(values), "eq02_nonempty_latency")
        def quantiles(key):
            ordered = sorted(v[key] for v in values)
            return {f"p{p}_ms":round(ordered[math.ceil(p/100*len(ordered))-1],3)
                    for p in (50,95,99)}
        print("EQ02_HTTP_LATENCY="+json.dumps(dict(
            devices=n, round=round_no, operation=label, samples=len(values),
            **quantiles("wall_ms"), errors=0),separators=(",",":")),flush=True)
        print("EQ02_HTTP_PHASES="+json.dumps(dict(
            devices=n, round=round_no, operation=label, samples=len(values),
            phases={key:quantiles(key) for key in EQ02_CURL_PHASES}),
            separators=(",",":")),flush=True)


    def rust_heartbeat_calibration():
        """Independent Release example processes, not installed Agent runtime."""
        import selectors

        binary = (Path(__file__).resolve().parent.parent /
                  "apps/agent/target/release/examples/linux_batch_a_http_synthetic")
        require(binary.is_file() and not binary.is_symlink() and
                binary.stat().st_uid == os.getuid() and os.access(binary, os.X_OK),
                "eq02_rust_release_binary")
        require(Path(os.environ.get("LANVERIQ_SYNTHETIC_AGENT_HTTP_PKI", "/")) == root/"pki",
                "eq02_rust_private_pki")
        work = root/"eq02-rust"
        work.mkdir(mode=0o700, exist_ok=False)

        def arm(selected, round_no, mode):
            processes = []
            results = []
            n = len(selected)
            try:
                with selectors.DefaultSelector() as ready:
                    for d in selected:
                        env = dict(os.environ, LANVERIQ_SYNTHETIC_EQ02_RUST_TIER=str(n))
                        p = subprocess.Popen([str(binary), "eq02-heartbeat", d["id"],
                                              str(round_no), mode],
                                             stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                             stderr=subprocess.DEVNULL, bufsize=0, env=env)
                        processes.append(p)
                        ready.register(p.stdout, selectors.EVENT_READ, bytearray())
                    deadline = time.monotonic()+45
                    while ready.get_map():
                        remaining = deadline-time.monotonic()
                        require(remaining > 0, "eq02_rust_ready_deadline")
                        for key,_ in ready.select(timeout=min(remaining,0.25)):
                            chunk = os.read(key.fd, 64)
                            require(bool(chunk), "eq02_rust_ready_eof")
                            key.data.extend(chunk)
                            require(b"READY\n".startswith(key.data), "eq02_rust_ready_marker")
                            if key.data == b"READY\n":
                                ready.unregister(key.fileobj)
                start = time.monotonic()
                for p in processes:
                    p.stdin.write(b"GO\n")
                    p.stdin.flush()
                deadline = start+90
                for p in processes:
                    remaining = deadline-time.monotonic()
                    require(remaining > 0, "eq02_rust_arm_deadline")
                    output,_ = p.communicate(timeout=remaining)
                    require(p.returncode == 0 and len(output) < 8192, "eq02_rust_worker_result")
                    result = json.loads(output)
                    require(set(result) == {"samples","ticks","seconds","rss_kib","pss_kib","checkpoint"}
                            and result["checkpoint"] is True and len(result["samples"]) == 5
                            and all(type(result[k]) is int and result[k] >= 0
                                    for k in ("ticks","rss_kib","pss_kib"))
                            and result["rss_kib"] >= result["pss_kib"] > 0
                            and math.isfinite(result["seconds"]) and result["seconds"] > 0,
                            "eq02_rust_result_shape")
                    results.append(result)
                elapsed = time.monotonic()-start
            finally:
                for p in processes:
                    if p.poll() is None:
                        p.kill()
                for p in processes:
                    p.wait(timeout=5)
                    p.stdin.close()
                    p.stdout.close()
            for d,result in zip(selected,results,strict=True):
                for sample in result["samples"]:
                    require(set(sample) == {"request_id","wall_ms","transport_ms"}
                            and str(uuid.UUID(sample["request_id"])) == sample["request_id"]
                            and uuid.UUID(sample["request_id"]).int != 0
                            and sample["request_id"] not in d["heartbeats"]
                            and all(math.isfinite(sample[k]) and sample[k] >= 0
                                    for k in ("wall_ms","transport_ms"))
                            and sample["wall_ms"] >= sample["transport_ms"],
                            "eq02_rust_sample_shape")
                    d["heartbeats"].append(sample["request_id"])
                durable(d)
            measured = [s for result in results for s in result["samples"][1:]]
            require(len(measured) == n*4,"eq02_rust_sample_count")
            def quantile(values):
                ordered = sorted(values)
                return {f"p{p}":round(ordered[math.ceil(len(ordered)*p/100)-1],3)
                        for p in (50,95,99)}
            print("EQ02_RUST_ARM="+json.dumps(dict(
                devices=n,round=round_no,mode=mode,measured=len(measured),warmup=n,
                wall_ms=quantile([s["wall_ms"] for s in measured]),
                transport_ms=quantile([s["transport_ms"] for s in measured]),
                process_cpu_one_core_percent=quantile([
                    result["ticks"]/os.sysconf("SC_CLK_TCK")/result["seconds"]*100
                    for result in results]),
                rss_peak_kib=quantile([r["rss_kib"] for r in results]),
                pss_peak_kib=quantile([r["pss_kib"] for r in results]),
                arm_elapsed_seconds=round(elapsed,3),exact_membership=True,errors=0),
                separators=(",",":")),flush=True)

        print("EQ02_RUST_ENV="+json.dumps(dict(
            sha=os.environ.get("GITHUB_SHA","unknown"),logical_cpus=os.cpu_count(),
            kernel=os.uname().release,image=os.environ.get("ImageVersion","unknown"),
            devices=[4,16,32],rounds=3,warmup=1,measured=4,
            comparison="fresh vs retained AgentTlsTransport Client",
            note="synthetic explicit SQLite heartbeat bursts; actual socket reuse not instrumented"),
            separators=(",",":")),flush=True)
        previous = 0
        for n in (4,16,32):
            selected = identities[:n]
            with ThreadPoolExecutor(max_workers=n) as pool:
                activation = list(pool.map(activate,identities[previous:n]))
            report("activate",n,0,activation)
            previous = n
            require(sql("SELECT count(*) FROM devices d JOIN device_groups g ON g.id=d.group_id "
                        "JOIN device_credentials c ON c.device_id=d.id "
                        "WHERE g.name='synthetic-eq02-http-load' AND d.enrollment_state='active' "
                        "AND c.status='active';") == str(n), "eq02_rust_activation_count")
            if n == 4:
                post(selected[0],"heartbeats",heartbeat(selected[1],new_id()),
                     expected=403,path_id=selected[1]["id"])
                durable(selected[1])
            for round_no in range(1,4):
                order = ("fresh","retained") if round_no%2 else ("retained","fresh")
                for mode in order:
                    arm(selected,round_no,mode)
        require(sum(len(d["heartbeats"]) for d in identities) == 1560
                and all(not d["events"] and d["revision"] == 0 for d in identities),
                "eq02_rust_total_membership")
        print("EQ02_RUST_COMPLETE activation=32 arms=18 processes=312 heartbeats=1560 "
              "measured=1248 warmup=312 exact_membership=PASS "
              "actual_TLS_reuse=NOT_MEASURED queue_recovery=NOT_RUN",flush=True)

    def rust_queue_checkpoint():
        """32 owner-bound stores, one real Caddy outage, explicit drain only."""
        import selectors
        import sqlite3
        import stat
        import tempfile

        binary = (Path(__file__).resolve().parent.parent /
                  "apps/agent/target/release/examples/linux_batch_a_http_synthetic")
        require(binary.is_file() and not binary.is_symlink() and
                binary.stat().st_uid == os.getuid() and os.access(binary, os.X_OK),
                "eq02_queue_release_binary")
        require(Path(os.environ.get("LANVERIQ_SYNTHETIC_AGENT_HTTP_PKI", "/")) == root/"pki",
                "eq02_queue_private_pki")
        work = root/"eq02-queue"
        if queue_phase == "fill":
            work.mkdir(mode=0o700, exist_ok=False)
        require(work.is_dir() and not work.is_symlink() and
                work.stat().st_uid == os.getuid() and work.stat().st_mode & 0o077 == 0,
                "eq02_queue_private_work")

        def private(path):
            info = path.lstat()
            require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid() and
                    info.st_nlink == 1 and info.st_mode & 0o077 == 0,
                    "eq02_queue_private_file")
            return path

        def ids(index, count):
            rows = []
            for line in private(work/f"eq02-{index}.ids").read_text().splitlines():
                sequence, event = line.split(":")
                require(int(sequence) == len(rows)+1 and str(uuid.UUID(event)) == event and
                        uuid.UUID(event).int != 0, "eq02_queue_id_shape")
                rows.append([int(sequence), event])
            require(len(rows) == count and len({row[1] for row in rows}) == count,
                    "eq02_queue_id_count")
            return rows

        def digest(value):
            return hashlib.sha256(json.dumps(value, separators=(",", ":")).encode()).hexdigest()

        def snapshot(index, d, count, prepared, next_sequence):
            path = private(work/f"eq02-{index}.sqlite")
            require(all(not os.path.lexists(str(path)+suffix)
                        for suffix in ("-wal", "-shm", "-journal")),
                    "eq02_queue_closed_sqlite")
            with sqlite3.connect(path.as_uri()+"?mode=ro&immutable=1", uri=True) as db:
                state = db.execute(
                    "SELECT next_sequence,event_delivery_mode,event_delivery_halted "
                    "FROM agent_state WHERE singleton=1").fetchone()
                require(state == (next_sequence, 1, 0), "eq02_queue_sequence_mode")
                owner = db.execute(
                    "SELECT device_id,credential_epoch_id,cert_sha256_fingerprint,"
                    "ca_sha256,state_json,generation FROM local_development_heartbeat "
                    "WHERE singleton=1").fetchone()
                require(owner is not None and owner[:3] ==
                        (d["id"], private(work/f"eq02-{index}.epoch").read_text(), d["fp"]),
                        "eq02_queue_owner_binding")
                checkpoint = json.loads(owner[4])
                require(checkpoint.get("last_acknowledged_at") is not None and
                        checkpoint.get("pending_request_id") is None and
                        checkpoint.get("halted") is None, "eq02_queue_heartbeat_ack")
                rows = db.execute(
                    "SELECT device_sequence,event_id,schema_version,source,event_type,"
                    "policy_version,occurred_at_utc,payload_json,content_digest,bytes "
                    "FROM outbox_events ORDER BY device_sequence").fetchall()
                require(len(rows) == count and all(row[2:6] ==
                        (1, "agent_transport", "collection_gap", 2) for row in rows),
                        "eq02_queue_operational_rows")
                if count:
                    require([list(row[:2]) for row in rows] == ids(index, count),
                            "eq02_queue_exact_local_membership")
                batches = db.execute(
                    "SELECT batch_id,last_sequence,content_fingerprint FROM upload_batches"
                    ).fetchall()
                if prepared:
                    require(len(batches) == 1 and batches[0][1] == 100 and
                            str(uuid.UUID(batches[0][0])) == batches[0][0] and
                            re.fullmatch(r"[0-9a-f]{64}", batches[0][2]) is not None,
                            "eq02_queue_exact_prepared")
                else:
                    require(not batches, "eq02_queue_no_batch")
                return dict(rows=digest(rows), owner=digest(owner), batches=[list(b) for b in batches])

        def save_state(label, value):
            fd = os.open(work/f"{label}.json", os.O_WRONLY|os.O_CREAT|os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(value, stream, separators=(",", ":"))

        def load_state(label):
            value = json.loads(private(work/f"{label}.json").read_text())
            require(len(value) == 32, "eq02_queue_state_count")
            return value

        def remote_count():
            return sql("SELECT count(*) FROM endpoint_events e JOIN devices d ON d.id=e.device_id "
                       "JOIN device_groups g ON g.id=d.group_id "
                       "WHERE g.name='synthetic-eq02-http-load';")

        def remote_bound():
            actual = json.loads(sql("""
                SELECT coalesce(json_agg(json_build_array(d.id,
                    (SELECT count(*) FROM device_heartbeat_request_ids h WHERE h.device_id=d.id),
                    (SELECT inventory_revision FROM device_inventory_current i WHERE i.device_id=d.id))
                    ORDER BY d.id),'[]'::json)
                FROM devices d JOIN device_groups g ON g.id=d.group_id
                JOIN device_credentials c ON c.device_id=d.id
                WHERE g.name='synthetic-eq02-http-load' AND d.enrollment_state='active'
                AND c.status='active';
            """))
            require(actual == [[d["id"], 1, 1] for d in sorted(identities, key=lambda d:d["id"])],
                    "eq02_queue_remote_binding_and_acks")

        def run_workers(phase, limit):
            processes, results, diagnostics = [], [], []
            server_before, db_before = proc_sample(), database_sample()
            start = time.monotonic()
            try:
                with selectors.DefaultSelector() as ready:
                    for d in identities:
                        diagnostic = tempfile.TemporaryFile(dir=work)
                        diagnostics.append(diagnostic)
                        p = subprocess.Popen([str(binary), "eq02-queue", d["id"], phase, "32"],
                                             stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                             stderr=diagnostic, bufsize=0)
                        processes.append(p)
                        ready.register(p.stdout, selectors.EVENT_READ, bytearray())
                    deadline = time.monotonic()+45
                    while ready.get_map():
                        remaining = deadline-time.monotonic()
                        require(remaining > 0, "eq02_queue_ready_deadline")
                        for key,_ in ready.select(timeout=min(remaining, 0.25)):
                            chunk = os.read(key.fd, 64)
                            require(bool(chunk), "eq02_queue_ready_eof")
                            key.data.extend(chunk)
                            require(b"READY\n".startswith(key.data), "eq02_queue_ready_marker")
                            if key.data == b"READY\n":
                                ready.unregister(key.fileobj)
                for p in processes:
                    p.stdin.write(b"GO\n")
                    p.stdin.flush()
                deadline = start+limit
                for index, p in enumerate(processes, 1):
                    remaining = deadline-time.monotonic()
                    require(remaining > 0, "eq02_queue_worker_deadline")
                    output,_ = p.communicate(timeout=remaining)
                    if p.returncode != 0:
                        diagnostic = diagnostics[index-1]
                        size = diagnostic.seek(0, os.SEEK_END)
                        diagnostic.seek(max(0, size-8192))
                        marker = eq02_queue_diagnostic(diagnostic.read(8192))
                        print(f"EQ02_QUEUE_FAILURE phase={phase} worker={index} "
                              f"exit={p.returncode} {marker}", flush=True)
                    require(p.returncode == 0 and len(output) < 8192, "eq02_queue_worker_result")
                    result = json.loads(output)
                    require(set(result) == {"phase","count","batch_ms","seconds","ticks",
                                            "rss_kib","pss_kib"} and result["phase"] == phase and
                            result["count"] == (0 if phase == "drain" else 2048) and
                            len(result["batch_ms"]) == (21 if phase == "drain" else 0) and
                            all(type(result[k]) is int and result[k] >= 0
                                for k in ("ticks","rss_kib","pss_kib")) and
                            result["rss_kib"] >= result["pss_kib"] > 0 and
                            math.isfinite(result["seconds"]) and result["seconds"] > 0 and
                            all(math.isfinite(v) and v >= 0 for v in result["batch_ms"]),
                            "eq02_queue_resource_shape")
                    results.append(result)
            finally:
                for p in processes:
                    if p.poll() is None:
                        p.kill()
                for p in processes:
                    p.wait(timeout=5)
                    p.stdin.close()
                    p.stdout.close()
                for diagnostic in diagnostics:
                    diagnostic.close()
            elapsed = time.monotonic()-start
            server_after, db_after = proc_sample(), database_sample()
            def quantile(values):
                ordered = sorted(values)
                return {f"p{p}":round(ordered[math.ceil(len(ordered)*p/100)-1],3)
                        for p in (50,95,99)}
            timings = [v for r in results for v in r["batch_ms"]]
            print("EQ02_QUEUE_PHASE="+json.dumps(dict(
                phase=phase, workers=len(results), seconds=round(elapsed,3),
                batch_count=len(timings), batch_ms=quantile(timings) if timings else None,
                worker_seconds=quantile([r["seconds"] for r in results]),
                worker_cpu_one_core_percent=quantile([
                    r["ticks"]/os.sysconf("SC_CLK_TCK")/r["seconds"]*100 for r in results]),
                rss_sampled_max_kib=quantile([r["rss_kib"] for r in results]),
                pss_sampled_max_kib=quantile([r["pss_kib"] for r in results]),
                server_before=server_before,server_after=server_after,
                db_before=db_before,db_after=db_after,errors=0),
                separators=(",",":")),flush=True)

        if queue_phase == "fill":
            print("EQ02_QUEUE_ENV="+json.dumps(dict(
                sha=os.environ.get("GITHUB_SHA","unknown"), logical_cpus=os.cpu_count(),
                kernel=os.uname().release, image=os.environ.get("ImageVersion","unknown"),
                binary_sha256=hashlib.sha256(binary.read_bytes()).hexdigest(),
                devices=32, queue_limit=2048, batch_limit=100,
                note="boundary/periodic per-process resources, not simultaneous aggregate peaks"),
                separators=(",",":")),flush=True)
            with ThreadPoolExecutor(max_workers=32) as pool:
                activation = list(pool.map(activate, identities))
            report("queue_activate", 32, 0, activation)
            post(identities[0], "heartbeats", heartbeat(identities[1], new_id()),
                 expected=403, path_id=identities[1]["id"])
            require(remote_count() == "0", "eq02_queue_initial_pg_empty")
            run_workers("fill", 900)
            remote_bound()
            require(remote_count() == "0", "eq02_queue_fill_pg_empty")
            state = [snapshot(i, d, 2048, False, 2049)
                     for i,d in enumerate(identities, 1)]
            save_state("fill", state)
            print("EQ02_QUEUE_FILL devices=32 retained=65536 rejected=32 sequence_unchanged=PASS",
                  flush=True)
        elif queue_phase == "offline":
            filled = load_state("fill")
            require([snapshot(i,d,2048,False,2049)
                     for i,d in enumerate(identities,1)] == filled and remote_count() == "0",
                    "eq02_queue_before_outage")
            run_workers("offline", 60)
            offline = [snapshot(i,d,2048,True,2049) for i,d in enumerate(identities,1)]
            require(all(a["rows"] == b["rows"] and a["owner"] == b["owner"]
                        for a,b in zip(filled,offline,strict=True)),
                    "eq02_queue_outage_unchanged")
            run_workers("offline", 60)
            require([snapshot(i,d,2048,True,2049)
                     for i,d in enumerate(identities,1)] == offline and remote_count() == "0",
                    "eq02_queue_same_prepared_after_reopen")
            save_state("offline", offline)
            print("EQ02_QUEUE_OFFLINE retained=65536 prepared=32 exact_reopen=PASS pg_empty=PASS",
                  flush=True)
        else:
            offline = load_state("offline")
            require([snapshot(i,d,2048,True,2049)
                     for i,d in enumerate(identities,1)] == offline and remote_count() == "0",
                    "eq02_queue_before_recovery")
            initial_ids = [digest(ids(i,2048)) for i in range(1,33)]
            run_workers("drain", 300)
            require(remote_count() == "65568", "eq02_queue_pg_total")
            remote_bound()
            all_ids = set()
            for i,d in enumerate(identities,1):
                current = snapshot(i,d,0,False,2050)
                require(current["owner"] == offline[i-1]["owner"], "eq02_queue_owner_unchanged")
                expected = ids(i,2049)
                require(digest(expected[:2048]) == initial_ids[i-1] and
                        not all_ids.intersection(row[1] for row in expected),
                        "eq02_queue_original_and_unique_ids")
                all_ids.update(row[1] for row in expected)
                actual = json.loads(sql(f"""
                    SELECT coalesce(json_agg(json_build_array(device_sequence,event_id)
                        ORDER BY device_sequence),'[]'::json)
                    FROM endpoint_events WHERE device_id='{d["id"]}';
                """))
                require(actual == expected, "eq02_queue_exact_pg_membership")
            require(len(all_ids) == 65568, "eq02_queue_global_unique")
            print("EQ02_QUEUE_COMPLETE devices=32 initial=65536 readmitted=32 "
                  "accepted=65568 batches=672 reopened_empty=PASS exact_pg_membership=PASS",
                  flush=True)

    if queue_phase is not None:
        rust_queue_checkpoint()
        return
    if rust:
        rust_heartbeat_calibration()
        return

    print("EQ02_HTTP_ENV="+json.dumps(dict(
        sha=os.environ.get("GITHUB_SHA","unknown"), logical_cpus=os.cpu_count(),
        kernel=os.uname().release, image=os.environ.get("ImageVersion","unknown"),
        devices=[4,16,32], rounds=3, seconds=120, cadence_seconds=10,
        events_per_batch=10, inventory_ticks=[0,6], transport="fresh curl TLS1.3 HTTP/2",
        mixed_wss=mixed, note="synthetic pending fixtures; real activation; not Rust/SQLite load"),
        separators=(",",":")),flush=True)
    previous = 0
    for n in (4,16,32):
        selected = identities[:n]
        with ExitStack() as stack, ThreadPoolExecutor(max_workers=n) as pool:
            activation = list(pool.map(activate, identities[previous:n]))
            report("activate",n,0,activation)
            previous = n
            require(sql("SELECT count(*) FROM devices d JOIN device_groups g ON g.id=d.group_id "
                        "JOIN device_credentials c ON c.device_id=d.id "
                        "WHERE g.name IN ('synthetic-eq02-http-load','synthetic-eq02-http-load-b') "
                        "AND d.enrollment_state='active' "
                        "AND c.status='active';") == str(n), "eq02_exact_activation_count")
            if n == 4:
                # Independently trusted leaf, wrong device: reject before
                # telemetry, then compare the exact target's empty ledger.
                wrong = heartbeat(selected[1], new_id())
                post(selected[0],"heartbeats",wrong,expected=403,path_id=selected[1]["id"])
                durable(selected[1])
            pages, rejected = [], []
            if mixed:
                pages,rejected = eq02_mixed_browser(stack,root,password,
                    [d["id"] for d in selected],[d["id"] for d in identities])
            for round_no in range(1,4):
                # One warm-up of each operation per sender, outside the window.
                list(pool.map(lambda d: pulse(d, True), selected))
                before_db, before_proc = database_sample(), proc_sample()
                stop = threading.Event()
                observations = []
                def monitor():
                    while not stop.is_set():
                        observations.append((proc_sample(),database_sample()))
                        stop.wait(2)
                measured = {"heartbeat":[], "append10":[], "inventory":[]}
                web_samples = {"list":[], "detail":[], "overview":[]}
                hint_count = 0
                hint_ms, authoritative_ms = [], []
                start = time.monotonic()
                with ThreadPoolExecutor(max_workers=1) as observer:
                    future = observer.submit(monitor)
                    try:
                        for tick in range(12):
                            time.sleep(max(0,start+tick*10-time.monotonic()))
                            before_hints = [p.evaluate("()=>window.__eq02.before()") for p,_,_ in pages]
                            for result in pool.map(lambda d: pulse(d,tick in (0,6)),selected):
                                for operation, elapsed in result:
                                    measured[operation].append(elapsed)
                            for (page,scope,count),before in zip(pages,before_hints):
                                expected = eq02_mixed_projection(sql,scope)
                                require(set(expected)==set(scope),"eq02_mixed_exact_scope_db")
                                result = page.evaluate(
                                    "arg=>window.__eq02.after(arg.before,arg.expected)",
                                    dict(before=before,expected=expected))
                                require(len(result["reads"])==count and len(result["hints"])==count
                                        and all(v>0 for v in result["hints"]) and not rejected,
                                        "eq02_mixed_committed_hint_and_rest")
                                hint_count += sum(result["hints"])
                                observed_hints = result["hint_ms"]
                                observed_read = result["authoritative_ms"]
                                require(len(observed_hints)==count and
                                        all(math.isfinite(v) and 0<=v<=observed_read
                                            for v in observed_hints) and
                                        math.isfinite(observed_read) and observed_read>=0,
                                        "eq02_mixed_hint_timing")
                                hint_ms.extend(observed_hints)
                                authoritative_ms.append(observed_read)
                                for item in result["reads"]:
                                    require(set(item)==set(web_samples),"eq02_mixed_rest_exact_shape")
                                    for name,value in item.items():
                                        require(name in web_samples and math.isfinite(value) and value>=0,
                                                "eq02_mixed_rest_sample")
                                        web_samples[name].append(value)
                            require(time.monotonic() <= start+(tick+1)*10,
                                    "eq02_cadence_overrun_no_unbounded_queue")
                        time.sleep(max(0,start+120-time.monotonic()))
                    except Exception:
                        print(f"EQ02_HTTP_FAILED devices={n} round={round_no} "
                              f"heartbeat_ack={len(measured['heartbeat'])} "
                              f"event_ack={len(measured['append10'])} "
                              f"inventory_ack={len(measured['inventory'])}",flush=True)
                        raise
                    finally:
                        stop.set()
                        future.result(timeout=15)
                elapsed = time.monotonic()-start
                after_proc, after_db = proc_sample(), database_sample()
                require(bool(observations) and len(measured["heartbeat"]) == 12*n and
                        len(measured["append10"]) == 12*n and
                        len(measured["inventory"]) == 2*n, "eq02_exact_window_count")
                for label, samples in measured.items():
                    report(label,n,round_no,samples)
                if mixed:
                    expected_count = 12*(n//4)
                    require(all(len(v)==expected_count for v in web_samples.values())
                            and len(hint_ms)==expected_count
                            and len(authoritative_ms)==12*len(pages)
                            and hint_count>=expected_count and not rejected,"eq02_mixed_exact_window")
                    for operation,values in web_samples.items():
                        ordered=sorted(values)
                        print("EQ02_WEB_LATENCY="+json.dumps(dict(devices=n,round=round_no,
                              operation=operation,samples=len(ordered),errors=0,
                              **{f"p{p}_ms":round(ordered[math.ceil(p/100*len(ordered))-1],3)
                                 for p in (50,95,99)}),separators=(",",":")),flush=True)
                    for phase,values in (("tick_baseline_to_first_committed_hint",hint_ms),
                                         ("tick_baseline_to_actor_authoritative_read",authoritative_ms)):
                        ordered=sorted(values)
                        print("EQ02_WSS_TIMING="+json.dumps(dict(devices=n,round=round_no,
                              phase=phase,samples=len(ordered),
                              **{f"p{p}_ms":round(ordered[math.ceil(p/100*len(ordered))-1],3)
                                 for p in (50,95,99)}),separators=(",",":")),flush=True)
                    for actor,(page,scope,_) in enumerate(pages,1):
                        expected=eq02_mixed_projection(sql,scope)
                        reconnect=page.evaluate("expected=>window.__eq02.reconnect(expected)",expected)
                        require(reconnect["close_code"]==1000 and not rejected,"eq02_mixed_reconnect")
                        print("EQ02_WSS_RECONNECT="+json.dumps(dict(devices=n,round=round_no,
                              actor=actor,ready_ms=reconnect["ready_ms"],
                              accepted_ms=reconnect["accepted_ms"],reconnect_ms=reconnect["reconnect_ms"],
                              close_code=reconnect["close_code"]),separators=(",",":")),flush=True)
                    print("EQ02_WSS_WINDOW="+json.dumps(dict(devices=n,round=round_no,
                          connections=n//4,committed_hints=hint_count,exact_rest=True),
                          separators=(",",":")),flush=True)
                # Explicit replay after the measured window (not an automatic retry).
                replay = list(pool.map(lambda d: event_ack(d,d["last"]), selected))
                report("replay10",n,round_no,replay)
                for d in selected:
                    durable(d)
                print("EQ02_HTTP_RESOURCES="+json.dumps(dict(
                    devices=n,round=round_no,window_seconds=round(elapsed,3),
                    accepted_http_per_second=round(26*n/elapsed,3),
                    server_cpu_one_core_percent=round(
                        (after_proc[0]-before_proc[0])/os.sysconf("SC_CLK_TCK")/elapsed*100,3),
                    server_rss_peak_kib=max([before_proc[1],after_proc[1]]+[v[0][1] for v in observations]),
                    server_pss_peak_kib=max([before_proc[2],after_proc[2]]+[v[0][2] for v in observations]),
                    pg_sampled_sessions_peak=max(v[1]["sessions"] for v in observations),
                    pg_sampled_active_peak=max(v[1]["active"] for v in observations),
                    pg_sampled_lock_waiters_peak=max(v[1]["locks"] for v in observations),
                    sample_count=len(observations),
                    selected_relation_delta_bytes=after_db["bytes"]-before_db["bytes"],
                    database_wal_delta_bytes=after_db["wal"]-before_db["wal"],
                    database_blocks_read_delta=after_db["blocks_read"]-before_db["blocks_read"],
                    database_blocks_hit_delta=after_db["blocks_hit"]-before_db["blocks_hit"],
                    exact_membership=True),separators=(",",":")),flush=True)
            for page,_,count in pages:
                require(page.evaluate("()=>window.__eq02.finish()")==[1000]*count
                        and not rejected,"eq02_mixed_socket_cleanup")
                page.get_by_role("button",name="登出并清除数据").click()
                page.locator("main[data-candidate-status='signed_out']").wait_for(timeout=30000)
                denied=page.evaluate("""async ()=>{
                  const r=await fetch('/api/v1/devices?limit=50',{
                    credentials:'same-origin',mode:'same-origin',cache:'no-store',
                    redirect:'error',signal:AbortSignal.timeout(4000)});
                  return {status:r.status,noStore:/no-store/i.test(r.headers.get('cache-control')||'')};
                }""")
                require(denied==dict(status=401,noStore=True) and not rejected,
                        "eq02_mixed_logout_server_denied")
            if mixed:
                print(f"EQ02_WSS_CLEANUP devices={n} close1000={n//4} logout401={len(pages)}",
                      flush=True)
    require(sum(len(d["events"]) for d in identities) == 20280 and
            sum(len(d["heartbeats"]) for d in identities) == 2028 and
            sum(d["revision"] for d in identities) == 468, "eq02_final_exact_totals")
    print("EQ02_HTTP_COMPLETE activation=32 windows=9 stable_seconds=1080 "
          "heartbeats=2028 events=20280 inventory_revisions=468 replayed_events=1560 "
          "exact_membership=PASS; "+("Web/WSS windows=9; Rust queue NOT RUN" if mixed
          else "Web/WSS/Rust queue NOT RUN"),flush=True)


def main():
    required = [
        "LANVERIQ_SYNTHETIC_CADDY_BRIDGE",
        "LANVERIQ_SYNTHETIC_LINUX_CSR",
        "LANVERIQ_SYNTHETIC_AGENT_BUSINESS_LOOP",
        "LANVERIQ_SYNTHETIC_CONSOLE_SESSION",
        "LANVERIQ_SYNTHETIC_CHAIN_READ",
        "LANVERIQ_SYNTHETIC_CHAIN_UI",
        "LANVERIQ_SYNTHETIC_BROWSER_PROBE",
        "LANVERIQ_SYNTHETIC_NEXTJS_PROBE",
    ]
    require(os.environ.get("GITHUB_ACTIONS") == "true" and
            os.environ.get("RUNNER_OS") == "Linux" and
            all(os.environ.get(key) == "1" for key in required) and
            os.environ.get("LANVERIQ_SYNTHETIC_AUTH_UI_PROBE") == "0" and
            os.environ.get("LANVERIQ_SYNTHETIC_MULTI_ADMIN_PROBE") == "0",
            "disposable_scope")
    home = os.environ.get("HOME", "")
    require(home and os.path.isdir(os.path.join(home, ".pki/nssdb")),
            "private_chromium_nss_trust_missing")
    inventory_mode = os.environ.get("LANVERIQ_SYNTHETIC_INVENTORY_CHAIN", "0")
    require(inventory_mode in ("0", "1"), "inventory_mode_is_bounded")
    sample_mode = os.environ.get("LANVERIQ_SYNTHETIC_LINUX_READONLY_SAMPLE", "0")
    require(sample_mode in ("0", "1") and
            (sample_mode == "0" or inventory_mode == "1"),
            "real_linux_inventory_sample_requires_explicit_chain")
    pf03_assets = os.environ.get("LANVERIQ_SYNTHETIC_PF03_ASSET_FIELDS", "0")
    require(pf03_assets in ("0", "1") and
            (pf03_assets == "0" or
             (sample_mode == "1" and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted")),
            "pf03_hosted_fixed_asset_scope")
    inventory_source = None
    recovered_source = None
    recovery_snapshot_id = None
    expected_inventory_revision = 1
    if inventory_mode == "1":
        inventory_path = Path(os.environ.get(
            "LANVERIQ_SYNTHETIC_INVENTORY_BODY_FILE", ""))
        require(inventory_path.is_absolute() and
                str(inventory_path).startswith("/tmp/") and
                inventory_path.name == "synthetic-inventory-request.json" and
                inventory_path.is_file(), "private_rust_inventory_wire_source")
        inventory_source = json.loads(inventory_path.read_text(encoding="utf-8"))
        require(inventory_source.get("device_id") == DEVICE and
                inventory_source.get("inventory_revision") == 1 and
                inventory_source.get("interfaces") == [] and
                inventory_source.get("volumes") == [],
                "bound_rust_inventory_wire_source")
        if sample_mode == "1":
            # A different, exact SQLite-origin wire request is delivered
            # AFTER actual Caddy disconnection and transport recovery.
            recovered_path = Path(os.environ.get(
                "LANVERIQ_SYNTHETIC_INVENTORY_RECOVERED_BODY_FILE", ""))
            require(recovered_path.is_absolute() and
                    str(recovered_path).startswith("/tmp/") and
                    recovered_path.name == "synthetic-inventory-recovered.json" and
                    recovered_path.is_file(),
                    "private_recovered_rust_inventory_wire_source")
            recovered_source = json.loads(recovered_path.read_text(encoding="utf-8"))
            require(recovered_source.get("device_id") == DEVICE and
                    recovered_source.get("inventory_revision") == 2 and
                    recovered_source.get("schema_version") == 1,
                    "bound_recovered_rust_inventory_wire_source")
            if pf03_assets == "1":
                require([nic["key"] for nic in recovered_source["interfaces"]] ==
                        ["pf03-nic-a", "pf03-nic-b"] and
                        [nic["name"] for nic in recovered_source["interfaces"]] ==
                        ["SyntheticEth0", "SyntheticVirtual1"] and
                        recovered_source["volumes"] == [
                            {"key":"pf03-root","mount_point":"/","filesystem":"ext4",
                             "total_bytes":500000000000,"free_bytes":0,"is_system":True}],
                        "pf03_fixed_synthetic_child_source")
            else:
                require(recovered_source.get("interfaces") == [] and
                        recovered_source.get("volumes") == [],
                        "bound_recovered_minimal_inventory_source")
            try:
                recovery_snapshot_id = str(uuid.UUID(recovered_source["snapshot_id"]))
            except (ValueError, KeyError, TypeError, AttributeError):
                raise BrowserGateFailure("valid_recovered_snapshot_uuid") from None
            require(recovery_snapshot_id != inventory_source.get("snapshot_id"),
                    "recovered_inventory_has_new_snapshot")
            # The actual host OS/CPU/RAM must still match revision one.
            # Optional NIC/volume children are fixed synthetic literals independently
            # verified by the shell gate; no host NIC, disk or user data is read.
            for key in ("os",):
                require(recovered_source.get(key) == inventory_source.get(key),
                        "recovered_os_source_matches_original_linux_host")
            for key in ("cpu", "memory"):
                require(recovered_source.get("hardware", {}).get(key) ==
                        inventory_source.get("hardware", {}).get(key),
                        "recovered_hardware_source_matches_original_linux_host")
            expected_inventory_revision = 2
    container = os.environ.get("LANVERIQ_SYNTHETIC_CHAIN_DB_CID", "")
    require(bool(re.fullmatch(r"[0-9a-f]{12,64}", container)), "ephemeral_database_id")
    # Password is transferred by a private inherited FD. Never argv/env/log.
    with os.fdopen(3, "r", encoding="utf-8") as secret:
        password = secret.readline().rstrip("\r\n")
    require(bool(re.fullmatch(r"[0-9a-f]{48}", password)), "one_time_password")

    # Prove a real Rust request was committed before the browser reads the DB.
    # The source-side Rust/ACK and revocation probes run before this function.
    # Two legacy synthetic requests, one reviewed ACK, and (inventory mode)
    # one Plan A ACK from the actual device-bound empty inventory outbox.
    # Require exact counts; duplicates and rejection must add none.
    heartbeat_count = 4 if inventory_mode == "1" else 3
    if os.environ.get("LANVERIQ_SYNTHETIC_PF05_WSS") == "1":
        # The early mTLS probe accepts one DOM-observed commit and the
        # fixed benchmark workload. Each cell proves exact ID membership
        # and ledger delta before the credential expiry/revocation checks.
        # No replay or rejected request may add a row.
        heartbeat_count += 1 + HEARTBEAT_HTTP_RECEIPTS
    pressure = None
    if os.environ.get("LANVERIQ_SYNTHETIC_PF02_RUNTIME") == "1":
        require(inventory_mode == "1", "pf02_inventory_source_mode")
        heartbeat_count += 5
    eq01_mode = os.environ.get("LANVERIQ_SYNTHETIC_EQ01_ACTIVE", "0")
    require(eq01_mode in ("0", "1"), "eq01_mode_bounded")
    if eq01_mode == "1":
        require(os.environ.get("LANVERIQ_SYNTHETIC_PF02_RUNTIME") == "1" and
                pf03_assets == "1" and
                os.environ.get("LANVERIQ_SYNTHETIC_PF08_METRICS") == "1" and
                os.environ.get("GITHUB_REF") == "refs/heads/main" and
                os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted",
                "eq01_exact_hosted_fixture")
        heartbeat_count += 33
    eq01_queue_mode = os.environ.get("LANVERIQ_SYNTHETIC_EQ01_QUEUE", "0")
    require(eq01_queue_mode in ("0", "1"), "eq01_queue_mode_bounded")
    if eq01_queue_mode == "1":
        require(os.environ.get("LANVERIQ_SYNTHETIC_PF02_RUNTIME") == "1" and
                pf03_assets == "1" and
                os.environ.get("LANVERIQ_SYNTHETIC_PF08_METRICS") == "1" and
                os.environ.get("GITHUB_REF") == "refs/heads/main" and
                os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted",
                "eq01_inflight_exact_hosted_fixture")
        heartbeat_count += 1
    if os.environ.get("LANVERIQ_SYNTHETIC_PF02_RUNTIME") == "1" and pf03_assets == "1":
        heartbeat_count += 1
        pressure_file = inventory_path.parent / "pf04-pressure.json"
        require(pressure_file.is_file() and not pressure_file.is_symlink() and
                pressure_file.stat().st_size <= 4096, "pf04_bounded_pressure_wire")
        pressure = json.loads(pressure_file.read_text(encoding="utf-8"))
        require(pressure.get("device_id") == DEVICE and
                pressure.get("queue_count") == 2048 and
                type(pressure.get("queue_bytes")) is int and
                0 < pressure["queue_bytes"] <= 16 * 1024 * 1024 and
                pressure.get("integrity_degraded") is True and
                pressure.get("dropped_count") == 0 and
                pressure.get("collection_errors") == ["queue_full"] and
                pressure.get("status") == "degraded", "pf04_source_queue_semantics")
        try:
            request_id = str(uuid.UUID(pressure["request_id"]))
        except (ValueError, KeyError, TypeError, AttributeError):
            raise BrowserGateFailure("pf04_pressure_request_uuid") from None
    heartbeat_status = "running" if inventory_mode == "1" and pressure is None else "degraded"
    heartbeat_integrity = "FALSE" if heartbeat_status == "running" else "TRUE"
    sql = ("SELECT count(*) FROM device_heartbeat_latest h "
           "JOIN devices d ON d.id=h.device_id "
           f"WHERE d.id='{DEVICE}' AND d.enrollment_state='active' "
           f"AND h.agent_status='{heartbeat_status}' AND h.policy_version=2 "
           f"AND h.integrity_degraded IS {heartbeat_integrity} AND h.received_at IS NOT NULL "
           "AND d.last_seen_at IS NOT NULL "
           "AND (SELECT count(*) FROM device_heartbeat_request_ids r "
           f"WHERE r.device_id=d.id)={heartbeat_count}")
    check = subprocess.run(
        ["docker", "exec", container, "psql", "-U", "lanveriq", "-d", "lanveriq",
         "-XAtqc", sql],
        capture_output=True, text=True, timeout=15, check=False)
    require(check.returncode == 0 and check.stdout.strip() == "1",
            "rust_postgres_committed_identity")
    if pressure is not None:
        pressure_sql = (
            "SELECT count(*) FROM device_heartbeat_latest h "
            f"WHERE device_id='{DEVICE}' AND queue_count=2048 "
            f"AND queue_bytes={pressure['queue_bytes']} AND integrity_degraded "
            "AND dropped_count=0 AND collection_errors_json=CAST('[\"queue_full\"]' AS jsonb) "
            "AND EXISTS (SELECT 1 FROM device_heartbeat_request_ids r "
            f"WHERE r.device_id=h.device_id AND r.request_id='{request_id}')")
        check = subprocess.run(
            ["docker", "exec", container, "psql", "-U", "lanveriq", "-d", "lanveriq",
             "-XAtqc", pressure_sql], capture_output=True, text=True, timeout=15, check=False)
        require(check.returncode == 0 and check.stdout.strip() == "1",
                "pf04_exact_pressure_receipt")
    print("STAGE: fixed-source PG18 receipt confirmed", flush=True)
    if inventory_mode == "1":
        inventory_sql = (
            "SELECT count(*) FROM device_inventory_current "
            f"WHERE device_id='{DEVICE}' AND inventory_revision={expected_inventory_revision} "
            "AND snapshot_id IS NOT NULL AND received_at IS NOT NULL "
            "AND os_family='linux' AND os_name IS NOT NULL "
            "AND cpu_model IS NOT NULL AND memory_total_bytes > 0 "
            "AND (SELECT count(*) FROM device_inventory_current)=1"
            + (f" AND snapshot_id='{recovery_snapshot_id}'"
               if recovery_snapshot_id else "")) 
        inventory_check = subprocess.run(
            ["docker", "exec", container, "psql", "-U", "lanveriq",
             "-d", "lanveriq", "-XAtqc", inventory_sql],
            capture_output=True, text=True, timeout=15, check=False)
        require(inventory_check.returncode == 0 and
                inventory_check.stdout.strip() == "1",
                "rust_inventory_pg18_source_row")
        print("STAGE: exact Rust inventory PG18 source and latest revision verified", flush=True)
    if pf03_assets == "1":
        # Exact durable child values, not just the count or a mocked API body.
        child_check = subprocess.run(
            ["docker", "exec", container, "psql", "-U", "lanveriq", "-d", "lanveriq", "-XAtqc",
             "SELECT (SELECT count(*) FROM device_inventory_interfaces WHERE device_id='"
             + DEVICE + "' AND ((interface_key='pf03-nic-a' AND interface_name='SyntheticEth0'"
             " AND mac_address='02:00:00:00:00:03' AND link_state='up') OR"
             " (interface_key='pf03-nic-b' AND interface_name='SyntheticVirtual1'"
             " AND mac_address IS NULL AND is_virtual)))=2 AND"
             " (SELECT count(*) FROM device_inventory_interfaces WHERE device_id='" + DEVICE + "')=2 AND"
             " (SELECT count(*) FROM device_inventory_addresses WHERE device_id='" + DEVICE + "'"
             " AND interface_key='pf03-nic-a' AND ((host(ip)='192.0.2.31' AND prefix_length=24"
             " AND family='ipv4') OR (host(ip)='2001:db8::31' AND prefix_length=64 AND family='ipv6')))=2 AND"
             " (SELECT count(*) FROM device_inventory_addresses WHERE device_id='" + DEVICE + "')=2 AND"
             " (SELECT count(*) FROM device_inventory_volumes WHERE device_id='" + DEVICE + "'"
             " AND volume_key='pf03-root' AND mount_point='/' AND filesystem='ext4'"
             " AND total_bytes=500000000000 AND free_bytes=0 AND is_system)=1 AND"
             " (SELECT count(*) FROM device_inventory_volumes WHERE device_id='" + DEVICE + "')=1"],
            capture_output=True, text=True, timeout=15, check=True)
        require(child_check.stdout.strip() == "t", "pf03_exact_pg18_children")

    pf05 = os.environ.get("LANVERIQ_SYNTHETIC_PF05_WSS", "0")
    require(pf05 in ("0", "1") and (pf05 == "0" or
            os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"),
            "pf05_hosted_scope")
    realtime_allowed = False
    rejected = []
    api_responses = []
    with sync_playwright() as playwright:
        # Chromium's own resolver must stay on the same loopback-only Caddy
        # used by real curl. Without this it tries public DNS or a runner proxy
        # and can fail before the TLS and UI checks begin.
        chromium_args = [
            "--host-resolver-rules=MAP console.lanveriq.internal 127.0.0.1",
            "--no-proxy-server",
        ]
        browser = playwright.chromium.launch(headless=True, args=chromium_args)
        print("STAGE: Chromium launched with isolated NSS trust", flush=True)
        try:
            # Actual certificate validation; no certificate bypass and no
            # browser proxy, downloads or installed desktop Agent.
            context = browser.new_context(
                ignore_https_errors=False, accept_downloads=False,
                service_workers="block")
            page = context.new_page()

            # Block external origins ONLY. Never intercept/rewrite a trusted
            # first-party request: Chromium owns Origin and Sec-Fetch-* on the
            # wire, and Spring's actual request guard must see those headers.
            outside_console = re.compile(
                r"^(?!https://console\.lanveriq\.internal(?::443)?(?:/(?!/)|$)[^#]*$).+"
            )
            def deny_external(route):
                rejected.append("outbound_origin")
                route.abort()

            context.route(outside_console, deny_external)
            page.on("websocket", lambda ws: rejected.append("websocket")
                    if not realtime_allowed or ws.url != "wss://console.lanveriq.internal/ws"
                    else None)
            page.on("response", lambda response: api_responses.append(
                (response.url, response.status)) if
                "/api/v1/devices" in response.url else None)
            initial = page.goto(ORIGIN + "/synthetic-rust-chain",
                                wait_until="domcontentloaded", timeout=30000)
            require(initial is not None and initial.status == 200, "real_nextjs_tls_page")
            require(page.get_by_role(
                "heading", name="只读管理控制台候选").count() == 1,
                "shared_console_component")
            require(page.locator("main[data-candidate-status='signed_out']").count() == 1,
                    "initial_no_session")
            require(page.locator(".device-table tbody tr").count() == 0,
                    "no_prelogin_device")
            print("STAGE: real Next.js anonymous view verified", flush=True)
            page.locator("#candidate-username").fill("synthetic-owner")
            page.locator("#candidate-password").fill(password)
            page.get_by_role("button", name="安全登录并获取授权设备").click()
            page.locator("main[data-candidate-status='ready']").wait_for(timeout=30000)
            print("STAGE: Spring session and React authorized render ready", flush=True)

            # Network facts come from real Spring JSON, and DOM identity must
            # exactly match the same source UUID and server scoped total.
            snapshot = page.evaluate("""async () => {
              const one = async path => {
                const response = await fetch(path, {
                  credentials: 'same-origin', cache: 'no-store',
                  redirect: 'error', mode: 'same-origin'
                });
                const cache = response.headers.get('cache-control') || '';
                const body = response.status === 200 ? await response.json() : null;
                return {status: response.status, cache, body};
              };
              return {
                list: await one('/api/v1/devices?limit=50'),
                detail: await one('/api/v1/devices/00000000-0000-7000-8000-000000000001'),
                other: await one('/api/v1/devices/00000000-0000-7000-8000-000000000099'),
                overview: await one('/api/v1/monitoring/overview')
              };
            }""")
            for key in ("list", "detail", "overview"):
                require(snapshot[key]["status"] == 200 and
                        "no-store" in snapshot[key]["cache"].lower(),
                        key + "_authorized_no_store")
            rows = snapshot["list"]["body"].get("items")
            require(isinstance(rows, list) and len(rows) == 1 and
                    rows[0].get("device_id") == DEVICE and
                    rows[0].get("label") == "RustToConsoleSynthetic" and
                    rows[0].get("heartbeat_received_at") and
                    rows[0].get("last_seen_at"), "auth_list_matches_rust_pg")
            require(snapshot["list"]["body"].get("next_cursor") is None,
                    "auth_list_excludes_other_groups")
            require(snapshot["detail"]["body"].get("device_id") == DEVICE,
                    "authorized_detail_matches_rust_pg")
            require(snapshot["other"]["status"] == 404, "cross_group_detail_denied")
            require(snapshot["overview"]["body"].get("total") == 1,
                    "overview_server_scope_count")
            if pressure is not None:
                for row in (rows[0], snapshot["detail"]["body"]):
                    require(row.get("queue_count") == pressure["queue_count"] and
                            row.get("queue_bytes") == pressure["queue_bytes"] and
                            row.get("data_gap_status") == "reported_risk",
                            "pf04_scoped_projection_matches_pressure")
                require(page.locator(".device-table tbody").get_by_text(
                    "已报告缺口风险", exact=True).count() == 1,
                    "pf04_visible_risk_dom")
                print("PASS: PF-04 same Rust SQLite pressure -> exact PG18 receipt -> scoped JSON and native Chromium risk DOM", flush=True)
            if inventory_mode == "1":
                require(inventory_source is not None, "missing_rust_inventory_source")
                source_os = inventory_source["os"]["name"]
                source_version = inventory_source["os"].get("version")
                source_cpu = inventory_source["hardware"]["cpu"]["model"]
                source_memory = inventory_source["hardware"]["memory"]["total_bytes"]
                require(rows[0].get("os_family") == "linux" and
                        rows[0].get("os_name") == source_os and
                        rows[0].get("os_version") == source_version and
                        rows[0].get("cpu_model") == source_cpu and
                        rows[0].get("memory_total_bytes") == source_memory and
                        bool(rows[0].get("inventory_received_at")),
                        "spring_inventory_projection_matches_rust_pg")
                detail = snapshot["detail"]["body"]
                require(detail.get("os_name") == source_os and
                        detail.get("os_version") == source_version and
                        detail.get("cpu_model") == source_cpu and
                        detail.get("memory_total_bytes") == source_memory,
                        "spring_scoped_inventory_detail_consistency")
            if pf03_assets == "1":
                # Real browser session, one exact scoped disposable actor/group.
                asset = snapshot["detail"]["body"].get("inventory")
                require(isinstance(asset, dict) and asset.get("source") == "agent_reported" and
                        asset.get("revision") == "2" and asset.get("observed_at") and
                        asset.get("received_at") and asset.get("operational") is None and
                        asset.get("manufacturer_state") == "unsupported" and
                        asset.get("desktop_state") == "permission_denied" and
                        "inventory" not in rows[0],
                        "pf03_default_denied_operational_detail_and_provenance")
                metric_mode = os.environ.get("LANVERIQ_SYNTHETIC_PF08_METRICS", "0")
                require(metric_mode in ("0", "1"), "pf08_metric_mode_bounded")
                if metric_mode == "1":
                    require(pf05 == "1" and
                            os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted" and
                            "host_metrics" not in rows[0] and
                            snapshot["detail"]["body"].get("host_metrics") is None,
                            "pf08_metrics_default_category_denial")
                def verify_metric_dom(expected):
                    # Use the actual existing monitoring route in a second
                    # tab of this SAME authenticated browser context. No mock
                    # responses, extra credentials, new grant or session.
                    metric_page = context.new_page()
                    metric_sockets = []
                    try:
                        metric_page.on("websocket", lambda ws: metric_sockets.append(ws.url))
                        response = metric_page.goto(
                            ORIGIN + "/synthetic-console-route/monitoring",
                            wait_until="domcontentloaded", timeout=30000)
                        require(response is not None and response.status == 200,
                                "pf08_metric_real_monitoring_route")
                        metric_page.locator(
                            "[data-monitoring-feed='synchronized']").wait_for(timeout=30000)
                        require(metric_page.locator(
                            ".device-table tbody th[scope='row'] strong").all_text_contents()
                            == ["RustToConsoleSynthetic"], "pf08_metric_exact_dom_scope")
                        require(metric_page.get_by_role("region", name="主机运行指标").count() == 0,
                                "pf08_metric_no_list_disclosure")
                        metric_page.locator(".device-detail-link").first.click()
                        detail_region = metric_page.get_by_role("region", name="当前已授权设备详情")
                        detail_region.wait_for(timeout=30000)
                        detail_region.get_by_role("tab", name="健康", exact=True).click()
                        if expected is None:
                            detail_region.get_by_text(
                                "暂无授权主机运行指标", exact=True).wait_for(timeout=10000)
                            require(detail_region.get_by_role(
                                "region", name="主机运行指标").count() == 0,
                                "pf08_metric_no_denied_dom")
                        else:
                            summary = detail_region.get_by_role("region", name="主机运行指标")
                            summary.wait_for(timeout=10000)
                            # Compare labeled values, not an unrelated text
                            # match or static placeholder in the surrounding page.
                            for label, value in (
                                    ("CPU 使用率", "17%"),
                                    ("已使用内存", "4,096 B"),
                                    ("运行时长", "0 秒"),
                                    ("系统卷剩余空间", "0 B"),
                                    ("指标采样时间（UTC）", expected["sampled_at"]),
                                    ("服务器指标接收时间（UTC）", expected["received_at"])):
                                field = summary.locator("div.detail-summary-item").filter(
                                    has=metric_page.get_by_text(label, exact=True))
                                require(field.count() == 1 and
                                        field.locator("dd").inner_text() == value,
                                        "pf08_metric_exact_labeled_dom")
                            require(summary.get_by_text(re.compile(
                                r"^(查询时为近期样本|样本已过期，仅供历史参考) · Agent 报告，非实时探测$"
                            )).count() == 1, "pf08_metric_honest_freshness_dom")
                        require(metric_sockets and all(
                            url == "wss://console.lanveriq.internal/ws"
                            for url in metric_sockets), "pf08_metric_same_origin_socket")
                    finally:
                        metric_page.close()
                if metric_mode == "1":
                    verify_metric_dom(None)
                def grant_sql(sql, operation):
                    # Fixed stage labels only; never print SQL or values.
                    result = subprocess.run(
                        ["docker", "exec", container, "psql", "-U", "lanveriq",
                         "-d", "lanveriq", "-XAtq", "-v", "ON_ERROR_STOP=1", "-c", sql],
                        capture_output=True, text=True, timeout=15, check=False)
                    require(result.returncode == 0 and result.stdout.strip() == "1",
                            "pf03_exact_disposable_grant_" + operation)
                actor_scope = (
                    " FROM users u JOIN user_role_scopes s ON s.user_id=u.id"
                    " JOIN roles r ON r.id=s.role_id JOIN devices d ON d.group_id=s.device_group_id"
                    " WHERE u.normalized_login='synthetic-owner' AND u.disabled_at IS NULL"
                    " AND r.code='it_operator' AND d.id='" + DEVICE + "'"
                    " AND d.device_label='RustToConsoleSynthetic'")
                def read_detail():
                    response = page.evaluate("""async path => {
                      const r = await fetch(path, {credentials:'same-origin', cache:'no-store',
                        redirect:'error', mode:'same-origin'});
                      return {status:r.status, cache:r.headers.get('cache-control') || '',
                        body:r.status === 200 ? await r.json() : null};
                    }""", "/api/v1/devices/" + DEVICE)
                    require(response["status"] == 200 and "no-store" in response["cache"].lower(),
                            "pf03_live_asset_no_store")
                    return response["body"]
                def read_asset():
                    return read_detail()["inventory"]
                grant_sql("WITH inserted AS (INSERT INTO user_data_grants"
                          "(user_id,device_group_id,classification,granted_by)"
                          " SELECT u.id,s.device_group_id,'internal_operational',u.id" + actor_scope +
                          " RETURNING user_id) SELECT count(*) FROM inserted", "insert")
                try:
                    visible = read_asset()
                    if metric_mode == "1":
                        metric = read_detail().get("host_metrics")
                        require(isinstance(metric, dict) and metric.get("source") == "agent_reported" and
                                metric.get("cpu_usage_percent") == 17 and
                                metric.get("memory_used_bytes") == "4096" and
                                metric.get("uptime_seconds") == "0" and
                                metric.get("system_volume_free_bytes") == "0" and
                                metric.get("sampled_at") and metric.get("received_at") and
                                metric.get("freshness") in ("fresh", "stale"),
                                "pf08_exact_authorized_metric")
                        verify_metric_dom(metric)
                    operational = visible.get("operational")
                    require(visible.get("revision") == asset["revision"] and
                            visible.get("observed_at") == asset["observed_at"] and
                            visible.get("received_at") == asset["received_at"] and
                            isinstance(operational, dict) and
                            operational.get("volume_state") == "available" and
                            operational.get("network_state") == "available" and
                            operational.get("volumes") == [
                                {"key":"pf03-root","mount_point":"/","filesystem":"ext4",
                                 "total_bytes":"500000000000","free_bytes":"0","is_system":True}] and
                            operational.get("interfaces") == [
                                {"key":"pf03-nic-a","name":"SyntheticEth0","kind":"ethernet",
                                 "link_state":"up","is_virtual":False,"address_count":2},
                                {"key":"pf03-nic-b","name":"SyntheticVirtual1","kind":None,
                                 "link_state":None,"is_virtual":True,"address_count":0}] and
                            "mac_address" not in json.dumps(operational) and
                            "192.0.2.31" not in json.dumps(operational) and
                            "2001:db8::31" not in json.dumps(operational),
                            "pf03_authorized_children_exact_no_raw_network")
                    grant_sql("WITH revoked AS (UPDATE user_data_grants g"
                              " SET revoked_at=clock_timestamp() WHERE g.classification='internal_operational'"
                              " AND (g.user_id,g.device_group_id) IN (SELECT u.id,s.device_group_id" +
                              actor_scope + ") AND g.revoked_at IS NULL RETURNING g.user_id)"
                              " SELECT count(*) FROM revoked", "revoke")
                    require(read_asset().get("operational") is None,
                            "pf03_revoked_grant_same_session_denied")
                    if metric_mode == "1":
                        require(read_detail().get("host_metrics") is None,
                                "pf08_revoked_metric_category_denied")
                        verify_metric_dom(None)
                        print("PASS: PF-08 actual fixed metric scoped HTTPS and labeled Chromium DOM; "
                              "default denial, grant and same-session reopened detail after withdrawal.", flush=True)
                finally:
                    grant_sql("WITH removed AS (DELETE FROM user_data_grants g"
                              " WHERE g.classification='internal_operational'"
                              " AND (g.user_id,g.device_group_id) IN (SELECT u.id,s.device_group_id" +
                              actor_scope + ") RETURNING g.user_id) SELECT count(*) FROM removed", "cleanup")
                print("PASS: PF-03 real Rust child rows, same-revision authorized HTTPS summary, "
                      "same-session category revocation and fixed synthetic grant cleanup.", flush=True)
            require(page.locator("main").get_attribute("data-candidate-principal") ==
                    "synthetic-owner", "real_session_principal")
            require(page.locator(".device-table tbody tr").count() == 1,
                    "one_rust_dom_row")
            require(page.locator(".device-table tbody th[scope='row'] strong")
                    .all_text_contents() == ["RustToConsoleSynthetic"],
                    "rust_db_label_matches_next_dom")
            require(page.get_by_test_id("candidate-metric-已授权设备总数")
                    .text_content() == "1", "rust_overview_matches_next_dom")
            if inventory_mode == "1":
                details = page.locator(
                    ".device-table tbody th[scope='row'] small").all_text_contents()
                expected_ram = page.evaluate(
                    """n => (n / 1000000000).toLocaleString('zh-CN',
                      {maximumFractionDigits: 1}) + ' GB'""", source_memory)
                require(len(details) == 2 and
                        details[0] == (source_os + (' ' + source_version if source_version else '')) and
                        source_cpu in details[1] and
                        expected_ram in details[1],
                        "rust_inventory_os_cpu_memory_visible_in_nextjs_dom")
            require(any(url.endswith("/api/v1/devices?limit=50") and status == 200
                        for url, status in api_responses),
                    "actual_chromium_scoped_http_read")
            require(not rejected, "no_external_network_or_websocket")
            print("STAGE: PG18/Spring JSON matches Next.js DOM", flush=True)
            if sample_mode == "1":
                # Confirm the product-shaped UI refresh is a real, explicit
                # HTTP read of the UPDATED PG18 inventory (no hidden polling).
                with page.expect_response(
                    lambda response:
                        response.url.endswith("/api/v1/devices?limit=50")
                        and response.status == 200,
                    timeout=30000,
                ):
                    page.get_by_role("button", name="手动刷新").click()
                page.locator("main[data-candidate-status='ready']").wait_for(
                    timeout=30000)
                require(page.locator(".device-table tbody tr").count() == 1 and
                        page.locator(".device-table tbody th[scope='row'] strong")
                        .all_text_contents() == ["RustToConsoleSynthetic"] and
                        page.get_by_test_id("candidate-metric-已授权设备总数")
                        .text_content() == "1",
                        "manual_refresh_keeps_only_latest_scoped_rust_device")
                require(not rejected, "no_external_after_manual_refresh")
                print("STAGE: actual operator-triggered Next.js refresh reread PG18",
                      flush=True)

            if os.environ.get("LANVERIQ_SYNTHETIC_PF02_RUNTIME") == "1":
                require(os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted",
                        "pf02_hosted_time_state_scope")
                # Actual server receive time, not client clock or SQL timestamp
                # mutation. Keep this exact scoped device/session, refresh only
                # on explicit operator action, and let the stopped Agent age.
                def receipt():
                    result = subprocess.run(
                        ["docker", "exec", container, "psql", "-U", "lanveriq",
                         "-d", "lanveriq", "-XAtqc",
                         "SELECT concat_ws('|', h.received_at::text, "
                         "d.last_seen_at::text, "
                         "(SELECT count(*) FROM device_heartbeat_request_ids r "
                         "WHERE r.device_id=d.id), "
                         "EXTRACT(EPOCH FROM clock_timestamp()-h.received_at)::bigint) "
                         "FROM device_heartbeat_latest h JOIN devices d ON d.id=h.device_id "
                         f"WHERE d.id='{DEVICE}'"],
                        capture_output=True, text=True, timeout=15, check=True)
                    fields = result.stdout.strip().split("|")
                    require(len(fields) == 4 and fields[0] and fields[1] and
                            fields[2] == str(heartbeat_count), "pf02_receipt_identity")
                    return tuple(fields[:3]), int(fields[3])

                original, initial_age = receipt()
                require(0 <= initial_age < 80, "pf02_online_observation_window")
                deadline = time.monotonic() + 330

                def wait_for_age(minimum, maximum):
                    while True:
                        current, age = receipt()
                        require(current == original, "pf02_stopped_receipt_unchanged")
                        require(age <= maximum, "pf02_state_window_missed")
                        if age >= minimum:
                            return
                        remaining = deadline - time.monotonic()
                        require(remaining > 0, "pf02_real_time_deadline")
                        time.sleep(min(max(1, minimum-age), 15, remaining))

                def verify_health(state, label):
                    with page.expect_response(
                        lambda response: response.url.endswith("/api/v1/devices?limit=50")
                        and response.status == 200, timeout=30000,
                    ):
                        page.get_by_role("button", name="手动刷新").click()
                    page.locator("main[data-candidate-status='ready']").wait_for(timeout=30000)
                    facts = page.evaluate("""async () => {
                      const get = async path => {
                        const r = await fetch(path, {credentials:'same-origin',
                          cache:'no-store',redirect:'error',mode:'same-origin'});
                        return {status:r.status, cache:r.headers.get('cache-control') || '',
                          body:r.status === 200 ? await r.json() : null};
                      };
                      return [await get('/api/v1/devices?limit=50'),
                        await get('/api/v1/devices/00000000-0000-7000-8000-000000000001'),
                        await get('/api/v1/monitoring/overview')];
                    }""")
                    require(all(fact["status"] == 200 and
                                "no-store" in fact["cache"].lower() for fact in facts),
                            "pf02_health_authorized_no_store")
                    items = facts[0]["body"]["items"]
                    detail = facts[1]["body"]
                    overview = facts[2]["body"]
                    require(len(items) == 1 and items[0]["device_id"] == DEVICE and
                            detail["device_id"] == DEVICE and
                            items[0]["connectivity_status"] == detail["connectivity_status"] == state and
                            items[0]["heartbeat_received_at"] == rows[0]["heartbeat_received_at"] and
                            detail["heartbeat_received_at"] == rows[0]["heartbeat_received_at"],
                            "pf02_health_same_device_and_receipt")
                    require(overview["total"] == 1 and
                            all(overview[key] == int(key == state) for key in
                                ("online", "stale", "offline", "revoked", "pending", "retired")),
                            "pf02_health_exact_scoped_counters")
                    page.locator(f".device-table tbody .health-pill.health-{state}").wait_for(timeout=5000)
                    require(page.locator(".device-table tbody .health-pill").all_text_contents() == [label],
                            "pf02_health_visible_label")
                    require(page.get_by_test_id("candidate-metric-在线设备").text_content() ==
                            str(int(state == "online")) and
                            page.get_by_test_id("candidate-metric-离线设备").text_content() ==
                            str(int(state == "offline")), "pf02_health_visible_counters")
                    require(receipt()[0] == original and not rejected,
                            "pf02_health_no_new_receipt_or_external_network")
                    print("PASS: PF-02 real server-time " + state +
                          " in scoped list/detail/overview and native browser DOM", flush=True)

                verify_health("online", "在线")
                wait_for_age(95, 280)
                verify_health("stale", "延迟")
                wait_for_age(305, 330)
                verify_health("offline", "离线")
                print("PASS: PF-02 stopped device naturally ages online -> stale -> offline; "
                      "same durable receipt and exact request count, no timestamp rewrite", flush=True)

            page.get_by_role("button", name="登出并清除数据").click()
            page.locator("main[data-candidate-status='signed_out']").wait_for(timeout=30000)
            require(page.locator(".device-table tbody tr").count() == 0,
                    "logout_must_erase_device_dom")
            denied = page.evaluate("""async () => {
              const r = await fetch('/api/v1/devices?limit=50', {
                credentials:'same-origin', cache:'no-store', mode:'same-origin'
              });
              return {status:r.status, cache:r.headers.get('cache-control') || ''};
            }""")
            require(denied["status"] == 401 and
                    "no-store" in denied["cache"].lower(),
                    "logged_out_browser_api_denied")
            require(not rejected, "no_external_after_logout")
            if pf05 == "1":
                realtime_allowed = True
                verify_pf05_realtime(page, password, container)
                verify_pf05_paginated_scope(page, password, container)
                require(not rejected, "pf05_no_external_network")
            context.close()
        finally:
            browser.close()

    print("PASS: same Rust request -> committed PG18 row -> Spring scoped API -> "
          "real TLS/Chromium/Next.js rendered exactly one device and scoped total; "
          "cross-group 404, logout clears DOM and API returns 401.")
    if inventory_mode == "1":
        if sample_mode == "1":
            print("PASS: independently corroborated Linux runner OS/CPU/RAM -> "
                  "SQLite pending revision 2 retained on Caddy outage -> restored "
                  "mTLS exact ACK -> PostgreSQL 18 current revision 2 -> "
                  "Spring scoped API -> operator-triggered Chromium Next.js refresh.")
        else:
            print("PASS: Rust SQLite outbox -> mTLS inventory POST/ACK -> PG18 current "
                  "snapshot -> authorized Spring projection -> Chromium Next.js "
                  "OS, CPU and memory DOM, without actual OS collection.")
    print("NOT PROVEN: normal production Next.js route, authorized Pop!_OS "
          "installation, real employees/devices, acquisition or release approval.")


if __name__ == "__main__":
    try:
        if len(sys.argv) == 3 and sys.argv[1] == "--pf05-commit":
            verify_pf05_committed_heartbeat(sys.argv[2])
        elif len(sys.argv) == 2 and sys.argv[1] == "--eq02-timing-selftest":
            eq02_timing_selftest()
        elif len(sys.argv) == 5 and sys.argv[1] == "--eq02-http":
            verify_eq02_http_load(*sys.argv[2:])
        elif len(sys.argv) == 6 and sys.argv[1] == "--eq02-queue":
            verify_eq02_http_load(*sys.argv[2:])
        else:
            require(len(sys.argv) == 1, "unexpected_browser_arguments")
            main()
    except BrowserGateFailure as exc:
        # require() failures have fixed, source-authored nonsecret gate names.
        # Never print raw browser exceptions, HTTP bodies or database values.
        print("FAIL: disposable Rust-to-Next.js gate: " + str(exc),
              file=sys.stderr)
        raise SystemExit(1) from None
    except Exception:
        # Deliberately no traceback: browser exception objects may contain
        # private cookies, synthetic passwords, headers and response bodies.
        print("FAIL: disposable Rust-to-Next.js Chromium runtime/trust exception",
              file=sys.stderr)
        raise SystemExit(1) from None
