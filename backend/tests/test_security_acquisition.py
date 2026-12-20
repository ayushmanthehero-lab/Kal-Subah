"""Security boundaries exercised without live DNS, AWS, or external requests.

JWT checks use real ephemeral RSA signatures; only the trusted JWKS fetch is
mocked. Download checks mock sockets/HTTP at their boundary, not the validator.
"""

import asyncio
import hashlib
import os
import socket
import ssl
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException
from starlette.requests import Request

from kal_subah import acquisition, security
from kal_subah.acquisition import Download, FetchError
from kal_subah.settings import Settings


def request_with(headers):
    return Request({"type": "http", "method": "GET", "path": "/api/admin/documents",
                    "query_string": b"", "scheme": "https", "server": ("app.example", 443),
                    "headers": [(key.lower().encode(), value.encode()) for key, value in headers.items()]})


class IdentityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cls.public_key = cls.private_key.public_key()
        cls.wrong_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    def setUp(self):
        self.config = SimpleNamespace(auth_mode="cognito", aws=True, region="ap-south-1", cognito_user_pool_id="ap-south-1_TEST",
                                      cognito_client_id="expected-client", local_admin_token="local-test-token")
        self.issuer = "https://cognito-idp.ap-south-1.amazonaws.com/ap-south-1_TEST"
        now = int(time.time())
        self.claims = {"iss": self.issuer, "sub": "person-123", "iat": now - 60, "exp": now + 300,
                       "token_use": "access", "client_id": "expected-client", "cognito:groups": ["reviewers"]}

    def token(self, claims=None, **kwargs):
        return jwt.encode(claims or self.claims, kwargs.pop("key", self.private_key),
                          algorithm=kwargs.pop("algorithm", "RS256"), headers={"kid": "unit-test-key"}, **kwargs)

    def identity(self, token=None, reviewer=False, extra_headers=None, config=None):
        headers = {"authorization": "Bearer " + (token if token is not None else self.token())}
        headers.update(extra_headers or {})
        jwks_client = Mock()
        jwks_client.get_signing_key_from_jwt.return_value = SimpleNamespace(key=self.public_key)
        with patch.object(security, "settings", config or self.config), patch.object(security, "_jwks", return_value=jwks_client) as jwks:
            result = asyncio.run(security.identity(request_with(headers), reviewer=reviewer))
            if (config or self.config).aws:
                jwks.assert_called_once_with(self.issuer + "/.well-known/jwks.json")
            return result

    def assert_denied(self, expected_status, **kwargs):
        with self.assertRaises(HTTPException) as caught:
            self.identity(**kwargs)
        self.assertEqual(caught.exception.status_code, expected_status)

    def test_valid_cognito_access_token_and_reviewer_group(self):
        result = self.identity(reviewer=True)
        self.assertEqual(result["sub"], "person-123")
        self.assertEqual(result["groups"], ["reviewers"])
        self.assertFalse(result["local"])

    def test_wrong_signature_is_rejected(self):
        self.assert_denied(401, token=self.token(key=self.wrong_key))

    def test_wrong_issuer_is_rejected_even_with_a_valid_signature(self):
        self.assert_denied(401, token=self.token({**self.claims, "iss": "https://attacker.example/pool"}))

    def test_id_token_and_wrong_client_cannot_enter_private_routes(self):
        for changes in ({"token_use": "id"}, {"client_id": "another-client"}):
            with self.subTest(changes=changes):
                self.assert_denied(401, token=self.token({**self.claims, **changes}))

    def test_expired_future_issued_and_not_yet_valid_tokens_are_rejected(self):
        now = int(time.time())
        for changes in ({"exp": now - 120}, {"iat": now + 120}, {"nbf": now + 120}):
            with self.subTest(changes=changes):
                self.assert_denied(401, token=self.token({**self.claims, **changes}))

    def test_all_required_claims_are_checked(self):
        for key in ("exp", "iat", "sub", "iss", "token_use", "client_id"):
            claims = dict(self.claims)
            del claims[key]
            with self.subTest(missing=key):
                self.assert_denied(401, token=self.token(claims))

    def test_unsigned_or_symmetric_tokens_are_not_accepted_as_rsa(self):
        unsigned = jwt.encode(self.claims, None, algorithm="none")
        symmetric = jwt.encode(self.claims, b"unit-test-secret-32-bytes-minimum!!", algorithm="HS256")
        for token in (unsigned, symmetric):
            with self.subTest(token=token.split(".")[0]):
                self.assert_denied(401, token=token)

    def test_regular_account_can_read_own_routes_but_not_review(self):
        token = self.token({**self.claims, "cognito:groups": []})
        self.assertEqual(self.identity(token=token)["sub"], "person-123")
        self.assert_denied(403, token=token, reviewer=True)

    def test_string_groups_are_not_treated_as_role_membership(self):
        self.assert_denied(401, token=self.token({**self.claims, "cognito:groups": "reviewers"}), reviewer=True)

    def test_cloud_runtime_never_accepts_the_local_admin_header(self):
        with patch.object(security, "settings", self.config), patch.object(security, "_jwks") as jwks:
            with self.assertRaises(HTTPException) as caught:
                asyncio.run(security.identity(request_with({"x-local-admin": "local-test-token"}), reviewer=True))
            self.assertEqual(caught.exception.status_code, 401)
            jwks.assert_not_called()

    def test_local_runtime_requires_the_actual_local_token(self):
        config = SimpleNamespace(auth_mode="local", aws=False, local_admin_token="local-test-token")
        with patch.object(security, "settings", config):
            for headers in ({}, {"x-local-admin": "wrong"}):
                with self.subTest(headers=headers), self.assertRaises(HTTPException) as caught:
                    asyncio.run(security.identity(request_with(headers)))
                self.assertEqual(caught.exception.status_code, 401)
            result = asyncio.run(security.identity(request_with({"x-local-admin": "local-test-token"}), reviewer=True))
            self.assertEqual(result["sub"], "local-developer")
            self.assertTrue(result["local"])

    def test_lambda_detection_cannot_be_disabled_by_local_app_env(self):
        with patch.dict(os.environ, {"AWS_LAMBDA_FUNCTION_NAME": "deployed-function", "APP_ENV": "local", "ALLOW_LOCAL_AUTH": "1"}):
            self.assertTrue(Settings().aws)

    def test_verified_email_comes_from_cognito_not_a_client_claim(self):
        client = Mock()
        client.get_user.return_value = {"UserAttributes": [{"Name": "email", "Value": "verified@example.com"},
                                                         {"Name": "email_verified", "Value": "true"}]}
        with patch.dict("sys.modules", {"boto3": SimpleNamespace(client=Mock(return_value=client))}):
            result = security.verified_email({"local": False, "access_token": "access", "email": "forged@example.com"})
        self.assertEqual(result, "verified@example.com")
        client.get_user.assert_called_once_with(AccessToken="access")

    def test_unverified_email_and_local_email_requests_are_rejected(self):
        with self.assertRaises(HTTPException) as caught:
            security.verified_email({"local": True})
        self.assertEqual(caught.exception.status_code, 400)
        client = Mock()
        client.get_user.return_value = {"UserAttributes": [{"Name": "email", "Value": "person@example.com"},
                                                         {"Name": "email_verified", "Value": "false"}]}
        with patch.dict("sys.modules", {"boto3": SimpleNamespace(client=Mock(return_value=client))}), self.assertRaises(HTTPException) as caught:
            security.verified_email({"local": False, "access_token": "access"})
        self.assertEqual(caught.exception.status_code, 400)


class URLAndDNSTests(unittest.TestCase):
    def test_only_exact_registered_https_hosts_are_allowed(self):
        urls = ["http://school.example/a.pdf", "https://school.example.evil/a.pdf", "https://evil.example/a.pdf",
                "https://school.example:8443/a.pdf", "https://user:pass@school.example/a.pdf",
                "file:///etc/passwd", "https://school.example\\@evil.example/a.pdf", "https://school.example/a\nb.pdf"]
        for url in urls:
            with self.subTest(url=url), self.assertRaises(FetchError):
                acquisition.canonical_url(url, ["school.example"])

    def test_numeric_and_private_addresses_cannot_be_registered_as_url_hosts(self):
        for host in ("127.0.0.1", "169.254.169.254", "::1", "8.8.8.8"):
            url_host = f"[{host}]" if ":" in host else host
            with self.subTest(host=host), self.assertRaises(FetchError):
                acquisition.canonical_url(f"https://{url_host}/", [host])

    def test_canonicalization_preserves_path_and_query_but_removes_fragment(self):
        url = acquisition.canonical_url("https://SCHOOL.EXAMPLE.:443/path/a.pdf?revision=2#page=1", ["school.example"])
        self.assertEqual(url, "https://school.example/path/a.pdf?revision=2")

    def test_nonpublic_dns_and_mixed_answers_are_rejected(self):
        private = ["127.0.0.1", "10.0.0.1", "172.16.0.1", "192.168.0.1", "169.254.169.254", "100.64.0.1", "::1", "fe80::1", "fc00::1"]
        for address in private:
            records = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 443)),
                       (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]
            with self.subTest(address=address), patch.object(socket, "getaddrinfo", return_value=records), self.assertRaises(FetchError):
                acquisition.public_addresses("school.example")

    def test_multicast_answers_are_not_public_unicast_destinations(self):
        for address in ("224.0.0.1", "ff02::1"):
            records = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 443))]
            with self.subTest(address=address), patch.object(socket, "getaddrinfo", return_value=records), self.assertRaises(FetchError):
                acquisition.public_addresses("school.example")

    def test_dns_errors_and_empty_answers_fail_closed(self):
        with patch.object(socket, "getaddrinfo", side_effect=socket.gaierror("not found")), self.assertRaises(FetchError):
            acquisition.public_addresses("school.example")
        with patch.object(socket, "getaddrinfo", return_value=[]), self.assertRaises(FetchError):
            acquisition.public_addresses("school.example")

    def test_connect_uses_the_validated_ip_with_original_hostname_tls(self):
        connection = acquisition._PinnedHTTPS("school.example", "93.184.216.34", 5)
        raw_socket = Mock()
        tls_context = Mock()
        connection._context = tls_context
        with patch.object(socket, "create_connection", return_value=raw_socket) as connect:
            connection.connect()
        connect.assert_called_once_with(("93.184.216.34", 443), 5)
        tls_context.wrap_socket.assert_called_once_with(raw_socket, server_hostname="school.example")

    def test_tls_failure_closes_the_raw_socket(self):
        connection = acquisition._PinnedHTTPS("school.example", "93.184.216.34", 5)
        raw_socket = Mock()
        connection._context = Mock()
        connection._context.wrap_socket.side_effect = ssl.SSLError("bad certificate")
        with patch.object(socket, "create_connection", return_value=raw_socket), self.assertRaises(ssl.SSLError):
            connection.connect()
        raw_socket.close.assert_called_once()


class FakeResponse:
    def __init__(self, payload=b"A small public notice.", status=200, headers=None):
        self.payload, self.status, self.offset = payload, status, 0
        self.headers = {key.lower(): value for key, value in (headers or {"Content-Type": "text/plain"}).items()}
        self.read_count = 0

    def getheader(self, key, default=None):
        return self.headers.get(key.lower(), default)

    def read(self, size):
        self.read_count += 1
        part = self.payload[self.offset:self.offset + size]
        self.offset += len(part)
        return part


class FakeConnection:
    def __init__(self, response):
        self.response, self.sock, self.closed = response, Mock(), False
        self.request = Mock()

    def getresponse(self):
        return self.response

    def close(self):
        self.closed = True


class DownloadAndParsingTests(unittest.TestCase):
    def setUp(self):
        self.config = SimpleNamespace(max_fetch_seconds=5, max_download_bytes=32, max_document_chars=1000,
                                      max_pdf_pages=2, max_links_per_check=2)
        self.source = {"allowed_hosts": ["school.example", "documents.example"], "link_pattern": ".pdf"}
        self.connections = []

    def download(self, responses, url="https://school.example/a.pdf"):
        iterator = iter(responses)

        def factory(host, ip, timeout):
            connection = FakeConnection(next(iterator))
            self.connections.append(connection)
            self.assertIn(host, self.source["allowed_hosts"])
            self.assertEqual(ip, "93.184.216.34")
            self.assertGreater(timeout, 0)
            return connection

        with patch.object(acquisition, "public_addresses", return_value=["93.184.216.34"]), \
                patch.object(acquisition, "_PinnedHTTPS", side_effect=factory):
            return acquisition.download(url, self.source, self.config)

    def result(self, content, content_type="text/html"):
        return Download("https://school.example/notices", content, content_type, hashlib.sha256(content).hexdigest())

    def test_public_pdf_larger_than_five_mib_is_spooled_and_hashed(self):
        import tempfile
        body = b"%PDF-1.7" + b"x"*(6*1024*1024)
        self.config.max_download_bytes = 64*1024*1024
        self.config.max_fetch_seconds = 60
        result = self.download([FakeResponse(payload=body)])
        self.assertIsInstance(result.content, tempfile.SpooledTemporaryFile)
        with result.content as stream:
            self.assertEqual(result.fingerprint(),result.sha256)
            self.assertEqual(stream.read(8),b"%PDF-1.7")

    def test_success_is_hashed_and_connections_always_close(self):
        response = FakeResponse()
        result = self.download([response])
        self.assertEqual(result.content, response.payload)
        self.assertEqual(result.sha256, hashlib.sha256(response.payload).hexdigest())
        self.assertTrue(self.connections[0].closed)
        self.assertEqual(self.connections[0].request.call_args.kwargs["headers"]["Host"], "school.example")

    def test_redirect_to_another_registered_host_is_revalidated(self):
        result = self.download([FakeResponse(status=302, headers={"Location": "https://documents.example/new.pdf"}), FakeResponse()])
        self.assertEqual(result.url, "https://documents.example/new.pdf")
        self.assertTrue(all(c.closed for c in self.connections))

    def test_redirects_cannot_escape_allowlist_downgrade_or_reach_metadata(self):
        for location in ("https://evil.example/a.pdf", "http://school.example/a.pdf", "https://169.254.169.254/latest/meta-data/"):
            with self.subTest(location=location), self.assertRaises(FetchError):
                self.download([FakeResponse(status=302, headers={"Location": location})])
            self.assertTrue(self.connections[-1].closed)

    def test_redirect_chain_is_bounded(self):
        with self.assertRaises(FetchError):
            self.download([FakeResponse(status=302, headers={"Location": "/again.pdf"}) for _ in range(4)])
        self.assertEqual(len(self.connections), 4)

    def test_status_encoding_and_empty_body_are_not_accepted(self):
        cases = [FakeResponse(status=404), FakeResponse(status=206), FakeResponse(payload=b""),
                 FakeResponse(headers={"Content-Type": "text/plain", "Content-Encoding": "gzip"})]
        for response in cases:
            with self.subTest(response=response.status), self.assertRaises(FetchError):
                self.download([response])

    def test_declared_and_streamed_body_limits_are_both_enforced(self):
        advertised = FakeResponse(payload=b"small", headers={"Content-Type": "text/plain", "Content-Length": "1000"})
        with self.assertRaises(FetchError):
            self.download([advertised])
        self.assertEqual(advertised.read_count, 0)
        with self.assertRaises(FetchError):
            self.download([FakeResponse(payload=b"X" * 33)])

    def test_pdf_magic_is_recognized_but_unrelated_binary_data_is_rejected(self):
        result = self.download([FakeResponse(payload=b"%PDF-1.7\nexample", headers={"Content-Type": "application/octet-stream"})])
        self.assertEqual(result.content_type, "application/pdf")
        with self.assertRaises(FetchError):
            self.download([FakeResponse(payload=b"unrecognized", headers={"Content-Type": "application/octet-stream"})])

    def test_deadline_is_checked_before_reading_response_body(self):
        with patch.object(acquisition.time, "monotonic", side_effect=[100, 100, 106]), self.assertRaises(FetchError):
            self.download([FakeResponse()])
        self.assertTrue(self.connections[0].closed)

    def test_html_script_and_style_are_inert_and_omitted_from_evidence_text(self):
        result = self.result(b"<style>hidden style</style><script>execute bad instructions</script><p>Classes begin tomorrow.</p>")
        text, pages = acquisition.extract_text(result, self.config)
        self.assertEqual(text, "Classes begin tomorrow.")
        self.assertEqual(pages, 1)

    def test_too_much_text_is_rejected_instead_of_truncating_exceptions(self):
        with self.assertRaises(FetchError):
            acquisition.extract_text(self.result(b"a" * 1001, "text/plain"), self.config)

    def test_discovered_links_are_allowed_unique_and_canonical(self):
        html = (b'<a href="/a.pdf#page=1">Circular</a><a href="/a.pdf">Duplicate</a>'
                b'<a href="https://evil.example/b.pdf">External</a>'
                b'<a href="javascript:alert(1)">b.pdf</a>')
        self.assertEqual(acquisition.discover_links(self.result(html), self.source, self.config), ["https://school.example/a.pdf"])

    def test_empty_or_overlarge_link_discovery_cannot_claim_complete_coverage(self):
        for html in (b"<p>No matching links</p>", b'<a href="a.pdf">A</a><a href="b.pdf">B</a><a href="c.pdf">C</a>'):
            with self.subTest(html=html), self.assertRaises(FetchError):
                acquisition.discover_links(self.result(html), self.source, self.config)

    def test_regex_like_keywords_are_literal_and_do_not_execute(self):
        source = {**self.source, "link_pattern": "(a+)+$"}
        with self.assertRaises(FetchError):
            acquisition.discover_links(self.result(b'<a href="aaaaaaaaaaaaaaaaaaaaaaaa.pdf">Circular</a>'), source, self.config)

    def test_encrypted_or_overlong_pdfs_are_rejected_before_text_extraction(self):
        result = self.result(b"%PDF-1.7\nsynthetic", "application/pdf")
        encrypted = SimpleNamespace(is_encrypted=True)
        too_many = SimpleNamespace(is_encrypted=False, pages=[Mock(), Mock(), Mock()])
        for reader in (encrypted, too_many):
            with self.subTest(reader=reader), patch("pypdf.PdfReader", return_value=reader), self.assertRaises(FetchError):
                acquisition.extract_text(result, self.config)


if __name__ == "__main__":
    unittest.main()
