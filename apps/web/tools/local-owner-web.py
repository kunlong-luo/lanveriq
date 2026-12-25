#!/usr/bin/env python3
"""Explicit local owner Web acceptance; never a deployment tool."""
import argparse
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import signal
import socket
import ssl
import subprocess
import sys
import time

HOST = "console.lanveriq.internal"
HEADER = "X-Lanveriq-Local-Probe-Edge"
DETAIL_PROBE = "/api/v1/devices/00000000-0000-7000-8000-000000000000"
PATHS = ("/login", "/devices", "/api/v1/auth/session",
         "/api/v1/auth/csrf", "/api/v1/devices", DETAIL_PROBE)
TLS = "/etc/caddy/tls/lanveriq"
UPSTREAM = f"""
            transport http {{
                tls
                tls_client_auth {TLS}/proxy.crt {TLS}/proxy.key
                tls_trust_pool file {TLS}/backend-ca.crt
                tls_server_name spring-backend.lanveriq.internal
                versions 1.1
            }}
            header_up Host {HOST}:443
            header_up -X-Forwarded-Client-Cert
            header_up -SSL-Client-Cert
            header_up -X-Lanveriq-Verified-Client-*
            header_up -{HEADER}
"""


DAILY_HMR = """
    @ownerHmr {
        path /_next/hmr
        method GET
        header Upgrade websocket
        header Origin https://console.lanveriq.internal
    }
    handle @ownerHmr {
        reverse_proxy http://127.0.0.1:3100 {
            header_up Host 127.0.0.1:3100
            header_up -X-Lanveriq-Local-Probe-Edge
        }
    }
"""


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def response_span(source):
    # Compare the actual directives, not formatting. Do not parse arbitrary
    # Caddy syntax or accept imports, extra directives, additional hosts,
    # new TLS options or a different response. Never echo the configuration.
    lines = source.splitlines(keepends=True)
    def matches(line, pattern):
        return re.fullmatch(r"[ \t]*" + pattern + r"(?:[ \t]+#[^\r\n]*)?[ \t]*",
                            line.rstrip("\r\n")) is not None

    sites = [i for i, line in enumerate(lines)
             if matches(line, r"(?:https://)?console\.lanveriq\.internal[ \t]+\{")]
    require(len(sites) == 1, "Expected one standalone Console HTTPS site")
    expected = (
        ("loopback bind", r"bind[ \t]+127\.0\.0\.1"),
        ("Console TLS issuer", r"tls[ \t]+(?:internal|/etc/caddy/tls/lanveriq/console\.crt[ \t]+/etc/caddy/tls/lanveriq/console\.key)[ \t]+\{"),
        ("TLS 1.3 only", r"protocols[ \t]+tls1\.3"),
        ("TLS block end", r"\}"),
        ("closed HTTP 503 response", r'respond[ \t]+"Console not enabled"[ \t]+503'),
        ("Console site end", r"\}"),
    )
    # The owner baseline may include this exact, strengthening response
    # header block. Accept it only once, in the known location, and retain
    # every byte. No generic header/import/route permissions are granted.
    security_headers = (
        ("security header block", r"header[ \t]+\{"),
        ("no-store header", r'Cache-Control[ \t]+"no-store"'),
        ("nosniff header", r'X-Content-Type-Options[ \t]+"nosniff"'),
        ("no-referrer header", r'Referrer-Policy[ \t]+"no-referrer"'),
        ("security header block end", r"\}"),
    )
    offset = sum(len(line) for line in lines[:sites[0]+1])
    step = 0
    header_seen = False
    span = None
    for line in lines[sites[0]+1:]:
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            if step == 4 and not header_seen and matches(line, security_headers[0][1]):
                expected = expected[:step] + security_headers + expected[step:]
                header_seen = True
            label, pattern = expected[step]
            require(matches(line, pattern),
                    "Console baseline differs at " + label + "; no changes made")
            if label == "closed HTTP 503 response":
                span = (offset, offset + len(line))
            step += 1
            if step == len(expected):
                break
        offset += len(line)
    require(step == len(expected) and span is not None, "Incomplete Console baseline")
    require(any(matches(line, r"admin[ \t]+off") for line in lines), "Expected admin off")
    require("MVP-13 TEMPORARY LOCAL ACCEPTANCE" not in source, "Existing temporary route")
    return span


def render_heartbeat(original, device):
    """Plan A candidate: replace only the exact closed owner Agent site."""
    require(re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", device)
            and device != "00000000-0000-0000-0000-000000000000",
            "Invalid existing device")
    source = original.decode("utf-8")
    lines = source.splitlines(keepends=True)
    def normalized(line):
        return re.sub(r"[ \t]+", " ", line.strip())
    sites = [i for i, line in enumerate(lines)
             if normalized(line) in ("agent.lanveriq.internal {", "https://agent.lanveriq.internal {")]
    require(len(sites) == 1 and "MVP-15 TEMPORARY HEARTBEAT" not in source,
            "Expected one closed Agent site")
    expected = [
        "bind 127.0.0.1",
        f"tls {TLS}/edge.crt {TLS}/edge.key {{",
        "protocols tls1.3", "client_auth {", "mode require_and_verify",
        f"trust_pool file {TLS}/agent-ca.crt", "}", "}",
        "header {", 'Cache-Control "no-store"', 'X-Content-Type-Options "nosniff"',
        "}", 'respond "Agent not enabled" 503', "}",
    ]
    significant = []
    for i in range(sites[0] + 1, len(lines)):
        value = normalized(lines[i])
        if not value or value.startswith("#"):
            continue
        significant.append((i, value))
        if len(significant) == len(expected):
            break
    require([v for _, v in significant] == expected,
            "Agent closed TLS baseline differs; no changes made")
    # The known owner baseline already establishes the exact TLS client CA.
    # Never widen the path or method, or trust a supplied identity header.
    require(any(normalized(line) == "admin off" for line in lines)
            and any(normalized(line) == "strict_sni_host on" for line in lines),
            "Required Caddy global safety policy missing")
    path = f"/api/v1/devices/{device}/heartbeats"
    route = f"""    # MVP-15 TEMPORARY HEARTBEAT
    @ownerHeartbeatGet {{
        method GET
        path {path}/credential-epoch
    }}
    @ownerHeartbeatPost {{
        method POST
        path {path}
    }}
"""
    for matcher in ("ownerHeartbeatGet", "ownerHeartbeatPost"):
        route += f"""    handle @{matcher} {{
        route {{
            request_header -X-Lanveriq-Verified-Client-*
            reverse_proxy https://127.0.0.1:8443 {{
                transport http {{
                    tls
                    tls_client_auth {TLS}/proxy.crt {TLS}/proxy.key
                    tls_trust_pool file {TLS}/backend-ca.crt
                    tls_server_name spring-backend.lanveriq.internal
                    versions 1.1
                }}
                header_up -X-Forwarded-Client-Cert
                header_up -SSL-Client-Cert
                header_up X-Lanveriq-Verified-Client-Fingerprint {{http.request.tls.client.fingerprint}}
                header_up Host agent.lanveriq.internal
            }}
        }}
    }}
"""
    route += '    handle {\n        respond "Agent not enabled" 503\n    }\n'
    i = significant[-2][0]
    return ("".join(lines[:i]) + route + "".join(lines[i + 1:])).encode("utf-8")


def render(original, snippet, daily=False, *, single_owner=False):
    require(not (daily and single_owner), "Single Owner requires the temporary edge")
    pattern = (r"/data/lanveriq-owner-dev-[a-f0-9]{32}\.caddy" if daily
               else r"/tmp/lanveriq-owner-web-[a-f0-9]{32}\.caddy")
    require(re.fullmatch(pattern, snippet),
            "Invalid temporary snippet path")
    source = original.decode("utf-8")
    start, end = response_span(source)
    routes = f"""
    # MVP-13 TEMPORARY LOCAL ACCEPTANCE
    @ownerGet {{
        method GET
        path /api/v1/auth/csrf /api/v1/auth/session /api/v1/devices
    }}
    handle @ownerGet {{
        header Cache-Control "no-store"
        reverse_proxy https://127.0.0.1:8443 {{
{UPSTREAM}
        }}
    }}
    @ownerDetail {{
        method GET
        path_regexp ownerDeviceDetail ^/api/v1/devices/[0-9a-fA-F]{{8}}-[0-9a-fA-F]{{4}}-[0-9a-fA-F]{{4}}-[0-9a-fA-F]{{4}}-[0-9a-fA-F]{{12}}$
    }}
    handle @ownerDetail {{
        header Cache-Control "no-store"
        reverse_proxy https://127.0.0.1:8443 {{
{UPSTREAM}
        }}
    }}
    @ownerNetwork {{
        method GET
        path_regexp ownerDeviceNetwork ^/api/v1/devices/[0-9a-fA-F]{{8}}-[0-9a-fA-F]{{4}}-[0-9a-fA-F]{{4}}-[0-9a-fA-F]{{4}}-[0-9a-fA-F]{{12}}/network$
    }}
    handle @ownerNetwork {{
        header Cache-Control "no-store"
        reverse_proxy https://127.0.0.1:8443 {{
{UPSTREAM}
        }}
    }}
    @ownerPost {{
        method POST
        path /api/v1/auth/login /api/v1/auth/logout
    }}
    handle @ownerPost {{
        header Cache-Control "no-store"
        reverse_proxy https://127.0.0.1:8443 {{
{UPSTREAM}
        }}
    }}
    handle /login {{
        header Cache-Control "no-store"
        route {{
            request_header -{HEADER}
            reverse_proxy http://127.0.0.1:3100 {{
                header_up Host 127.0.0.1:3100
                import {snippet}
            }}
        }}
    }}
    handle /devices {{
        header Cache-Control "no-store"
        route {{
            request_header -{HEADER}
            forward_auth https://127.0.0.1:8443 {{
                uri /api/v1/auth/session
{UPSTREAM}
                @ownerSignedOut status 401
                handle_response @ownerSignedOut {{
                    @ownerDocument {{
                        method GET
                        header Sec-Fetch-Mode navigate
                        header Sec-Fetch-Dest document
                        not header RSC *
                    }}
                    redir @ownerDocument /login 303
                    copy_response
                }}
            }}
            reverse_proxy http://127.0.0.1:3100 {{
                header_up Host 127.0.0.1:3100
                import {snippet}
            }}
        }}
    }}
    handle /_next/static/* {{
        reverse_proxy http://127.0.0.1:3100 {{
            header_up Host 127.0.0.1:3100
            header_up -{HEADER}
        }}
    }}
    handle {{
        respond "Not found" 404
    }}
"""
    if single_owner:
        allowed = (
            ("EnrollmentSelection", "GET", "path /api/v1/enrollments/selection"),
            ("EnrollmentIssue", "POST", "path /api/v1/enrollments"),
            ("EnrollmentCsr", "GET", f"path_regexp ownerEnrollmentCsr ^/api/v1/devices/{DEVELOPMENT_UUID}/enrollment-csr$"),
            ("EnrollmentCertificate", "POST", f"path_regexp ownerEnrollmentCertificate ^/api/v1/devices/{DEVELOPMENT_UUID}/client-certificates$"),
        )
        enrollment = "".join(f"""
    @owner{name} {{
        method {method}
        {path}
    }}
    handle @owner{name} {{
        header Cache-Control "no-store"
        reverse_proxy https://127.0.0.1:8443 {{
{UPSTREAM}
        }}
    }}
""" for name, method, path in allowed)
        routes = enrollment + routes
    if daily:
        # HMR is development-only and same-origin. Do not proxy arbitrary
        # /_next endpoints or attach the private page proof to this socket.
        routes = routes.replace("    handle /_next/static/* {", DAILY_HMR + "    handle /_next/static/* {")
    return (source[:start] + routes + source[end:]).encode()



# PF-01 independent enrollment edge candidate. Never substitute existing
# owner certificates or tls internal. An independently prepared CLOSED
# baseline must match every byte before the existing launcher can modify it.
DEVELOPMENT_TLS = "/etc/caddy/tls/lanveriq/development-enrollment"
DEVELOPMENT_HOSTS = ("console", "enroll", "agent")
DEVELOPMENT_PUBLIC_MATERIALS = (
    "console.crt", "enroll.crt", "agent.crt",
    "console-proxy.crt", "enroll-proxy.crt", "agent-proxy.crt",
    "backend-ca.crt", "agent-client-ca.crt",
)
DEVELOPMENT_UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}"


def development_site(role, routes):
    client_auth = ""
    if role == "agent":
        client_auth = f"""        client_auth {{
            mode require_and_verify
            trust_pool file {DEVELOPMENT_TLS}/agent-client-ca.crt
        }}
"""
    return f"""{role}.lanveriq.internal {{
    bind 127.0.0.1
    tls {DEVELOPMENT_TLS}/{role}.crt {DEVELOPMENT_TLS}/{role}.key {{
        protocols tls1.3
{client_auth}    }}
    header {{
        Cache-Control "no-store"
        X-Content-Type-Options "nosniff"
        Referrer-Policy "no-referrer"
    }}
{routes}}}
"""


def development_baseline():
    return ("""{
    admin off
    auto_https disable_redirects
    servers 127.0.0.1:443 {
        protocols h1 h2
        strict_sni_host on
    }
}
""" + "".join(
        development_site(role, '    respond "Independent development closed" 503\n')
        for role in DEVELOPMENT_HOSTS)).encode("ascii")


def development_upstream(role, fingerprint=False):
    # Exact separate upstream client key/leaf per purpose. No caller-supplied
    # fingerprint survives the request_header step before the proxy.
    assertion = ('            header_up X-Lanveriq-Verified-Client-Fingerprint '
                 '{http.request.tls.client.fingerprint}\n') if fingerprint else ""
    forwarded = ('            header_up -X-Forwarded-*\n'
                 '            header_up -Forwarded\n') if role=="enroll" else ""
    return f"""            transport http {{
                tls
                tls_client_auth {DEVELOPMENT_TLS}/{role}-proxy.crt {DEVELOPMENT_TLS}/{role}-proxy.key
                tls_trust_pool file {DEVELOPMENT_TLS}/backend-ca.crt
                tls_server_name spring-backend.lanveriq.internal
                versions 1.1
            }}
            header_up Host {role}.lanveriq.internal{":443" if role=="console" else ""}
            header_up -X-Forwarded-Client-Cert
            header_up -SSL-Client-Cert
            header_up -{HEADER}
{forwarded}{assertion}"""


def development_proxy(matcher, role, fingerprint=False):
    return f"""    handle @{matcher} {{
        route {{
            request_header -X-Lanveriq-Verified-Client-*
            reverse_proxy https://127.0.0.1:8443 {{
{development_upstream(role, fingerprint)}            }}
        }}
    }}
"""


def render_development_enrollment(original, snippet):
    require(original == development_baseline(),
            "Independent closed Caddy baseline required; ordinary owner config unchanged")
    require(re.fullmatch(r"/data/lanveriq-owner-dev-[a-f0-9]{32}\.caddy", snippet),
            "Invalid development proof snippet")
    console = f"""    @developmentGet {{
        method GET
        path /api/v1/auth/session /api/v1/auth/csrf /api/v1/enrollments/selection
    }}
    @developmentPost {{
        method POST
        path /api/v1/auth/login /api/v1/auth/logout /api/v1/enrollments
    }}
    @developmentDevicePost {{
        method POST
        path_regexp developmentDevice ^/api/v1/devices/{DEVELOPMENT_UUID}/(enrollment-csr|client-certificates)$
    }}
"""
    for name in ("developmentGet", "developmentPost", "developmentDevicePost"):
        console += development_proxy(name, "console")
    console += f"""    handle /login {{
        route {{
            request_header -{HEADER}
            reverse_proxy http://127.0.0.1:3100 {{
                header_up Host 127.0.0.1:3100
                import {snippet}
            }}
        }}
    }}
    handle /enrollment {{
        route {{
            request_header -{HEADER}
            forward_auth https://127.0.0.1:8443 {{
                uri /api/v1/auth/session
{development_upstream("console")}            }}
            reverse_proxy http://127.0.0.1:3100 {{
                header_up Host 127.0.0.1:3100
                import {snippet}
            }}
        }}
    }}
""" + DAILY_HMR + f"""    handle /_next/static/* {{
        reverse_proxy http://127.0.0.1:3100 {{
            header_up Host 127.0.0.1:3100
            header_up -{HEADER}
        }}
    }}
    handle {{
        respond "Not found" 404
    }}
"""
    enroll = """    @developmentPair {
        method POST
        path /api/v1/devices/enroll
    }
""" + development_proxy("developmentPair", "enroll")
    agent = f"""    @developmentActivate {{
        method POST
        path_regexp developmentActivation ^/api/v1/devices/{DEVELOPMENT_UUID}/activate$
    }}
""" + development_proxy("developmentActivate", "agent", True)
    closed = '    handle {\n        respond "Not found" 404\n    }\n'
    header = development_baseline().decode("ascii").split("console.lanveriq.internal {", 1)[0]
    return (header + development_site("console", console) +
            development_site("enroll", enroll + closed) +
            development_site("agent", agent + closed)).encode("ascii")


def development_negative(context, *, next_ready=False):
    expected = {"/login": 200 if next_ready else 502,
                "/enrollment": 401, "/api/v1/auth/session": 401,
                "/api/v1/enrollments/selection": 401, "/api/v1/auth/csrf": 200,
                "/devices": 404, "/api/v1/devices": 404,
                "/api/v1/monitoring/overview": 404,
                DETAIL_PROBE + "/inventory": 404}
    return (all(https_status(context, path) == code for path, code in expected.items())
            and https_status(context, "/api/v1/enrollments", "GET") == 404
            and https_status(context, DETAIL_PROBE + "/enrollment-csr") == 404
            and https_status(context, "/enrollment", headers={HEADER: "0"*64}) == 401)


def command(*args, data=None):
    # Never echo command output: Caddy validation may contain private proof.
    result = subprocess.run(args, input=data, capture_output=True, timeout=30)
    require(result.returncode == 0, f"Command failed: {args[0]} {args[1]} (output withheld)")
    return result.stdout


def docker(container, *args, data=None):
    return command("docker", "exec", "-i", container, *args, data=data)


def mounted(config, container):
    info = json.loads(command("docker", "inspect", container))[0]
    require(info["State"]["Running"] and info["HostConfig"]["NetworkMode"] == "host",
            "Expected running host-network Caddy")
    require(info["Config"]["Image"].startswith("caddy:2.11."), "Expected Caddy 2.11")
    require(any(m["Destination"] == "/etc/caddy/Caddyfile"
                and Path(m["Source"]).resolve() == config for m in info["Mounts"]),
            "Caddyfile bind mount mismatch")
    return info["Id"]


def validate(container):
    docker(container, "caddy", "validate", "--config", "/etc/caddy/Caddyfile",
           "--adapter", "caddyfile")


def reload(container):
    command("docker", "kill", "--signal=USR1", container)


def replace_checked(config, expected, new):
    # Preserve inode for the single-file Docker bind mount.
    with config.open("r+b") as f:
        require(f.read() == expected, "Shared Caddyfile changed; manual review required")
        f.seek(0)
        f.write(new)
        f.truncate()
        f.flush()
        os.fsync(f.fileno())


def https_status(context, path, method="GET", headers=None):
    # Force loopback, preserve canonical Host/SNI, never follow redirects.
    with socket.create_connection(("127.0.0.1", 443), timeout=4) as raw:
        with context.wrap_socket(raw, server_hostname=HOST) as tls:
            conn = http.client.HTTPSConnection(HOST, timeout=4, context=context)
            conn.sock = tls
            conn.request(method, path, headers=headers or {})
            response = conn.getresponse()
            status = response.status
            conn.close()
            return status


def direct_status(path, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", 3100, timeout=3)
    try:
        conn.request("GET", path, headers=headers or {})
        return conn.getresponse().status
    finally:
        conn.close()


def wait_for(check, label, seconds=20):
    for _ in range(seconds):
        try:
            if check():
                return
        except (OSError, http.client.HTTPException):
            pass
        time.sleep(1)
    raise RuntimeError(label)


def baseline(context):
    return all(https_status(context, p) == 503 for p in PATHS)


def negative(context, *, next_ready=True):
    # The persistent developer edge is checked before Next starts (502 login).
    # All other anonymous, proof, route and method denials are identical.
    expected = {"/login": 200 if next_ready else 502, "/devices": 401,
                "/api/v1/auth/session": 401, "/api/v1/devices": 401,
                "/api/v1/auth/csrf": 200, "/api/v1/monitoring/overview": 404,
                "/devices/not-a-device": 404, DETAIL_PROBE: 401,
                "/api/v1/devices/not-a-device": 404, DETAIL_PROBE + "/inventory": 404}
    return (all(https_status(context, p) == code for p, code in expected.items())
            and https_status(context, "/devices", headers={"Sec-Fetch-Mode": "navigate",
                            "Sec-Fetch-Dest": "document"}) == 303
            and https_status(context, "/devices", headers={"Sec-Fetch-Mode": "navigate",
                            "Sec-Fetch-Dest": "document", "RSC": "1"}) == 401
            and https_status(context, "/devices", headers={HEADER: "0" * 64}) == 401
            and https_status(context, "/api/v1/devices", "POST") == 404
            and https_status(context, DETAIL_PROBE, "POST") == 404)


def single_owner_negative(context):
    selection = "/api/v1/enrollments/selection"
    csr = DETAIL_PROBE + "/enrollment-csr"
    certificates = DETAIL_PROBE + "/client-certificates"
    return (https_status(context, selection) == 401
            and https_status(context, csr) == 401
            and https_status(context, "/api/v1/enrollments", "POST") in (401, 403)
            and https_status(context, certificates, "POST") in (401, 403)
            and all(https_status(context, p, m) == 404 for p, m in (
                (selection, "POST"), (csr, "POST"), (certificates, "GET"),
                ("/api/v1/enrollments/prepare", "POST"),
                ("/api/v1/devices/enroll", "POST"),
                (DETAIL_PROBE + "/activate", "POST"),
                (DETAIL_PROBE + "/heartbeats", "POST"),
                ("/api/v1/devices/invalid/client-certificates", "POST"))))


def ports(port, expected):
    rows = command("ss", "-H", "-ltn", f"( sport = :{port} )").decode().splitlines()
    addresses = [r.split()[3] for r in rows]
    return (bool(addresses) and all(a in (f"127.0.0.1:{port}",
                 f"[::ffff:127.0.0.1]:{port}") for a in addresses)) if expected else not addresses


def private_dir(path):
    require(path.is_absolute() and path.is_dir() and not path.is_symlink()
            and path.stat().st_uid == os.getuid() and not path.stat().st_mode & 0o077,
            "Expected private owner directory")


def recover(config, container, state, context, daily=False):
    private_dir(state)
    record = json.loads((state / "record.json").read_text())
    require(record["config"] == str(config) and record["container"] == mounted(config, container),
            "Recovery target differs")
    original = (state / "Caddyfile.original").read_bytes()
    require(digest(original) == record["original"], "Backup digest mismatch")
    snippet = record["snippet"]
    pattern = (r"/data/lanveriq-owner-dev-[a-f0-9]{32}\.caddy" if daily
               else r"/tmp/lanveriq-owner-web-[a-f0-9]{32}\.caddy")
    require(re.fullmatch(pattern, snippet), "Invalid recovery snippet")
    current = config.read_bytes()
    if current != original:
        require(digest(current) == record["active"], "Shared configuration changed; stop")
        replace_checked(config, current, original)
    require(docker(container, "cat", "/etc/caddy/Caddyfile") == original,
            "Container config does not match backup")
    validate(container)
    reload(container)
    wait_for(lambda: baseline(context), "Restored HTTPS 503 not verified")
    docker(container, "rm", "-f", "--", snippet)
    # Preserve the original backup and record rather than deleting history.
    state.rename(state.with_name(state.name + ".closed-" + secrets.token_hex(6)))
    print("PASS: Original Caddyfile, HTTPS 503 and private snippet cleanup")


def profile_location():
    root = Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config")))
    require(root.is_absolute(), "Invalid XDG config root")
    return root / "lanveriq/web-local/connection.json"


def save_profile(path, config, container, ca, online):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    private_dir(path.parent)
    require(not path.exists() and not path.is_symlink(),
            "Profile already exists; review it manually before replacement")
    with path.open("x") as stream:
        json.dump({"caddyfile": str(config), "container": container,
                   "ca": str(ca) if ca else None, "allow_online_install": online},
                  stream, indent=2)
        stream.write("\n")


def read_profile(path):
    private_dir(path.parent)
    require(path.is_file() and not path.is_symlink()
            and path.stat().st_uid == os.getuid() and not path.stat().st_mode & 0o077,
            "Expected private connection profile")
    value = json.loads(path.read_text())
    require(type(value) is dict and set(value) == {
        "caddyfile", "container", "ca", "allow_online_install"
    } and type(value["caddyfile"]) is str and Path(value["caddyfile"]).is_absolute()
        and type(value["container"]) is str
        and (value["ca"] is None or type(value["ca"]) is str and Path(value["ca"]).is_absolute())
        and type(value["allow_online_install"]) is bool, "Invalid connection profile")
    return value


def trust_local(profile, config, container):
    # Explicit owner action only. Trust the public root of the already
    # configured local Caddy container, never a root supplied by HTTPS.
    settings = read_profile(profile)
    require(settings["caddyfile"] == str(config) and settings["container"] == container,
            "Trust action requires the saved connection target")
    cid = mounted(config, container)
    original = config.read_bytes()
    require(docker(container, "cat", "/etc/caddy/Caddyfile") == original,
            "Container config does not match host")
    source = original.decode("utf-8")
    response_span(source)
    site = re.search(r"(?m)^[ \t]*(?:https://)?console\.lanveriq\.internal[ \t]+\{", source)
    start, _ = response_span(source)
    require(site and re.search(r"(?m)^[ \t]*tls[ \t]+internal[ \t]+\{(?:[ \t]+#.*)?[ \t]*\r?$",
                               source[site.end():start]), "Console must use tls internal")
    validate(container)
    require(ports(443, True), "Expected loopback Caddy")
    pem = docker(container, "cat", "/data/caddy/pki/authorities/local/root.crt")
    require(len(pem) < 32768 and re.fullmatch(
        rb"-----BEGIN CERTIFICATE-----\r?\n[A-Za-z0-9+/=\r\n]+-----END CERTIFICATE-----\s*",
        pem), "Expected one public Caddy root certificate")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_verify_locations(cadata=pem.decode("ascii"))
    require(baseline(context), "Caddy root must verify closed Console HTTPS 503")
    require(mounted(config, container) == cid and config.read_bytes() == original,
            "Caddy configuration changed during trust check")
    fingerprint = digest(ssl.PEM_cert_to_DER_cert(pem.decode("ascii")))
    target = profile.parent / ("caddy-local-root-" + fingerprint + ".crt")
    if target.exists() or target.is_symlink():
        require(target.is_file() and not target.is_symlink()
                and target.stat().st_uid == os.getuid() and not target.stat().st_mode & 0o077
                and target.read_bytes() == pem, "Existing root file differs; manual review required")
    else:
        with target.open("xb") as stream:
            stream.write(pem)
    if settings["ca"] != str(target):
        # Keep original settings and publish only a verified new profile.
        original_profile = profile.read_bytes()
        require(read_profile(profile) == settings, "Connection profile changed")
        backup = profile.with_name("connection.before-trust-" + secrets.token_hex(8) + ".json")
        with backup.open("xb") as stream:
            stream.write(original_profile)
        temporary = profile.with_name("connection.pending-" + secrets.token_hex(8) + ".json")
        try:
            with temporary.open("x") as stream:
                json.dump({**settings, "ca": str(target)}, stream, indent=2)
                stream.write("\n")
            require(profile.read_bytes() == original_profile, "Connection profile changed")
            os.replace(temporary, profile)
        finally:
            temporary.unlink(missing_ok=True)
    print("PASS: Console HTTPS root verified and pinned in private connection profile")
    print("ROOT_SHA256=" + fingerprint)
    print("PUBLIC_CA=" + str(target))
    print("Browser trust is separate; no system trust store was modified")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("configure", "serve", "run", "recover", "trust-local"))
    parser.add_argument("--caddyfile", type=Path)
    parser.add_argument("--container")
    parser.add_argument("--ca", type=Path, help="Existing trusted Console CA, if not in system trust")
    parser.add_argument("--allow-online-install", action="store_true")
    parser.add_argument("--single-owner-enrollment", action="store_true",
                        help="Open the temporary SO-01 Console routes for an authorized local session")
    args = parser.parse_args()
    require(not args.single_owner_enrollment or args.action == "serve",
            "Single Owner Console requires interactive serve")
    require(os.getuid() != 0 and not os.environ.get("CI") and
            os.environ.get("GITHUB_ACTIONS") != "true", "Explicit non-root local owner only")
    os.umask(0o077)
    profile = profile_location()
    if args.caddyfile is None and args.container is None and args.action != "configure":
        require(args.ca is None, "Use both explicit connection arguments or the saved profile")
        require(profile.is_file(), "No saved connection profile; run configure once")
        settings = read_profile(profile)
        args.caddyfile = Path(settings["caddyfile"])
        args.container = settings["container"]
        args.ca = Path(settings["ca"]) if settings["ca"] else None
        args.allow_online_install = args.allow_online_install or settings["allow_online_install"]
    require(args.caddyfile is not None and args.container is not None,
            "Both --caddyfile and --container required for explicit connection")
    config = args.caddyfile.resolve(strict=True)
    require(config.is_file(), "Expected existing Caddyfile")
    require(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", args.container), "Invalid container name")
    state_root = Path(os.environ.get("XDG_STATE_HOME", str(Path.home() / ".local/state")))
    require(state_root.is_absolute(), "Invalid XDG state root")
    state = state_root / "lanveriq/acceptance/mvp13-web-session"
    if args.action == "trust-local":
        require(not state.exists() and ports(3100, False), "Stop existing Web session first")
        trust_local(profile, config, args.container)
        return
    context = ssl.create_default_context(cafile=str(args.ca) if args.ca else None)
    if args.action == "configure":
        require(not state.exists(), "Existing session; use recover first")
        mounted(config, args.container)
        original = config.read_bytes()
        require(docker(args.container, "cat", "/etc/caddy/Caddyfile") == original,
                "Container config does not match host")
        render(original, "/tmp/lanveriq-owner-web-" + "0" * 32 + ".caddy")
        validate(args.container)
        if args.ca:
            args.ca = args.ca.resolve(strict=True)
        save_profile(profile, config, args.container, args.ca, args.allow_online_install)
        print("PASS: Local connection profile saved; no service or Caddyfile changed")
        return
    if args.action == "recover":
        recover(config, args.container, state, context)
        print("NEXT: Stop any surviving owner Next.js; restore IDEA flags to false")
        return
    require(not state.exists(), "Existing session; use recover first")
    require(sys.stdin.isatty(), "Interactive owner terminal required")
    root = Path(command("git", "rev-parse", "--show-toplevel").decode().strip())
    sha = command("git", "-C", str(root), "rev-parse", "HEAD").decode().strip()
    require(command("git", "-C", str(root), "branch", "--show-current").strip() == b"main",
            "Expected main branch")
    rel = "apps/web/tools/local-owner-web.py"
    require(command("git", "-C", str(root), "show", f"{sha}:{rel}") ==
            Path(__file__).read_bytes(), "Run committed helper only")
    runtime = Path(os.environ["XDG_RUNTIME_DIR"])
    private_dir(runtime)
    work = runtime / "lanveriq/console-probe"
    require(not work.exists() and ports(3100, False),
            "Stop existing Next.js with Ctrl+C; inspect any leftover directory")
    require(ports(443, True) and ports(8443, True), "Expected loopback Caddy and IDEA Spring")
    cid = mounted(config, args.container)
    original = config.read_bytes()
    require(docker(args.container, "cat", "/etc/caddy/Caddyfile") == original,
            "Container config does not match host")
    snippet = "/tmp/lanveriq-owner-web-" + secrets.token_hex(16) + ".caddy"
    updated = render(original, snippet, single_owner=args.single_owner_enrollment)
    docker(args.container, "sh", "-c",
           'test -w /tmp && test -r "$1/proxy.crt" && test -r "$1/proxy.key" && test -r "$1/backend-ca.crt"',
           "sh", TLS)
    validate(args.container)
    require(baseline(context), "Trusted HTTPS baseline must be 503 before opening")
    print("PASS: Baseline, trusted HTTPS and Caddy preflight", flush=True)
    launch = ["bash", str(root / "apps/web/tools/run-local-console-probe.sh"),
              "--accept-local-single-owner" if args.single_owner_enrollment else "--accept-local-owner-web"]
    if args.allow_online_install:
        launch.append("--allow-online-install")
    proc = subprocess.Popen(launch, cwd=root, start_new_session=True)
    opened = False
    observations = {}
    try:
        wait_for(lambda: proc.poll() is not None or (work / "edge.caddy").is_file()
                 and ports(3100, True), "Next.js startup timeout", 600)
        require(proc.poll() is None, "Next.js failed; see preceding launcher output")
        private_dir(work)
        proof_path = work / "edge.caddy"
        require(not proof_path.is_symlink() and proof_path.stat().st_uid == os.getuid()
                and not proof_path.stat().st_mode & 0o077, "Unsafe edge proof")
        proof = proof_path.read_bytes()
        require(re.fullmatch(rb"header_up X-Lanveriq-Local-Probe-Edge [a-f0-9]{64}\n", proof),
                "Invalid edge proof")
        require(command("git", "-C", str(root), "rev-parse", "HEAD").decode().strip() == sha,
                "Source changed during launch")
        wait_for(lambda: all(direct_status(p, h) == 404 for p in PATHS[:2]
                 for h in ({}, {HEADER: "0" * 64})), "Direct Next.js negative failed")
        print("PASS: Direct Next.js missing and forged proof denied")
        state.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        state.mkdir(mode=0o700)
        (state / "Caddyfile.original").write_bytes(original)
        (state / "record.json").write_text(json.dumps({
            "config": str(config), "container": cid, "snippet": snippet,
            "original": digest(original), "active": digest(updated)}))
        opened = True
        docker(args.container, "sh", "-c", 'umask 077; set -C; cat > "$1"',
               "sh", snippet, data=proof)
        require(docker(args.container, "cat", snippet) == proof, "Private proof copy mismatch")
        require(mounted(config, args.container) == cid, "Container changed")
        replace_checked(config, original, updated)
        require(docker(args.container, "cat", "/etc/caddy/Caddyfile") == updated,
                "Container config mismatch")
        validate(args.container)
        reload(args.container)
        wait_for(lambda: negative(context) and
                 (not args.single_owner_enrollment or single_owner_negative(context)),
                 "HTTPS anonymous/route negative failed")
        print("PASS: HTTPS login shell, anonymous/forged/unsupported route denials")
        print("Open a private browser: https://" + HOST + "/login")
        print("Use the existing authorized test account; never enter it here.")
        if args.action == "serve":
            print("Development session: no manual questionnaire. Ctrl+C closes the temporary edge.",
                  flush=True)
            try:
                proc.wait()
            except KeyboardInterrupt:
                pass
            else:
                raise RuntimeError("Next.js stopped unexpectedly")
        else:
            print("Report observations only; p=PASS, f=FAIL, n=NOT RUN.")
            for key, label in (
                ("LOGIN_DEVICE_LIST", "Login redirects to authorized real device list"),
                ("REFRESH", "Manual refresh"),
                ("OFFLINE_CLEAR", "Offline clears inventory; reconnect does not restore automatically"),
                ("LOGOUT_DENY", "Logout clears list and denies session/list/devices"),
                ("LOCAL_CROSS_GROUP", "Real pre-existing cross-group denial (otherwise n)"),
            ):
                answer = input(label + " [p/f/n]: ").strip().lower()
                observations[key] = {"p": "OWNER_REPORTED_PASS", "f": "FAIL"}.get(answer, "NOT_RUN")
    finally:
        try:
            if opened:
                recover(config, args.container, state, context)
        finally:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGTERM)
                try:
                    proc.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait()
            wait_for(lambda: ports(3100, False) and not work.exists(),
                     "Next.js cleanup not verified")
    if args.action == "serve":
        print("PASS: Development edge and Next.js closed; no owner acceptance claim")
        print("NEXT: Stop the dedicated IDEA local Web backend; leave normal configuration OFF")
        return
    print("MVP13_SOURCE=" + sha)
    print("DIRECT_3100_NEGATIVE=PASS\nANONYMOUS_EDGE=PASS\nCADDY_NEXT_CLEANUP=PASS")
    for key, value in observations.items():
        print(key + "=" + value)
    print("SPRING_CLEANUP=NOT_RUN: restore three IDEA flags false and restart")


if __name__ == "__main__":
    def terminate(_signum, _frame):
        raise KeyboardInterrupt()
    signal.signal(signal.SIGTERM, terminate)
    try:
        main()
    except ssl.SSLCertVerificationError as exc:
        detail = {10: "certificate expired", 9: "certificate not yet valid",
                  20: "issuer not trusted", 21: "issuer chain not trusted",
                  62: "hostname mismatch"}.get(exc.verify_code, "verification failed")
        print("STOP: Console TLS " + detail +
              "; check existing approved CA or explicit trust-local for tls internal; no bypass",
              file=sys.stderr)
        sys.exit(1)
    except (Exception, KeyboardInterrupt) as exc:
        # Only controlled RuntimeError messages are safe; no raw subprocess/TLS dumps.
        print("STOP: " + (str(exc) if type(exc) is RuntimeError else type(exc).__name__),
              file=sys.stderr)
        sys.exit(1)
