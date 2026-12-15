#!/usr/bin/env python3
"""Verify Springdoc-generated V0.1 console health contract; never invent it.

The only accepted input is JSON emitted from the actual controller through
Springdoc's GET /v3/api-docs in an isolated synthetic Spring Boot test context.
This script is a fail-closed *contract* gate, NOT a DB/TLS/production test.
"""

import json
import sys
from pathlib import Path


NETWORK_PATH = "/api/v1/devices/{deviceId}/network"
NETWORK_FIELDS = {
    "RestrictedNetworkDetail": {"device_id", "revision", "source", "observed_at",
        "received_at", "network_state", "interfaces"},
    "RestrictedNetworkInterface": {"key", "name", "mac_address", "addresses"},
    "RestrictedNetworkAddress": {"ip", "prefix_length", "family", "scope"},
}
GET_PATHS = {
    NETWORK_PATH,
    "/api/v1/devices", "/api/v1/devices/{deviceId}",
    "/api/v1/monitoring/overview", "/api/v1/auth/session",
    "/api/v1/auth/csrf",
}
AUTH_POST_PATHS = {"/api/v1/auth/login", "/api/v1/auth/logout"}
ENROLLMENT_RESPONSES = {
    "/api/v1/enrollments/selection": "EnrollmentSelection",
    "/api/v1/enrollments": "EnrollmentIssueReceipt",
    "/api/v1/devices/{deviceId}/enrollment-csr": "EnrollmentCsrReview",
    "/api/v1/devices/{deviceId}/client-certificates": "EnrollmentCertificateReceipt",
}
SELECTION_PATH = "/api/v1/enrollments/selection"
SELECTION_CURSORS = {"X-Enrollment-Groups-After", "X-Enrollment-Pending-After"}
ENROLLMENT_REQUESTS = {
    "/api/v1/enrollments": "EnrollmentIssueRequest",
    "/api/v1/devices/{deviceId}/client-certificates": "EnrollmentCertificateRequest",
}
GET_PATHS |= set(ENROLLMENT_RESPONSES) - set(ENROLLMENT_REQUESTS)
MANAGEMENT_READS = {
    "/api/v1/admin/groups": ("AdminManagedGroupPage", "AdminManagedGroup"),
    "/api/v1/admin/groups/{group}/members": ("AdminManagedMemberPage", "AdminManagedMember"),
    "/api/v1/admin/groups/{group}/audit": ("AdminManagementAuditPage", "AdminManagementAudit"),
}
MANAGEMENT_RENAME = "/api/v1/admin/groups/{group}/rename"
MANAGEMENT_SESSIONS = "/api/v1/admin/groups/{group}/members/{target}/revoke-sessions"
MANAGEMENT_WRITES = {
    MANAGEMENT_RENAME: {"X-Lanveriq-Confirm-Group", "X-Lanveriq-Expected-Name-Sha256"},
    MANAGEMENT_SESSIONS: {"X-Lanveriq-Confirm-Sessions"},
    "/api/v1/admin/groups/{group}/members/{target}/remove": {"X-Lanveriq-Confirm-Member-Removal"},
    "/api/v1/admin/groups/{group}/members/{target}/roles/{role}/{operation}": {"X-Lanveriq-Confirm-Role"},
    "/api/v1/devices/{deviceId}/revoke": {"X-Lanveriq-Confirm-Device"},
}
MANAGEMENT_FIELDS = {
    "AdminManagedGroup": {"id", "name"},
    "AdminManagedMember": {"id", "login", "enabled", "roles"},
    "AdminManagementAudit": {"id", "actorId", "resourceId", "action", "outcome", "recordedAt"},
    **{page: {"items", "nextCursor"} for page, _ in MANAGEMENT_READS.values()},
}
MANAGEMENT_REQUIRED = {
    name: fields - {"resourceId", "nextCursor"} for name, fields in MANAGEMENT_FIELDS.items()
}
ADMISSION_PREFIX = "/api/v1/admin/member-admissions/"
ADMISSION_REQUESTS = {
    ADMISSION_PREFIX + "request": "AdminMemberAdmissionRequest",
    ADMISSION_PREFIX + "inspect": "AdminMemberAdmissionReceiptId",
    ADMISSION_PREFIX + "approve": "AdminMemberAdmissionBinding",
    ADMISSION_PREFIX + "accept": "AdminMemberAdmissionAcceptance",
    ADMISSION_PREFIX + "revoke": "AdminMemberAdmissionBinding",
}
ADMISSION_RESPONSES = {
    ADMISSION_PREFIX + "request": "AdminMemberAdmissionBinding",
    ADMISSION_PREFIX + "inspect": "AdminMemberAdmissionReceipt",
    ADMISSION_PREFIX + "self": "AdminMemberAdmissionSelf",
}
ADMISSION_PATHS = set(ADMISSION_REQUESTS) | set(ADMISSION_RESPONSES)
ADMISSION_FIELDS = {
    "AdminMemberAdmissionRequest": {"group", "target", "role"},
    "AdminMemberAdmissionReceiptId": {"id"},
    "AdminMemberAdmissionBinding": {"id", "group", "requester", "target", "role"},
    "AdminMemberAdmissionAcceptance": {"binding", "approver"},
    "AdminMemberAdmissionReceipt": {"binding", "approver", "state"},
    "AdminMemberAdmissionSelf": {"id"},
}
ADMISSION_REQUIRED = {name: fields - ({"approver"} if name == "AdminMemberAdmissionReceipt" else set())
                      for name, fields in ADMISSION_FIELDS.items()}
GET_PATHS |= set(MANAGEMENT_READS)
POST_PATHS = AUTH_POST_PATHS | set(ENROLLMENT_REQUESTS) | set(MANAGEMENT_WRITES) | ADMISSION_PATHS
EXPECTED_METHODS = {
    **{path: "get" for path in GET_PATHS},
    **{path: "post" for path in POST_PATHS},
}
SESSION_SECURITY_PATHS = GET_PATHS - {"/api/v1/auth/csrf"} | {"/api/v1/auth/logout"} | set(ENROLLMENT_REQUESTS) | set(MANAGEMENT_WRITES) | ADMISSION_PATHS
EXPECTED_FIELDS = {
    "device_id", "group_id", "group_name", "label", "enrollment_state",
    "last_seen_at", "heartbeat_received_at", "agent_version",
    "queue_count", "queue_bytes", "os_family", "os_name", "os_version", "cpu_model",
    "memory_total_bytes", "inventory_received_at", "connectivity_status", "inventory", "data_gap_status",
    "host_metrics",
}
METRIC_FIELDS = {
    "source", "sampled_at", "received_at", "freshness", "cpu_usage_percent",
    "memory_used_bytes", "uptime_seconds", "system_volume_free_bytes",
}
ASSET_FIELDS = {
    "DeviceAssetDetail": {"source", "revision", "observed_at", "received_at",
        "manufacturer", "model", "cpu_arch", "physical_cores", "logical_cores",
        "os_family", "os_build", "kernel_release", "os_arch", "hardware_state",
        "manufacturer_state", "desktop_state", "operational"},
    "DeviceOperationalAssetDetail": {"volume_state", "network_state", "volumes", "interfaces"},
    "DeviceAssetVolume": {"key", "mount_point", "filesystem", "total_bytes", "free_bytes", "is_system"},
    "DeviceAssetInterface": {"key", "name", "kind", "link_state", "is_virtual", "address_count"},
}
PAGE_FIELDS = {"items", "next_cursor"}
SESSION_FIELDS = {"login"}
CSRF_FIELDS = {"csrfToken"}
OVERVIEW_FIELDS = {
    "as_of", "total", "online", "stale", "offline", "revoked", "pending", "retired",
}

# These fields are emitted on every successful response, including a truly
# empty authorized device page. Sparse DTOs would make Orval silently mark
# them optional and let the UI misinterpret malformed JSON as "no devices".
# Heartbeat/inventory evidence and next_cursor may genuinely be absent/null.
REQUIRED_HEALTH_FIELDS = {
    "device_id", "group_id", "group_name", "label", "enrollment_state",
}
ENROLLMENT_FIELDS = {
    "EnrollmentGroup": {"id", "name"},
    "EnrollmentPending": {"deviceId", "groupId", "groupName"},
    "EnrollmentSelection": {"groups", "pending", "groupsTruncated", "pendingTruncated"},
    "EnrollmentIssueRequest": {"group_id"},
    "EnrollmentIssueReceipt": {"token_id", "token", "policy_notice_version", "expires_in_seconds"},
    "EnrollmentCsrReview": {"deviceId", "groupId", "publicPem", "csrSha256", "spkiSha256"},
    "EnrollmentCertificateRequest": {"csr_sha256", "certificate_chain_pem"},
    "EnrollmentCertificateReceipt": {"deviceId", "fingerprint", "expiresAt"},
}
REQUIRED_FIELDS_BY_SCHEMA = {
    **ENROLLMENT_FIELDS,
    **MANAGEMENT_REQUIRED,
    **ADMISSION_REQUIRED,
    "DeviceHealthSummary": REQUIRED_HEALTH_FIELDS,
    "ScopedDeviceDirectoryPage": {"items"},
    "ScopedMonitoringOverview": OVERVIEW_FIELDS,
    "ConsoleSessionInfo": SESSION_FIELDS,
    "ConsoleCsrfToken": CSRF_FIELDS,
}


def required_fields_errors(schema: object, name: str) -> list[str]:
    if not isinstance(schema, dict):
        return [f"Missing generated {name} schema"]
    required = schema.get("required")
    if (not isinstance(required, list)
            or not all(isinstance(field, str) for field in required)
            or len(required) != len(set(required))):
        return [f"Missing or duplicate required fields in {name}"]
    expected = REQUIRED_FIELDS_BY_SCHEMA[name]
    if set(required) != expected:
        return [f"Incorrect required fields in {name}: expected {sorted(expected)}"]
    return []


def has_external_reference(value: object) -> bool:
    """OpenAPI generation is offline and self-contained, never a ref fetcher."""
    if isinstance(value, dict):
        return any(
            (key in {"$ref", "$dynamicRef"} and
             (not isinstance(item, str) or not item.startswith("#/")))
            or has_external_reference(item)
            for key, item in value.items()
        )
    if isinstance(value, list):
        return any(has_external_reference(item) for item in value)
    return False


def validate(spec: object) -> list[str]:
    errors = []
    if not isinstance(spec, dict):
        return ["Generated OpenAPI root is not an object"]

    if has_external_reference(spec):
        errors.append("OpenAPI references must be internal document pointers")
    if not str(spec.get("openapi", "")).startswith("3."):
        errors.append("Expected generated OpenAPI 3.x version")
    paths = spec.get("paths")
    if not isinstance(paths, dict):
        return errors + ["OpenAPI paths absent"]
    if set(paths) != set(EXPECTED_METHODS):
        errors.append("OpenAPI paths changed or include unauthorized routes")

    for path, verb in EXPECTED_METHODS.items():
        entry = paths.get(path)
        if not isinstance(entry, dict):
            errors.append(f"Missing generated route {path}")
            continue
        verbs = {key.lower() for key in entry if key.lower() in
                 {"get", "post", "put", "patch", "delete", "head", "options", "trace"}}
        if verbs != {verb}:
            errors.append(f"Only {verb.upper()} is allowed in contract: {path}")
        op = entry.get(verb, {})
        if not isinstance(op, dict):
            errors.append(f"Invalid {verb.upper()} operation: {path}")
            continue
        security = op.get("security", spec.get("security", []))
        requires_cookie = path in SESSION_SECURITY_PATHS
        # Security arrays are OR alternatives. Merely containing a cookie
        # requirement is insufficient: an empty alternative permits anonymity.
        if requires_cookie and security != [{"consoleSession": []}]:
            errors.append(f"Missing or nonexclusive consoleSession authentication: {path}")
        if not requires_cookie and security:
            errors.append(f"Pre-login CSRF/login route must not require a session: {path}")
        expected_status = "201" if path in ENROLLMENT_REQUESTS else ("200" if path in ADMISSION_RESPONSES else ("204" if verb == "post" else "200"))
        response = op.get("responses", {}).get(expected_status, {})
        if not isinstance(response, dict) or not response:
            errors.append(f"Missing {expected_status} success response: {path}")
            continue
        if path in ENROLLMENT_RESPONSES:
            schema = response.get("content", {}).get("application/json", {}).get("schema")
            if schema != {"$ref": "#/components/schemas/" + ENROLLMENT_RESPONSES[path]}:
                errors.append(f"Wrong enrollment response schema: {path}")
            for code in (("400", "401", "403", "404", "413", "429")
                         if verb == "post" else (("400", "401", "403", "404", "429")
                                                   if path == SELECTION_PATH else ("401", "403", "404", "429"))):
                denial = op.get("responses", {}).get(code)
                if not isinstance(denial, dict) or denial.get("content"):
                    errors.append(f"Missing empty denial {code}: {path}")
            if any(isinstance(p, dict) and p.get("in") == "query"
                   for p in op.get("parameters", [])):
                errors.append(f"Enrollment does not accept URL query parameters: {path}")
            cursor_params = [p for p in op.get("parameters", []) if isinstance(p, dict)
                             and p.get("in") == "header" and p.get("name") in SELECTION_CURSORS]
            if path == SELECTION_PATH:
                if (len(cursor_params) != 2 or {p["name"] for p in cursor_params} != SELECTION_CURSORS
                        or any(p.get("required", False) or p.get("schema", {}).get("format") != "uuid"
                               for p in cursor_params)):
                    errors.append("Selection requires exactly two optional UUID cursor headers")
            elif cursor_params:
                errors.append(f"Cursor headers are selection-only: {path}")
        elif path in ADMISSION_PATHS:
            params = op.get("parameters", [])
            expected_headers = {"Origin", "X-CSRF-TOKEN", "X-Lanveriq-Confirm-Member-Admission"}
            if (len(params) != 3 or {p.get("name") for p in params} != expected_headers
                    or any(p.get("in") != "header" or p.get("required") is not True
                           or p.get("schema", {}).get("type") != "string" for p in params)):
                errors.append(f"Admission requires exactly three confirmation headers: {path}")
            confirmation = next((p for p in params if p.get("name") == "X-Lanveriq-Confirm-Member-Admission"), {})
            if confirmation.get("schema", {}).get("enum") != [path.rsplit("/", 1)[-1]]:
                errors.append(f"Admission confirmation action changed: {path}")
            if path in ADMISSION_RESPONSES:
                schema = response.get("content", {}).get("application/json", {}).get("schema")
                if schema != {"$ref": "#/components/schemas/" + ADMISSION_RESPONSES[path]}:
                    errors.append(f"Admission response schema changed: {path}")
            elif response.get("content"):
                errors.append(f"Admission mutation must have empty success response: {path}")
            for code in ("400", "401", "403", "429"):
                denial = op.get("responses", {}).get(code)
                if not isinstance(denial, dict) or denial.get("content"):
                    errors.append(f"Missing empty admission denial {code}: {path}")
        elif path in MANAGEMENT_READS or path in MANAGEMENT_WRITES:
            params = op.get("parameters", [])
            headers = [p for p in params if isinstance(p, dict) and p.get("in") == "header"]
            queries = [p for p in params if isinstance(p, dict) and p.get("in") == "query"]
            expected_headers = ({"Origin", "X-CSRF-TOKEN"} | MANAGEMENT_WRITES[path]
                                if verb == "post" else
                                ({"X-Lanveriq-Audit-Read"} if path.endswith("/audit") else set()))
            if (len(headers) != len(expected_headers) or
                    {p.get("name") for p in headers} != expected_headers or
                    any(p.get("required") is not True or
                        p.get("schema", {}).get("type") != "string"
                        for p in headers)):
                errors.append(f"Management header contract drift: {path}")
            if verb == "get":
                page_name, _ = MANAGEMENT_READS[path]
                schema = response.get("content", {}).get("application/json", {}).get("schema")
                if schema != {"$ref": "#/components/schemas/" + page_name}:
                    errors.append(f"Wrong management page schema: {path}")
                if (len(queries) != 2 or {p.get("name") for p in queries} != {"cursor", "limit"}
                        or any(p.get("required", False) for p in queries)):
                    errors.append(f"Management keyset parameters changed: {path}")
            elif queries or response.get("content"):
                errors.append(f"Management writes must have no query or success payload: {path}")
            for code in (("400", "401", "403", "429") if path == MANAGEMENT_SESSIONS
                         else ("400", "401", "403")):
                denial = op.get("responses", {}).get(code)
                if not isinstance(denial, dict) or denial.get("content"):
                    errors.append(f"Missing empty management denial {code}: {path}")
        elif path == NETWORK_PATH:
            schema = response.get("content", {}).get("application/json", {}).get("schema")
            if schema != {"$ref": "#/components/schemas/RestrictedNetworkDetail"}:
                errors.append("Wrong restricted network response schema")
            for code in ("400", "401", "403", "404"):
                denial = op.get("responses", {}).get(code)
                if not isinstance(denial, dict) or denial.get("content"):
                    errors.append("Missing empty network denial " + code)
            params = op.get("parameters", [])
            headers = [p for p in params if isinstance(p, dict) and p.get("in") == "header"]
            if (len(headers) != 1 or headers[0].get("name") != "X-Lanveriq-Asset-Read"
                    or headers[0].get("required") is not True
                    or any(isinstance(p, dict) and p.get("in") == "query" for p in params)):
                errors.append("Restricted read requires exactly one explicit header and no query")
        elif verb == "get":
            schema = response.get("content", {}).get("application/json", {}).get("schema")
            if not isinstance(schema, dict):
                errors.append(f"Missing generated 200 application/json schema: {path}")
        elif response.get("content"):
            errors.append(f"Authentication {verb.upper()} must have no success body: {path}")
        if verb == "post":
            params = op.get("parameters", [])
            if not isinstance(params, list):
                params = []
            for name in ("Origin", "X-CSRF-TOKEN"):
                matches = [parameter for parameter in params
                           if isinstance(parameter, dict)
                           and parameter.get("in") == "header"
                           and parameter.get("name") == name
                           and parameter.get("required") is True]
                if len(matches) != 1:
                    errors.append(f"Missing mandatory header {name}: {path}")
            request = op.get("requestBody")
            if path == "/api/v1/auth/login":
                form = (request or {}).get("content", {}).get(
                    "application/x-www-form-urlencoded", {}).get("schema", {})
                properties = form.get("properties") if isinstance(form, dict) else None
                required = form.get("required", []) if isinstance(form, dict) else []
                if (not isinstance(properties, dict)
                        or set(properties) != {"username", "password"}
                        or set(required) != {"username", "password"}
                        or request.get("required") is not True):
                    errors.append("Login must require exactly two form fields, no URL secrets")
            elif path in ENROLLMENT_REQUESTS:
                body = (request or {}).get("content", {}).get("application/json", {}).get("schema")
                if (not request or request.get("required") is not True
                        or body != {"$ref": "#/components/schemas/" + ENROLLMENT_REQUESTS[path]}):
                    errors.append(f"Missing exact enrollment request schema: {path}")
            elif path in ADMISSION_REQUESTS:
                content = (request or {}).get("content", {})
                body = content.get("application/json", {}).get("schema")
                if (not request or request.get("required") is not True or set(content) != {"application/json"}
                        or body != {"$ref": "#/components/schemas/" + ADMISSION_REQUESTS[path]}):
                    errors.append(f"Admission request body changed: {path}")
            elif path == MANAGEMENT_RENAME:
                content = (request or {}).get("content", {})
                schema = content.get("text/plain", {}).get("schema", {})
                if (not request or request.get("required") is not True or
                        set(content) != {"text/plain"} or schema.get("type") != "string" or
                        schema.get("minLength") != 1 or schema.get("maxLength") != 120):
                    errors.append("Rename requires a bounded text/plain body")
            elif request:
                errors.append(f"Unexpected request body: {path}")

    schemes = spec.get("components", {}).get("securitySchemes", {})
    cookie = schemes.get("consoleSession") if isinstance(schemes, dict) else None
    if not (isinstance(cookie, dict) and cookie.get("type") == "apiKey"
            and cookie.get("in") == "cookie"
            and cookie.get("name") == "__Host-lanveriq-session"):
        errors.append("Missing exact secure console cookie declaration")

    schemas = spec.get("components", {}).get("schemas", {})
    if not isinstance(schemas, dict):
        return errors + ["Missing generated schema components"]
    item = schemas.get("DeviceHealthSummary")
    page = schemas.get("ScopedDeviceDirectoryPage")
    if not isinstance(item, dict):
        errors.append("Missing generated DeviceHealthSummary record")
    else:
        fields = item.get("properties", {})
        if not isinstance(fields, dict) or set(fields) != EXPECTED_FIELDS:
            errors.append("Device health projection fields drifted or leaked sensitive data")
        else:
            metric_ref = fields["host_metrics"]
            if (not isinstance(metric_ref, dict)
                    or metric_ref.get("$ref") != "#/components/schemas/DeviceHostMetricDetail"):
                errors.append("Wrong host metric detail reference")
    metric = schemas.get("DeviceHostMetricDetail")
    metric_fields = metric.get("properties", {}) if isinstance(metric, dict) else {}
    if not isinstance(metric_fields, dict) or set(metric_fields) != METRIC_FIELDS:
        errors.append("Host metric detail whitelist changed")
    else:
        for name in METRIC_FIELDS:
            expected_type = "integer" if name == "cpu_usage_percent" else "string"
            field = metric_fields[name]
            if not isinstance(field, dict) or field.get("type") != expected_type:
                errors.append("Wrong host metric wire type: " + name)
        if set(metric_fields.get("freshness", {}).get("enum", [])) != {"fresh", "stale"}:
            errors.append("Wrong host metric freshness states")
    if not isinstance(page, dict):
        errors.append("Missing generated ScopedDeviceDirectoryPage record")
    else:
        fields = page.get("properties", {})
        if not isinstance(fields, dict) or set(fields) != PAGE_FIELDS:
            errors.append("Device directory page fields drifted")
        elif not isinstance(fields["items"], dict) or not isinstance(
                fields["next_cursor"], dict):
            errors.append("Missing typed page members")

    csrf = schemas.get("ConsoleCsrfToken")
    if not isinstance(csrf, dict) or not isinstance(
            csrf.get("properties"), dict) or set(
                csrf["properties"]) != CSRF_FIELDS:
        errors.append("CSRF bootstrap must expose only csrfToken")

    session = schemas.get("ConsoleSessionInfo")
    if not isinstance(session, dict) or not isinstance(
            session.get("properties"), dict) or set(
                session["properties"]) != SESSION_FIELDS:
        errors.append("Session response must reveal only normalized login")

    overview = schemas.get("ScopedMonitoringOverview")
    if not isinstance(overview, dict) or not isinstance(
            overview.get("properties"), dict) or set(
                overview["properties"]) != OVERVIEW_FIELDS:
        errors.append("Monitoring overview fields drifted or leaked sensitive data")

    # Restricted schemas must be unreachable from all other routes/models.
    restricted_refs = {"#/components/schemas/" + name for name in NETWORK_FIELDS}
    def references_restricted(value):
        if isinstance(value, dict):
            return any((key == "$ref" and isinstance(item, str) and item in restricted_refs)
                       or references_restricted(item) for key, item in value.items())
        if isinstance(value, list):
            return any(references_restricted(item) for item in value)
        return False
    for path, operation in paths.items():
        if path != NETWORK_PATH and references_restricted(operation):
            errors.append("Restricted network reference leaked into another route")
    for name, schema in schemas.items():
        if name not in NETWORK_FIELDS and references_restricted(schema):
            errors.append("Restricted network reference leaked into another model")
        if name not in NETWORK_FIELDS and isinstance(schema, dict):
            if {"mac_address", "ip", "ip_address"} & set(schema.get("properties", {})):
                errors.append("Raw network field leaked outside restricted model")
    for name, expected in NETWORK_FIELDS.items():
        schema = schemas.get(name, {})
        fields = schema.get("properties", {}) if isinstance(schema, dict) else {}
        if not isinstance(fields, dict) or set(fields) != expected:
            errors.append("Restricted network model whitelist changed: " + name)
    for parent, field, child in (
            ("RestrictedNetworkDetail", "interfaces", "RestrictedNetworkInterface"),
            ("RestrictedNetworkInterface", "addresses", "RestrictedNetworkAddress")):
        items = schemas.get(parent, {}).get("properties", {}).get(field, {}).get("items")
        if items != {"$ref": "#/components/schemas/" + child}:
            errors.append("Wrong restricted network child model: " + field)
    for name, expected in ASSET_FIELDS.items():
        schema = schemas.get(name, {})
        fields = schema.get("properties", {}) if isinstance(schema, dict) else {}
        if not isinstance(fields, dict) or set(fields) != expected:
            errors.append(f"Asset detail whitelist changed: {name}")
    for name, expected in ENROLLMENT_FIELDS.items():
        schema = schemas.get(name, {})
        fields = schema.get("properties", {}) if isinstance(schema, dict) else {}
        if not isinstance(fields, dict) or set(fields) != expected:
            errors.append(f"Enrollment wire projection changed: {name}")
    for name, expected in MANAGEMENT_FIELDS.items():
        schema = schemas.get(name, {})
        fields = schema.get("properties", {}) if isinstance(schema, dict) else {}
        if not isinstance(fields, dict) or set(fields) != expected:
            errors.append(f"Management projection changed: {name}")
    for name, expected in ADMISSION_FIELDS.items():
        schema = schemas.get(name, {})
        fields = schema.get("properties", {}) if isinstance(schema, dict) else {}
        if not isinstance(fields, dict) or set(fields) != expected:
            errors.append(f"Admission projection changed: {name}")
            continue
        for field in expected - {"role", "state", "binding"}:
            if fields[field].get("format") != "uuid":
                errors.append(f"Admission identity must be UUID: {name}.{field}")
        if "binding" in expected and fields["binding"] != {"$ref": "#/components/schemas/AdminMemberAdmissionBinding"}:
            errors.append(f"Admission binding reference changed: {name}")
        if "role" in expected and set(fields["role"].get("enum", [])) != {"it_operator", "security_auditor"}:
            errors.append(f"Admission role expanded: {name}")
        if "state" in expected and set(fields["state"].get("enum", [])) != {"pending", "approved", "consumed", "revoked", "expired"}:
            errors.append(f"Admission state changed: {name}")
    for page_name, child in MANAGEMENT_READS.values():
        items = schemas.get(page_name, {}).get("properties", {}).get("items", {}).get("items")
        if items != {"$ref": "#/components/schemas/" + child}:
            errors.append(f"Wrong management page item model: {page_name}")
    for name in REQUIRED_FIELDS_BY_SCHEMA:
        errors.extend(required_fields_errors(schemas.get(name), name))

    return errors


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: verify-generated-openapi.py <Springdoc openapi.json>",
              file=sys.stderr)
        return 2
    source = Path(sys.argv[1])
    try:
        spec = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as error:
        print("OPENAPI CONTRACT BLOCKED: unreadable or invalid Springdoc JSON",
              file=sys.stderr)
        return 1
    errors = validate(spec)
    for error in errors:
        print("OPENAPI CONTRACT BLOCKED: " + error, file=sys.stderr)
    if errors:
        return 1
    print(f"Source-generated Springdoc console contract verified: {len(GET_PATHS)} GETs,"
          f" {len(POST_PATHS)} POSTs, strict session/enrollment/management wire schemas.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
