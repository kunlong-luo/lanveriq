"""Synthetic-only unit tests for the Springdoc JSON contract acceptance gate."""

import runpy
import tempfile
import unittest
from pathlib import Path


module = runpy.run_path(str(Path(__file__).with_name("verify-generated-openapi.py")))
validate = module["validate"]
expected = module["EXPECTED_FIELDS"]


def fixture():
    """Invented JSON purely to test this validator; NOT generated API evidence."""
    doc = {
        "openapi": "3.1.0",
        "paths": {
            path: {
                "get": {
                    "security": [{"consoleSession": []}],
                    "responses": {
                        "200": {"content": {
                            "application/json": {"schema": {
                                "$ref": "#/components/schemas/DeviceHealthSummary"
                            }}
                        }}
                    },
                }
            }
            for path in module["GET_PATHS"]
        },
        "components": {
            "securitySchemes": {"consoleSession": {
                "type": "apiKey", "in": "cookie",
                "name": "__Host-lanveriq-session",
            }},
            "schemas": {
                "DeviceHealthSummary": {
                    "type": "object",
                    "properties": {name: {"type": "string"} for name in expected},
                    "required": sorted(module["REQUIRED_HEALTH_FIELDS"]),
                },
                "ConsoleCsrfToken": {
                    "type": "object",
                    "properties": {"csrfToken": {"type": "string"}},
                    "required": ["csrfToken"],
                },
                "ConsoleSessionInfo": {
                    "type": "object",
                    "properties": {"login": {"type": "string"}},
                    "required": ["login"],
                },
                "ScopedMonitoringOverview": {
                    "type": "object",
                    "properties": {name: {"type": "integer"} for name in
                                   module["OVERVIEW_FIELDS"]},
                    "required": sorted(module["OVERVIEW_FIELDS"]),
                },
                "ScopedDeviceDirectoryPage": {
                    "type": "object",
                    "properties": {
                        "items": {"type": "array"},
                        "next_cursor": {"type": "string"},
                    },
                    "required": ["items"],
                },
            },
        },
    }
    csrf = doc["paths"]["/api/v1/auth/csrf"]["get"]
    csrf["security"] = []
    csrf["responses"]["200"]["content"]["application/json"]["schema"] = {
        "$ref": "#/components/schemas/ConsoleCsrfToken",
    }
    header = lambda name: {"in": "header", "name": name, "required": True,
                           "schema": {"type": "string"}}
    form = {
        "type": "object",
        "required": ["username", "password"],
        "properties": {"username": {"type": "string"},
                       "password": {"type": "string", "format": "password"}},
    }
    doc["paths"]["/api/v1/auth/login"] = {"post": {
        "security": [],
        "parameters": [header("Origin"), header("X-CSRF-TOKEN")],
        "requestBody": {"required": True, "content": {
            "application/x-www-form-urlencoded": {"schema": form}}},
        "responses": {"204": {"description": "Login success"}},
    }}
    doc["paths"]["/api/v1/auth/logout"] = {"post": {
        "security": [{"consoleSession": []}],
        "parameters": [header("Origin"), header("X-CSRF-TOKEN")],
        "responses": {"204": {"description": "Logout success"}},
    }}
    doc["components"]["schemas"]["DeviceHealthSummary"]["properties"]["host_metrics"] = {
        "$ref": "#/components/schemas/DeviceHostMetricDetail",
    }
    doc["components"]["schemas"]["DeviceHostMetricDetail"] = {
        "type": "object",
        "properties": {field: {"type": "integer" if field == "cpu_usage_percent" else "string"}
                       for field in module["METRIC_FIELDS"]},
    }
    doc["components"]["schemas"]["DeviceHostMetricDetail"]["properties"]["freshness"]["enum"] = [
        "fresh", "stale",
    ]
    for name, fields in module["ASSET_FIELDS"].items():
        doc["components"]["schemas"][name] = {
            "type": "object",
            "properties": {field: {"type": "string"} for field in fields},
        }
    for name, fields in module["NETWORK_FIELDS"].items():
        doc["components"]["schemas"][name] = {
            "type": "object", "properties": {field: {"type": "string"} for field in fields},
        }
    for parent, field, child in (
            ("RestrictedNetworkDetail", "interfaces", "RestrictedNetworkInterface"),
            ("RestrictedNetworkInterface", "addresses", "RestrictedNetworkAddress")):
        doc["components"]["schemas"][parent]["properties"][field] = {
            "type": "array", "items": {"$ref": "#/components/schemas/" + child}}
    network = doc["paths"][module["NETWORK_PATH"]]["get"]
    network["responses"]["200"]["content"]["application/json"]["schema"] = {
        "$ref": "#/components/schemas/RestrictedNetworkDetail"}
    for code in ("400", "401", "403", "404"):
        network["responses"][code] = {"description": "Denied"}
    network["parameters"] = [header("X-Lanveriq-Asset-Read")]
    for name, fields in module["ENROLLMENT_FIELDS"].items():
        doc["components"]["schemas"][name] = {
            "type": "object",
            "properties": {field: {"type": "string"} for field in fields},
            "required": sorted(fields),
        }
    for path, response_name in module["ENROLLMENT_RESPONSES"].items():
        post = path in module["ENROLLMENT_REQUESTS"]
        op = {"security": [{"consoleSession": []}], "responses": {
            "201" if post else "200": {"content": {"application/json": {
                "schema": {"$ref": "#/components/schemas/" + response_name}}}}}}
        for status in (("400", "401", "403", "404", "413", "429") if post
                       else (("400", "401", "403", "404", "429") if path == module["SELECTION_PATH"]
                             else ("401", "403", "404", "429"))):
            op["responses"][status] = {"description": "Denied"}
        if post:
            op["parameters"] = [header("Origin"), header("X-CSRF-TOKEN")]
            op["requestBody"] = {"required": True, "content": {"application/json": {
                "schema": {"$ref": "#/components/schemas/" + module["ENROLLMENT_REQUESTS"][path]}}}}
        if path == module["SELECTION_PATH"]:
            op["parameters"] = [{"in": "header", "name": name, "required": False,
                                 "schema": {"type": "string", "format": "uuid"}}
                                for name in sorted(module["SELECTION_CURSORS"])]
        doc["paths"][path] = {"post" if post else "get": op}
    for name, fields in module["MANAGEMENT_FIELDS"].items():
        doc["components"]["schemas"][name] = {
            "type": "object",
            "properties": {field: {"type": "string"} for field in fields},
            "required": sorted(module["MANAGEMENT_REQUIRED"][name]),
        }
    for path, (page_name, child) in module["MANAGEMENT_READS"].items():
        doc["components"]["schemas"][page_name]["properties"]["items"] = {
            "type": "array", "items": {"$ref": "#/components/schemas/" + child}}
        op = doc["paths"][path]["get"]
        op["responses"]["200"]["content"]["application/json"]["schema"] = {
            "$ref": "#/components/schemas/" + page_name}
        op["parameters"] = [{"in": "query", "name": name, "required": False}
                            for name in ("cursor", "limit")]
        if path.endswith("/audit"):
            op["parameters"].append(header("X-Lanveriq-Audit-Read"))
        for code in ("400", "401", "403"):
            op["responses"][code] = {"description": "Denied"}
    for path, headers in module["MANAGEMENT_WRITES"].items():
        op = {"security": [{"consoleSession": []}], "parameters": [
            header(name) for name in sorted(headers | {"Origin", "X-CSRF-TOKEN"})],
            "responses": {code: {"description": "Empty response"} for code in
                          ("204", "400", "401", "403")}}
        if path == module["MANAGEMENT_SESSIONS"]:
            op["responses"]["429"] = {"description": "Rate limited"}
        if path == module["MANAGEMENT_RENAME"]:
            op["requestBody"] = {"required": True, "content": {"text/plain": {
                "schema": {"type": "string", "minLength": 1, "maxLength": 120}}}}
        doc["paths"][path] = {"post": op}
    for name, fields in module["ADMISSION_FIELDS"].items():
        properties = {field: {"type": "string", "format": "uuid"} for field in fields}
        if "binding" in fields:
            properties["binding"] = {"$ref": "#/components/schemas/AdminMemberAdmissionBinding"}
        if "role" in fields:
            properties["role"] = {"type": "string", "enum": ["it_operator", "security_auditor"]}
        if "state" in fields:
            properties["state"] = {"type": "string", "enum": ["pending", "approved", "consumed", "revoked", "expired"]}
        doc["components"]["schemas"][name] = {"type": "object", "properties": properties,
                                               "required": sorted(module["ADMISSION_REQUIRED"][name])}
    for path in module["ADMISSION_PATHS"]:
        confirmation = header("X-Lanveriq-Confirm-Member-Admission")
        confirmation["schema"]["enum"] = [path.rsplit("/", 1)[-1]]
        op = {"security": [{"consoleSession": []}],
              "parameters": [header("Origin"), header("X-CSRF-TOKEN"), confirmation],
              "responses": {code: {"description": "Denied"} for code in ("400", "401", "403", "429")}}
        if path in module["ADMISSION_RESPONSES"]:
            op["responses"]["200"] = {"content": {"application/json": {"schema": {
                "$ref": "#/components/schemas/" + module["ADMISSION_RESPONSES"][path]}}}}
        else:
            op["responses"]["204"] = {"description": "Confirmed"}
        if path in module["ADMISSION_REQUESTS"]:
            op["requestBody"] = {"required": True, "content": {"application/json": {"schema": {
                "$ref": "#/components/schemas/" + module["ADMISSION_REQUESTS"][path]}}}}
        doc["paths"][path] = {"post": op}
    return doc


class ContractGateTest(unittest.TestCase):
    def test_synthetic_complete_contract_accepts(self):
        self.assertEqual([], validate(fixture()))

    def test_admission_contract_rejects_role_expansion_or_wrong_receipt(self):
        sample = fixture()
        sample["components"]["schemas"]["AdminMemberAdmissionBinding"]["properties"]["role"]["enum"].append("owner_security_admin")
        self.assertTrue(validate(sample))
        sample = fixture()
        sample["paths"][module["ADMISSION_PREFIX"] + "accept"]["post"]["requestBody"]["required"] = False
        self.assertTrue(validate(sample))
        sample = fixture()
        sample["paths"][module["ADMISSION_PREFIX"] + "inspect"]["post"]["parameters"][-1]["schema"]["enum"] = ["accept"]
        self.assertTrue(validate(sample))
        sample = fixture()
        sample["components"]["schemas"]["AdminMemberAdmissionSelf"]["properties"]["sessionVersion"] = {}
        self.assertTrue(validate(sample))

    def test_management_contract_rejects_missing_confirmation_secret_and_body_drift(self):
        for path in module["MANAGEMENT_WRITES"]:
            sample = fixture()
            sample["paths"][path]["post"]["parameters"].pop()
            self.assertTrue(validate(sample), path)
        sample = fixture()
        del sample["paths"][module["MANAGEMENT_RENAME"]]["post"]["parameters"][0]["schema"]
        self.assertTrue(validate(sample))
        sample = fixture()
        sample["components"]["schemas"]["AdminManagedMember"]["properties"]["passwordHash"] = {}
        self.assertTrue(validate(sample))
        sample = fixture()
        sample["paths"][module["MANAGEMENT_RENAME"]]["post"]["requestBody"]["required"] = False
        self.assertTrue(validate(sample))
        sample = fixture()
        sample["components"]["schemas"]["AdminManagedGroupPage"]["properties"]["items"]["items"] = {
            "$ref": "#/components/schemas/AdminManagedMember"}
        self.assertTrue(validate(sample))

    def test_restricted_network_cannot_leak_into_health_or_lose_explicit_header(self):
        sample = fixture()
        sample["paths"][module["NETWORK_PATH"]]["get"]["parameters"] = []
        self.assertTrue(validate(sample))
        sample = fixture()
        sample["components"]["schemas"]["DeviceAssetDetail"]["properties"]["operational"] = {
            "$ref": "#/components/schemas/RestrictedNetworkDetail"}
        self.assertTrue(validate(sample))
        sample = fixture()
        sample["paths"]["/api/v1/devices/{deviceId}"]["get"]["responses"]["200"]["content"][
            "application/json"]["schema"] = {"$ref": "#/components/schemas/RestrictedNetworkDetail"}
        self.assertTrue(validate(sample))

    def test_asset_detail_rejects_raw_network_field(self):
        sample = fixture()
        sample["components"]["schemas"]["DeviceAssetInterface"]["properties"]["mac_address"] = {
            "type": "string",
        }
        self.assertTrue(validate(sample))

    def test_missing_required_wire_fields_blocks_even_if_properties_exist(self):
        for name in module["REQUIRED_FIELDS_BY_SCHEMA"]:
            sample = fixture()
            sample["components"]["schemas"][name]["required"] = []
            self.assertTrue(validate(sample), f"{name} must not become optional")

            sample = fixture()
            sample["components"]["schemas"][name]["required"].append("unknown_field")
            self.assertTrue(validate(sample), f"{name} required list must be exact")

    def test_host_metric_projection_cannot_leak_or_lose_decimal_precision(self):
        for name, field in (
                ("private_path", {"type": "string"}),
                ("memory_used_bytes", {"type": "integer"}),
                ("freshness", {"type": "string", "enum": ["live"]})):
            with self.subTest(name=name):
                sample = fixture()
                sample["components"]["schemas"]["DeviceHostMetricDetail"]["properties"][name] = field
                self.assertTrue(validate(sample))
        sample = fixture()
        sample["components"]["schemas"]["DeviceHealthSummary"]["properties"]["host_metrics"] = {
            "$ref": "#/components/schemas/RestrictedNetworkDetail",
        }
        self.assertTrue(validate(sample))

    def test_nullable_health_evidence_and_cursor_must_remain_optional(self):
        sample = fixture()
        sample["components"]["schemas"]["DeviceHealthSummary"]["required"].append(
            "heartbeat_received_at")
        self.assertTrue(validate(sample))
        sample = fixture()
        sample["components"]["schemas"]["ScopedDeviceDirectoryPage"]["required"].append(
            "next_cursor")
        self.assertTrue(validate(sample))

    def test_selection_cursor_contract_is_optional_and_header_only(self):
        for change in ("missing", "required", "query", "format"):
            sample = fixture()
            params = sample["paths"][module["SELECTION_PATH"]]["get"]["parameters"]
            if change == "missing":
                params.pop()
            elif change == "required":
                params[0]["required"] = True
            elif change == "query":
                params[0]["in"] = "query"
            else:
                params[0]["schema"]["format"] = "password"
            self.assertTrue(validate(sample), change)

    def test_extra_api_route_or_method_blocks(self):
        sample = fixture()
        sample["paths"]["/api/v1/devices"]["post"] = {}
        self.assertTrue(validate(sample))
        sample = fixture()
        sample["paths"]["/api/v1/devices/enroll"] = {"get": {}}
        self.assertTrue(validate(sample))

    def test_cookie_is_the_only_security_alternative(self):
        for alternative in ([{"consoleSession": []}, {}],
                            [{"consoleSession": []}, {"other": []}],
                            [{"consoleSession": [], "other": []}],
                            [{"consoleSession": ["unexpected-scope"]}]):
            with self.subTest(alternative=alternative):
                sample = fixture()
                sample["paths"]["/api/v1/devices"]["get"]["security"] = alternative
                self.assertIn("Missing or nonexclusive consoleSession authentication: /api/v1/devices",
                              validate(sample))

    def test_external_reference_rejected_without_resolving(self):
        for reference in ("https://example.invalid/schema.json",
                          "../other-schema.json", "file:///tmp/schema.json", 123):
            with self.subTest(reference=reference):
                sample = fixture()
                sample["components"]["schemas"]["DeviceHealthSummary"]["properties"][
                    "device_id"] = {"$ref": reference}
                self.assertIn("OpenAPI references must be internal document pointers",
                              validate(sample))
        sample = fixture()
        sample["components"]["schemas"]["DeviceHealthSummary"]["properties"][
            "device_id"] = {"$dynamicRef": "https://example.invalid/schema"}
        self.assertIn("OpenAPI references must be internal document pointers",
                      validate(sample))

    def test_wrong_cookie_or_missing_security_blocks(self):
        sample = fixture()
        sample["components"]["securitySchemes"]["consoleSession"]["name"] = "JSESSIONID"
        self.assertTrue(validate(sample))
        sample = fixture()
        sample["paths"]["/api/v1/devices"]["get"]["security"] = []
        self.assertTrue(validate(sample))

    def test_sensitive_projection_or_missing_nullable_field_blocks(self):
        sample = fixture()
        sample["components"]["schemas"]["DeviceHealthSummary"]["properties"][
            "mac_address"] = {"type": "string"}
        self.assertTrue(validate(sample))
        sample = fixture()
        del sample["components"]["schemas"]["DeviceHealthSummary"]["properties"][
            "heartbeat_received_at"]
        self.assertTrue(validate(sample))
        sample = fixture()
        del sample["components"]["schemas"]["DeviceHealthSummary"]["properties"]["os_version"]
        self.assertTrue(validate(sample))

    def test_missing_or_sensitive_monitoring_summary_blocks(self):
        sample = fixture()
        del sample["components"]["schemas"]["ScopedMonitoringOverview"]["properties"]["pending"]
        self.assertTrue(validate(sample))
        sample = fixture()
        sample["components"]["schemas"]["ScopedMonitoringOverview"]["properties"]["employee_id"] = {"type": "string"}
        self.assertTrue(validate(sample))

    def test_session_schema_is_one_field_only(self):
        sample = fixture()
        sample["components"]["schemas"]["ConsoleSessionInfo"]["properties"][
            "session_token"] = {"type": "string"}
        self.assertTrue(validate(sample))
        sample = fixture()
        del sample["components"]["schemas"]["ConsoleSessionInfo"]["properties"]["login"]
        self.assertTrue(validate(sample))

    def test_csrf_login_and_logout_drift_is_rejected(self):
        sample = fixture()
        sample["paths"]["/api/v1/auth/login"]["post"]["requestBody"][
            "content"]["application/x-www-form-urlencoded"]["schema"][
                "properties"]["extraToken"] = {"type": "string"}
        self.assertTrue(validate(sample))

        sample = fixture()
        sample["paths"]["/api/v1/auth/logout"]["post"]["parameters"].pop()
        self.assertTrue(validate(sample))

        sample = fixture()
        sample["paths"]["/api/v1/auth/login"]["post"]["security"] = [
            {"consoleSession": []}]
        self.assertTrue(validate(sample))

        sample = fixture()
        sample["paths"]["/api/v1/auth/csrf"]["get"]["security"] = [
            {"consoleSession": []}]
        self.assertTrue(validate(sample))

        sample = fixture()
        del sample["components"]["schemas"]["ConsoleCsrfToken"][
            "properties"]["csrfToken"]
        self.assertTrue(validate(sample))

        sample = fixture()
        sample["paths"]["/api/v1/auth/logout"]["post"]["requestBody"] = {
            "content": {"application/json": {"schema": {"type": "object"}}}}
        self.assertTrue(validate(sample))

    def test_enrollment_security_status_and_exact_wire_schemas(self):
        path = "/api/v1/enrollments"
        for mutation in ("security", "headers", "success", "denial", "body", "query", "extra"):
            sample = fixture()
            op = sample["paths"][path]["post"]
            if mutation == "security":
                op["security"] = []
            elif mutation == "headers":
                op["parameters"].pop()
            elif mutation == "success":
                op["responses"]["201"]["content"]["application/json"]["schema"] = {}
            elif mutation == "denial":
                op["responses"]["404"]["content"] = {"application/json": {}}
            elif mutation == "body":
                op["requestBody"]["required"] = False
            elif mutation == "query":
                op["parameters"].append({"in": "query", "name": "token"})
            else:
                sample["components"]["schemas"]["EnrollmentCertificateRequest"]["properties"]["private_key"] = {}
            self.assertTrue(validate(sample), mutation)

    def test_invalid_or_empty_document_blocks(self):
        self.assertTrue(validate(None))
        self.assertTrue(validate({}))
        with tempfile.TemporaryDirectory() as tmp:
            self.assertFalse((Path(tmp) / "never_generated.json").exists())


if __name__ == "__main__":
    unittest.main()
