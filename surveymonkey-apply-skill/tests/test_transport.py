import io
import http.client
import json
import stat
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from smapply_cli.config import Profile  # noqa: E402
from smapply_cli.errors import ApiError, CliError  # noqa: E402
from smapply_cli.transport import (  # noqa: E402
    ApiClient,
    ApiResponse,
    paginate,
    response_payload,
    write_response_file,
)


class FakeResponse:
    def __init__(self, status, body, headers=None):
        self.status = status
        self._body = body
        self._stream = io.BytesIO(body)
        self.headers = headers or {"Content-Type": "application/json"}

    def read(self, size=-1):
        return self._stream.read(size)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class BrokenBodyResponse(FakeResponse):
    def read(self, size=-1):
        raise http.client.IncompleteRead(b"partial", 20)


class SequenceOpener:
    def __init__(self, actions):
        self.actions = list(actions)
        self.requests = []

    def __call__(self, request, timeout):
        self.requests.append((request, timeout))
        action = self.actions.pop(0)
        if isinstance(action, Exception):
            raise action
        return action


def http_error(status, body=b'{}', headers=None):
    return urllib.error.HTTPError(
        "https://tenant.smapply.io/api/programs/",
        status,
        "error",
        headers or {"Content-Type": "application/json"},
        io.BytesIO(body),
    )


class TransportTests(unittest.TestCase):
    def profile(self):
        return Profile(
            name="default",
            server="https://tenant.smapply.io",
            access_token="top-secret",
        )

    def test_request_encodes_query_json_and_bearer_header(self):
        opener = SequenceOpener([FakeResponse(200, b'{"results": []}')])
        client = ApiClient(self.profile(), opener=opener)
        response = client.request(
            "GET",
            "/api/programs/",
            query={"per_page": 20, "id": [1, 2]},
            extra_headers={"apply-automations": "full"},
        )
        request = opener.requests[0][0]
        self.assertEqual(request.get_header("Authorization"), "Bearer top-secret")
        self.assertEqual(request.get_header("Apply-automations"), "full")
        self.assertIn("per_page=20", request.full_url)
        self.assertIn("id=1", request.full_url)
        self.assertEqual(response_payload(response)["data"], {"results": []})

    def test_transport_enforces_encoded_query_limit(self):
        client = ApiClient(self.profile(), opener=SequenceOpener([]))
        with self.assertRaises(CliError) as caught:
            client.request("GET", "/api/programs/", query={"title": "x" * (33 * 1024)})
        self.assertEqual(caught.exception.payload["error"]["code"], "invalid_query")

    def test_explicit_json_null_is_sent_as_null(self):
        opener = SequenceOpener([FakeResponse(200, b'{}')])
        client = ApiClient(self.profile(), opener=opener)
        client.request("PATCH", "/api/applications/7/", json_body=None)
        self.assertEqual(opener.requests[0][0].data, b"null")
        self.assertEqual(
            opener.requests[0][0].get_header("Content-type"), "application/json"
        )

    def test_get_retries_429_but_post_does_not(self):
        opener = SequenceOpener(
            [
                http_error(429, headers={"Retry-After": "0"}),
                FakeResponse(200, b'[]'),
            ]
        )
        client = ApiClient(self.profile(), opener=opener, sleeper=lambda _value: None)
        self.assertEqual(client.request("GET", "/api/programs/").status, 200)
        self.assertEqual(len(opener.requests), 2)

        post_opener = SequenceOpener([http_error(429), FakeResponse(201, b'{}')])
        post_client = ApiClient(
            self.profile(), opener=post_opener, sleeper=lambda _value: None
        )
        with self.assertRaises(ApiError):
            post_client.request("POST", "/api/programs/", json_body={})
        self.assertEqual(len(post_opener.requests), 1)

    def test_incomplete_response_retries_get_but_marks_patch_ambiguous(self):
        get_opener = SequenceOpener(
            [BrokenBodyResponse(200, b""), FakeResponse(200, b"[]")]
        )
        client = ApiClient(
            self.profile(), opener=get_opener, sleeper=lambda _value: None
        )
        self.assertEqual(client.request("GET", "/api/programs/").status, 200)
        self.assertEqual(len(get_opener.requests), 2)

        patch_opener = SequenceOpener([BrokenBodyResponse(200, b"")])
        patch_client = ApiClient(self.profile(), opener=patch_opener)
        with self.assertRaises(ApiError) as caught:
            patch_client.request(
                "PATCH", "/api/applications/7/", json_body={"title": "x"}
            )
        details = caught.exception.payload["error"]["details"]
        self.assertTrue(details["outcome_unknown"])
        self.assertTrue(details["response_body_incomplete"])
        self.assertEqual(len(patch_opener.requests), 1)

    def test_pagination_follows_same_origin_next(self):
        first = {
            "results": [{"id": 1}],
            "next": "https://tenant.smapply.io/api/programs/?page=2",
            "previous": None,
            "per_page": 1,
            "count": 2,
            "filters_applied": {"name": "Test"},
            "future_envelope_field": {"kept": True},
        }
        second = {
            "results": [{"id": 2}],
            "next": None,
            "previous": "https://tenant.smapply.io/api/programs/",
            "per_page": 1,
            "count": 2,
            "filters_applied": {"name": "Test"},
        }
        opener = SequenceOpener(
            [
                FakeResponse(200, json.dumps(first).encode()),
                FakeResponse(200, json.dumps(second).encode()),
            ]
        )
        result = paginate(ApiClient(self.profile(), opener=opener), "/api/programs/")
        self.assertEqual(result["results"], [{"id": 1}, {"id": 2}])
        self.assertEqual(result["pagination"]["pages"], 2)
        self.assertEqual(len(result["page_metadata"]), 2)
        self.assertEqual(result["page_metadata"][0]["count"], 2)
        self.assertEqual(
            result["page_metadata"][0]["filters_applied"], {"name": "Test"}
        )
        self.assertEqual(
            result["page_metadata"][0]["future_envelope_field"], {"kept": True}
        )
        self.assertNotIn("results", result["page_metadata"][0])

    def test_pagination_rejects_cross_origin_next(self):
        first = {"results": [], "next": "https://evil.example/collect", "per_page": 25}
        opener = SequenceOpener([FakeResponse(200, json.dumps(first).encode())])
        with self.assertRaises(CliError):
            paginate(ApiClient(self.profile(), opener=opener), "/api/programs/")

    def test_pagination_rejects_traversal_next(self):
        first = {
            "results": [],
            "next": "https://tenant.smapply.io/api/%2e%2e/admin/",
            "per_page": 25,
        }
        opener = SequenceOpener([FakeResponse(200, json.dumps(first).encode())])
        with self.assertRaises(CliError):
            paginate(ApiClient(self.profile(), opener=opener), "/api/programs/")

    def test_download_is_atomic_private_and_needs_force_to_replace(self):
        response = ApiResponse(
            status=200,
            method="GET",
            path="/api/reports/9/download/",
            headers={"content-type": "application/force-download"},
            body=b"report-data",
        )
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "report.csv"
            value = write_response_file(response, output)
            self.assertEqual(output.read_bytes(), b"report-data")
            self.assertEqual(stat.S_IMODE(output.stat().st_mode), 0o600)
            self.assertEqual(value["bytes"], 11)
            with self.assertRaises(CliError):
                write_response_file(response, output)
            write_response_file(
                ApiResponse(200, "GET", response.path, response.headers, b"new"),
                output,
                force=True,
            )
            self.assertEqual(output.read_bytes(), b"new")

    def test_client_download_streams_to_private_output(self):
        opener = SequenceOpener(
            [
                FakeResponse(
                    200,
                    b"streamed-report",
                    {"Content-Type": "application/force-download"},
                )
            ]
        )
        client = ApiClient(self.profile(), opener=opener)
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "report.csv"
            value = client.download(
                "/api/reports/9/download/", output, max_bytes=1024
            )
            self.assertEqual(output.read_bytes(), b"streamed-report")
            self.assertEqual(stat.S_IMODE(output.stat().st_mode), 0o600)
        self.assertEqual(value["bytes"], len(b"streamed-report"))

    def test_client_download_limit_leaves_no_output(self):
        opener = SequenceOpener([FakeResponse(200, b"too-large")])
        client = ApiClient(self.profile(), opener=opener)
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "report.csv"
            with self.assertRaises(CliError) as caught:
                client.download(
                    "/api/reports/9/download/", output, max_bytes=3
                )
            self.assertFalse(output.exists())
        self.assertEqual(caught.exception.payload["error"]["code"], "download_too_large")

    def test_invalid_json_after_successful_mutation_never_invites_replay(self):
        response = ApiResponse(
            status=200,
            method="PATCH",
            path="/api/applications/7/",
            headers={"content-type": "application/json"},
            body=b"not-json",
        )
        value = response_payload(response, mutation=True)
        self.assertTrue(value["ok"])
        self.assertTrue(value["request_succeeded"])
        self.assertIn("Do not replay", value["next"])

    def test_nonfinite_json_after_successful_mutation_never_crashes_or_invites_replay(self):
        response = ApiResponse(
            status=200,
            method="PATCH",
            path="/api/applications/7/",
            headers={"content-type": "application/json"},
            body=b'{"score":1e400}',
        )
        value = response_payload(response, mutation=True)
        self.assertTrue(value["request_succeeded"])
        self.assertIn("Do not replay", value["next"])

    def test_deep_json_after_successful_mutation_never_crashes_or_invites_replay(self):
        response = ApiResponse(
            status=200,
            method="PATCH",
            path="/api/applications/7/",
            headers={"content-type": "application/json"},
            body=("[" * 1100 + "0" + "]" * 1100).encode("ascii"),
        )
        value = response_payload(response, mutation=True)
        self.assertTrue(value["request_succeeded"])
        self.assertIn("Do not replay", value["next"])

    def test_unpaired_surrogate_response_remains_json_printable(self):
        response = ApiResponse(
            status=200,
            method="PATCH",
            path="/api/applications/7/",
            headers={"content-type": "application/json"},
            body=b'"\\ud800"',
        )
        value = response_payload(response, mutation=True)
        rendered = json.dumps(value, ensure_ascii=True, allow_nan=False)
        self.assertIn("\\ud800", rendered)

    def test_download_rejects_final_symlink_without_touching_target(self):
        response = ApiResponse(
            200,
            "GET",
            "/api/reports/9/download/",
            {"content-type": "application/force-download"},
            b"new-data",
        )
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "target.csv"
            target.write_bytes(b"original")
            link = Path(temp) / "report.csv"
            link.symlink_to(target)
            with self.assertRaises(CliError):
                write_response_file(response, link, force=True)
            self.assertEqual(target.read_bytes(), b"original")


if __name__ == "__main__":
    unittest.main()
