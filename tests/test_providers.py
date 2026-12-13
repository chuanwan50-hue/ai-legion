"""Offline unit tests for providers.py using stdlib unittest and mocks only.

Never calls real OS credential vaults, real networks, or real LLM services.
"""

from __future__ import annotations

import ctypes
import io
import json
from pathlib import Path
import ssl
import traceback
import unittest
from unittest import mock
import urllib.error
import urllib.request
import uuid

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
import providers


class _FakeHTTPResponse:
    """In-memory file-like HTTP response supporting chunked reads and context manager."""

    def __init__(
        self,
        body: bytes,
        status: int = 200,
        headers: dict[str, str] | None = None,
        chunk_size: int | None = None,
    ) -> None:
        self._buf = io.BytesIO(body)
        self.status = status
        self.headers = headers or {}
        self._chunk_size = chunk_size
        self.closed = False

    def getcode(self) -> int:
        return self.status

    def read(self, amt: int = -1) -> bytes:
        if self._chunk_size is not None and (amt < 0 or amt > self._chunk_size):
            amt = self._chunk_size
        return self._buf.read(amt)

    def close(self) -> None:
        self.closed = True

    def __enter__(self) -> _FakeHTTPResponse:
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()


class _FakeOpener:
    """Mock OpenerDirector recording every request without touching the network."""

    def __init__(self, outcomes: list[object]) -> None:
        self._outcomes = list(outcomes)
        self.calls: list[tuple[urllib.request.Request, float | None]] = []

    def open(self, req: urllib.request.Request, timeout: float | None = None) -> object:
        self.calls.append((req, timeout))
        if not self._outcomes:
            raise AssertionError("Unexpected extra HTTP call (retry detected)")
        outcome = self._outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


class _FakeMacVault:
    """In-memory fake Security.framework + CoreFoundation.framework for ctypes testing."""

    def __init__(self) -> None:
        self.store: dict[tuple[bytes, bytes], bytes] = {}
        self.live_item_refs: dict[int, tuple[bytes, bytes]] = {}
        self.live_content_bufs: dict[int, ctypes.Array] = {}
        self._next_handle = 0x1000
        self.force_add_status: int | None = None
        self.force_find_status: int | None = None
        self.force_modify_status: int | None = None
        self.force_delete_status: int | None = None
        self.last_captured_buf_addr: int | None = None
        self.last_captured_buf_len: int = 0

    def SecKeychainAddGenericPassword(
        self,
        keychain,
        service_len: int,
        service_name: bytes,
        account_len: int,
        account_name: bytes,
        password_len: int,
        password_data: ctypes.c_void_p,
        item_ref_out,
    ) -> int:
        assert keychain is None
        assert len(service_name) == service_len
        assert len(account_name) == account_len
        if self.force_add_status is not None:
            return self.force_add_status
        key = (service_name, account_name)
        if key in self.store:
            return providers._ERR_SEC_DUPLICATE_ITEM
        self.last_captured_buf_addr = password_data.value
        self.last_captured_buf_len = password_len
        self.store[key] = ctypes.string_at(password_data, password_len)
        return providers._ERR_SEC_SUCCESS

    def SecKeychainFindGenericPassword(
        self,
        keychain,
        service_len: int,
        service_name: bytes,
        account_len: int,
        account_name: bytes,
        password_len_out,
        password_data_out,
        item_ref_out,
    ) -> int:
        assert keychain is None
        assert len(service_name) == service_len
        assert len(account_name) == account_len
        if self.force_find_status is not None:
            return self.force_find_status
        key = (service_name, account_name)
        if key not in self.store:
            return providers._ERR_SEC_ITEM_NOT_FOUND
        secret = self.store[key]
        if password_len_out is not None and password_data_out is not None:
            password_len_out._obj.value = len(secret)
            if len(secret) > 0:
                buf = (ctypes.c_char * len(secret)).from_buffer_copy(secret)
                addr = ctypes.addressof(buf)
                self.live_content_bufs[addr] = buf
                password_data_out._obj.value = addr
            else:
                password_data_out._obj.value = None
        if item_ref_out is not None:
            handle = self._next_handle
            self._next_handle += 0x10
            self.live_item_refs[handle] = key
            item_ref_out._obj.value = handle
        return providers._ERR_SEC_SUCCESS

    def SecKeychainItemModifyAttributesAndData(
        self,
        item_ref: ctypes.c_void_p,
        attr_list,
        length: int,
        data: ctypes.c_void_p,
    ) -> int:
        assert attr_list is None
        if self.force_modify_status is not None:
            return self.force_modify_status
        handle = item_ref.value
        if handle not in self.live_item_refs:
            return -50
        self.last_captured_buf_addr = data.value
        self.last_captured_buf_len = length
        self.store[self.live_item_refs[handle]] = ctypes.string_at(data, length)
        return providers._ERR_SEC_SUCCESS

    def SecKeychainItemDelete(self, item_ref: ctypes.c_void_p) -> int:
        if self.force_delete_status is not None:
            return self.force_delete_status
        handle = item_ref.value
        if handle not in self.live_item_refs:
            return providers._ERR_SEC_ITEM_NOT_FOUND
        key = self.live_item_refs[handle]
        if key not in self.store:
            return providers._ERR_SEC_ITEM_NOT_FOUND
        del self.store[key]
        return providers._ERR_SEC_SUCCESS

    def SecKeychainItemFreeContent(self, attr_list, data: ctypes.c_void_p) -> int:
        assert attr_list is None
        addr = data.value
        if addr in self.live_content_bufs:
            del self.live_content_bufs[addr]
        return providers._ERR_SEC_SUCCESS

    def CFRelease(self, ref: ctypes.c_void_p) -> None:
        handle = ref.value
        if handle in self.live_item_refs:
            del self.live_item_refs[handle]


class _FakeWinVault:
    """In-memory fake advapi32.dll Credential Manager for ctypes testing."""

    def __init__(self) -> None:
        self.store: dict[str, tuple[bytes, dict[str, object]]] = {}
        self.live_allocs: dict[
            int, tuple[providers._CREDENTIALW, ctypes.Array | None]
        ] = {}
        self.last_error = 0
        self.force_write_error: int | None = None
        self.force_read_error: int | None = None
        self.force_delete_error: int | None = None

    def get_last_error(self) -> int:
        return self.last_error

    def set_last_error(self, code: int) -> None:
        self.last_error = code

    def CredWriteW(self, cred_ref, flags: int) -> int:
        assert flags == 0
        if self.force_write_error is not None:
            self.last_error = self.force_write_error
            return 0
        cred: providers._CREDENTIALW = cred_ref._obj
        size = int(cred.CredentialBlobSize)
        blob = ctypes.string_at(cred.CredentialBlob, size) if size > 0 else b""
        meta = {
            "Type": cred.Type,
            "TargetName": cred.TargetName,
            "Comment": cred.Comment,
            "Persist": cred.Persist,
            "UserName": cred.UserName,
        }
        self.store[cred.TargetName] = (blob, meta)
        return 1

    def CredReadW(
        self, target_name: str, cred_type: int, flags: int, out_ptr_ref
    ) -> int:
        assert cred_type == providers._CRED_TYPE_GENERIC
        assert flags == 0
        if self.force_read_error is not None:
            self.last_error = self.force_read_error
            return 0
        if target_name not in self.store:
            self.last_error = providers._WIN_ERROR_NOT_FOUND
            return 0
        blob, meta = self.store[target_name]
        cred = providers._CREDENTIALW()
        cred.Type = int(meta["Type"])
        cred.TargetName = str(meta["TargetName"])
        cred.UserName = str(meta["UserName"])
        cred.Persist = int(meta["Persist"])
        cred.CredentialBlobSize = len(blob)
        buf = None
        if len(blob) > 0:
            buf = (ctypes.c_ubyte * len(blob)).from_buffer_copy(blob)
            cred.CredentialBlob = buf
        addr = ctypes.addressof(cred)
        self.live_allocs[addr] = (cred, buf)
        out_ptr_ref._obj.contents = cred
        return 1

    def CredDeleteW(self, target_name: str, cred_type: int, flags: int) -> int:
        assert cred_type == providers._CRED_TYPE_GENERIC
        assert flags == 0
        if self.force_delete_error is not None:
            self.last_error = self.force_delete_error
            return 0
        if target_name not in self.store:
            self.last_error = providers._WIN_ERROR_NOT_FOUND
            return 0
        del self.store[target_name]
        return 1

    def CredFree(self, ptr: ctypes.c_void_p) -> None:
        addr = ptr.value
        if addr in self.live_allocs:
            del self.live_allocs[addr]


class TestValidate(unittest.TestCase):
    def test_valid_endpoints_normalized(self) -> None:
        cases = [
            ("openai", "https://api.openai.com/v1/", "https://api.openai.com/v1"),
            ("openai", "HTTPS://API.OpenAI.com:443/v1///", "https://api.openai.com/v1"),
            (
                "openai",
                "https://api.example.com:8443/api/v1/",
                "https://api.example.com:8443/api/v1",
            ),
            ("openai", "  http://127.0.0.1:11434/v1/  ", "http://127.0.0.1:11434/v1"),
            ("ollama", "http://LOCALHOST:11434/", "http://localhost:11434"),
            ("ollama", "http://localhost:80/", "http://localhost"),
            ("ollama", "http://[::1]:11434/", "http://[::1]:11434"),
            ("ollama", "https://[::1]:8443/ollama/", "https://[::1]:8443/ollama"),
            ("ollama", "https://ollama.example.com/", "https://ollama.example.com"),
        ]
        for kind, raw, expected in cases:
            with self.subTest(kind=kind, raw=raw):
                self.assertEqual(providers.validate(kind, raw), expected)

    def test_invalid_kind_rejected(self) -> None:
        for bad_kind in ("", "OPENAI", "anthropic", "vllm", None, 123):
            with self.subTest(kind=bad_kind):
                with self.assertRaises(ValueError):
                    providers.validate(bad_kind, "https://api.openai.com/v1")  # type: ignore[arg-type]

    def test_plaintext_restricted_to_exact_loopback(self) -> None:
        rejected = [
            "http://api.openai.com/v1",
            "http://192.168.1.10:11434",
            "http://0.0.0.0:11434",
            "http://127.0.0.2:11434",
            "http://localhost.:11434",
            "http://localhost.evil.com:11434",
            "http://[::ffff:127.0.0.1]:11434",
            "http://[0:0:0:0:0:0:0:1]:11434",
        ]
        for url in rejected:
            with self.subTest(url=url):
                with self.assertRaises(ValueError):
                    providers.validate("ollama", url)

    def test_forbidden_url_parts_and_schemes(self) -> None:
        rejected = [
            "",
            "   ",
            "ftp://127.0.0.1/v1",
            "file:///etc/passwd",
            "https://user:pass@api.openai.com/v1",
            "https://user@api.openai.com/v1",
            "https://@api.openai.com/v1",
            "https://api.openai.com/v1?api_key=abc",
            "https://api.openai.com/v1?",
            "https://api.openai.com/v1#section",
            "https://api.openai.com/v1#",
            "https://api.openai.com/v1\r\nX-Test: 1",
            "https://api.openai.com/v1 bad",
            "https://127.0.0.1\\@evil.com",
            "https://api.openai.com:0/v1",
            "https://api.openai.com:65536/v1",
            "https://api.openai.com:abc/v1",
            "https://api.openai.com:/v1",
            "https://[::1%25en0]:11434",
            "https://",
            "https://..example.com/v1",
        ]
        for url in rejected:
            with self.subTest(url=url):
                with self.assertRaises(ValueError):
                    providers.validate("openai", url)

        with self.assertRaises(ValueError):
            providers.validate("openai", None)  # type: ignore[arg-type]


class TestTLSAndRedirects(unittest.TestCase):
    def test_default_ca_used_when_present(self) -> None:
        fake_ctx = mock.MagicMock(spec=ssl.SSLContext)
        fake_ctx.cert_store_stats.return_value = {"x509_ca": 100}
        with (
            mock.patch.object(
                ssl, "create_default_context", return_value=fake_ctx
            ) as create_ctx,
            mock.patch.object(
                ssl,
                "get_default_verify_paths",
                return_value=ssl.DefaultVerifyPaths(None, None, "", "", "", ""),
            ),
        ):
            ctx = providers._build_ssl_context()
        self.assertIs(ctx, fake_ctx)
        create_ctx.assert_called_once_with()
        self.assertEqual(ctx.minimum_version, ssl.TLSVersion.TLSv1_2)
        self.assertTrue(ctx.check_hostname)
        self.assertEqual(ctx.verify_mode, ssl.CERT_REQUIRED)

    def test_fallback_to_sibling_certifi_pem(self) -> None:
        empty_ctx = mock.MagicMock(spec=ssl.SSLContext)
        empty_ctx.cert_store_stats.return_value = {"x509_ca": 0}
        bundled_ctx = mock.MagicMock(spec=ssl.SSLContext)
        bundled_ctx.cert_store_stats.return_value = {"x509_ca": 140}
        expected_ca = str(Path(providers.__file__).resolve().with_name("certifi.pem"))

        with (
            mock.patch.object(
                ssl, "create_default_context", side_effect=[empty_ctx, bundled_ctx]
            ) as create_ctx,
            mock.patch.object(
                ssl,
                "get_default_verify_paths",
                return_value=ssl.DefaultVerifyPaths(None, None, "", "", "", ""),
            ),
            mock.patch.object(Path, "is_file", return_value=True),
        ):
            ctx = providers._build_ssl_context()

        self.assertIs(ctx, bundled_ctx)
        self.assertEqual(create_ctx.call_count, 2)
        self.assertEqual(create_ctx.call_args_list[1], mock.call(cafile=expected_ca))

    def test_no_default_ca_and_no_certifi_raises(self) -> None:
        empty_ctx = mock.MagicMock(spec=ssl.SSLContext)
        empty_ctx.cert_store_stats.return_value = {"x509_ca": 0}
        with (
            mock.patch.object(ssl, "create_default_context", return_value=empty_ctx),
            mock.patch.object(
                ssl,
                "get_default_verify_paths",
                return_value=ssl.DefaultVerifyPaths(None, None, "", "", "", ""),
            ),
            mock.patch.object(Path, "is_file", return_value=False),
        ):
            with self.assertRaises(ValueError):
                providers._build_ssl_context()

    def test_invalid_sibling_certifi_raises(self) -> None:
        empty_ctx = mock.MagicMock(spec=ssl.SSLContext)
        empty_ctx.cert_store_stats.return_value = {"x509_ca": 0}
        bad_bundled_ctx = mock.MagicMock(spec=ssl.SSLContext)
        bad_bundled_ctx.cert_store_stats.return_value = {"x509_ca": 0}
        with (
            mock.patch.object(
                ssl, "create_default_context", side_effect=[empty_ctx, bad_bundled_ctx]
            ),
            mock.patch.object(
                ssl,
                "get_default_verify_paths",
                return_value=ssl.DefaultVerifyPaths(None, None, "", "", "", ""),
            ),
            mock.patch.object(Path, "is_file", return_value=True),
        ):
            with self.assertRaises(ValueError):
                providers._build_ssl_context()

    def test_no_redirect_handler_blocks_all_3xx(self) -> None:
        opener = providers._build_opener("http://127.0.0.1:11434/api/tags")
        self.assertTrue(
            any(isinstance(h, providers._NoRedirectHandler) for h in opener.handlers)
        )
        req = urllib.request.Request("http://127.0.0.1:11434/api/tags", method="GET")
        for code in (301, 302, 303, 307, 308):
            with self.subTest(code=code):
                fp = _FakeHTTPResponse(b"", status=code)
                with self.assertRaises(providers._RedirectBlockedError):
                    opener.error(
                        "http",
                        req,
                        fp,
                        code,
                        "Redirect",
                        {"Location": "https://evil.example/"},
                    )
                self.assertTrue(fp.closed)


class TestDiscover(unittest.TestCase):
    def test_openai_discover_success_and_dedup(self) -> None:
        body = json.dumps(
            {
                "object": "list",
                "data": [
                    {"id": "gpt-4o"},
                    {"id": "gpt-4o-mini"},
                    {"id": "gpt-4o"},
                    None,
                    {"id": None},
                    {"id": ""},
                    {"id": "   "},
                ],
            }
        ).encode("utf-8")
        opener = _FakeOpener([_FakeHTTPResponse(body)])
        with mock.patch.object(providers, "_build_opener", return_value=opener):
            models = providers.discover(
                "openai", "https://api.example.com/v1/", "sk-secret-1"
            )

        self.assertEqual(models, ["gpt-4o", "gpt-4o-mini"])
        self.assertEqual(len(opener.calls), 1)
        req, timeout = opener.calls[0]
        self.assertEqual(req.full_url, "https://api.example.com/v1/models")
        self.assertEqual(req.get_method(), "GET")
        self.assertEqual(req.get_header("Authorization"), "Bearer sk-secret-1")
        self.assertEqual(timeout, providers.DISCOVER_TIMEOUT)

    def test_ollama_discover_success_and_no_key_header(self) -> None:
        body = json.dumps(
            {
                "models": [
                    {"name": "qwen2.5:7b", "model": "qwen2.5:7b"},
                    {"name": None, "model": "llama3.2:latest"},
                    {"name": "   ", "model": ""},
                ]
            }
        ).encode("utf-8")
        opener = _FakeOpener([_FakeHTTPResponse(body)])
        with mock.patch.object(providers, "_build_opener", return_value=opener):
            models = providers.discover("ollama", "http://127.0.0.1:11434/", None)

        self.assertEqual(models, ["qwen2.5:7b", "llama3.2:latest"])
        req, _ = opener.calls[0]
        self.assertEqual(req.full_url, "http://127.0.0.1:11434/api/tags")
        self.assertIsNone(req.get_header("Authorization"))

    def test_discover_empty_array_and_null_list(self) -> None:
        cases = [
            ("openai", "https://api.example.com/v1", {"data": []}),
            ("openai", "https://api.example.com/v1", {"data": None}),
            ("ollama", "http://localhost:11434", {"models": []}),
            ("ollama", "http://localhost:11434", {"models": None}),
        ]
        for kind, ep, payload in cases:
            with self.subTest(kind=kind, payload=payload):
                opener = _FakeOpener(
                    [_FakeHTTPResponse(json.dumps(payload).encode("utf-8"))]
                )
                with mock.patch.object(providers, "_build_opener", return_value=opener):
                    self.assertEqual(providers.discover(kind, ep, ""), [])

    def test_discover_invalid_schemas_and_errors_raise(self) -> None:
        bad_bodies = [
            b"",
            b"not-json",
            b"null",
            b"[]",
            b"{}",
            b'{"data": "bad"}',
            b'{"data": ["not-an-object"]}',
            b"\xff\xfe",
        ]
        for body in bad_bodies:
            with self.subTest(body=body):
                opener = _FakeOpener([_FakeHTTPResponse(body)])
                with mock.patch.object(providers, "_build_opener", return_value=opener):
                    with self.assertRaises(ValueError):
                        providers.discover(
                            "openai", "https://api.example.com/v1", "sk-1"
                        )

    def test_discover_size_limit_enforced(self) -> None:
        big = b'{"data": [' + (b'{"id":"x"},' * 50) + b'{"id":"y"}]}'
        opener = _FakeOpener([_FakeHTTPResponse(big, chunk_size=16)])
        with (
            mock.patch.object(providers, "_build_opener", return_value=opener),
            mock.patch.object(providers, "MAX_DISCOVER_BYTES", 64),
        ):
            with self.assertRaises(ValueError):
                providers.discover("openai", "https://api.example.com/v1", "sk-1")


class TestComplete(unittest.TestCase):
    def test_openai_complete_payload_and_served_model(self) -> None:
        resp_body = json.dumps(
            {
                "id": "chatcmpl-1",
                "model": "gpt-4o-2024-08-06",
                "choices": [
                    {"index": 0, "message": {"role": "assistant", "content": "你好"}}
                ],
            }
        ).encode("utf-8")
        opener = _FakeOpener([_FakeHTTPResponse(resp_body)])
        with mock.patch.object(providers, "_build_opener", return_value=opener):
            out = providers.complete(
                "openai",
                "https://api.example.com/v1/",
                "sk-real-key",
                "gpt-4o",
                "请回复你好",
            )

        self.assertEqual(out, {"answer": "你好", "served": "gpt-4o-2024-08-06"})
        self.assertEqual(len(opener.calls), 1)
        req, timeout = opener.calls[0]
        self.assertEqual(req.full_url, "https://api.example.com/v1/chat/completions")
        self.assertEqual(req.get_method(), "POST")
        self.assertEqual(timeout, providers.COMPLETE_TIMEOUT)
        self.assertEqual(req.get_header("Authorization"), "Bearer sk-real-key")

        sent = json.loads(req.data.decode("utf-8"))
        self.assertEqual(sent["model"], "gpt-4o")
        self.assertEqual(sent["messages"], [{"role": "user", "content": "请回复你好"}])
        self.assertIs(sent["stream"], False)
        self.assertEqual(sent["max_tokens"], providers.MAX_OUTPUT_TOKENS)
        for forbidden in ("tools", "tool_choice", "functions", "function_call"):
            self.assertNotIn(forbidden, sent)

    def test_ollama_complete_payload_and_missing_served_model_is_empty(self) -> None:
        resp_body = json.dumps(
            {
                "message": {"role": "assistant", "content": "本地回复"},
                "done": True,
            }
        ).encode("utf-8")
        opener = _FakeOpener([_FakeHTTPResponse(resp_body)])
        with mock.patch.object(providers, "_build_opener", return_value=opener):
            out = providers.complete(
                "ollama",
                "http://[::1]:11434/",
                "",
                "qwen2.5:7b",
                "测试",
            )

        # Must NOT fall back to requested model name when response lacks "model"
        self.assertEqual(out, {"answer": "本地回复", "served": ""})
        req, timeout = opener.calls[0]
        self.assertEqual(req.full_url, "http://[::1]:11434/api/chat")
        self.assertEqual(timeout, providers.COMPLETE_TIMEOUT)
        self.assertIsNone(req.get_header("Authorization"))
        sent = json.loads(req.data.decode("utf-8"))
        self.assertEqual(sent["model"], "qwen2.5:7b")
        self.assertEqual(sent["messages"], [{"role": "user", "content": "测试"}])
        self.assertIs(sent["stream"], False)
        self.assertEqual(sent["options"], {"num_predict": providers.MAX_OUTPUT_TOKENS})
        self.assertNotIn("tools", sent)

    def test_served_empty_for_null_or_blank_model_field(self) -> None:
        for bad_model in (None, "", "   ", 42):
            with self.subTest(model_field=bad_model):
                resp_body = json.dumps(
                    {
                        "model": bad_model,
                        "choices": [{"message": {"content": "ok"}}],
                    }
                ).encode("utf-8")
                opener = _FakeOpener([_FakeHTTPResponse(resp_body)])
                with mock.patch.object(providers, "_build_opener", return_value=opener):
                    out = providers.complete(
                        "openai", "https://api.example.com/v1", "k", "req-model", "hi"
                    )
                self.assertEqual(out["served"], "")

    def test_complete_input_and_response_validation(self) -> None:
        for bad_model in ("", "   ", None):
            with self.assertRaises(ValueError):
                providers.complete(
                    "openai", "https://api.example.com/v1", "sk-1", bad_model, "hi"
                )  # type: ignore[arg-type]
        for bad_prompt in ("", "   ", None):
            with self.assertRaises(ValueError):
                providers.complete(
                    "openai", "https://api.example.com/v1", "sk-1", "gpt-4o", bad_prompt
                )  # type: ignore[arg-type]

        # OpenAI list-of-text-parts content format
        parts_body = json.dumps(
            {
                "model": "gpt-4o-mini",
                "choices": [
                    {
                        "message": {
                            "content": [
                                {"type": "text", "text": "前半段"},
                                {"type": "text", "text": "后半段"},
                            ]
                        }
                    }
                ],
            }
        ).encode("utf-8")
        opener = _FakeOpener([_FakeHTTPResponse(parts_body)])
        with mock.patch.object(providers, "_build_opener", return_value=opener):
            out = providers.complete(
                "openai", "https://api.example.com/v1", "sk-1", "gpt-4o", "hi"
            )
        self.assertEqual(out, {"answer": "前半段后半段", "served": "gpt-4o-mini"})

        # Bad OpenAI & Ollama response payloads
        bad_openai = [
            {"choices": []},
            {"choices": [{}]},
            {"choices": [{"message": {"content": None}}]},
            {"choices": [{"message": {"content": ""}}]},
        ]
        for payload in bad_openai:
            opener = _FakeOpener(
                [_FakeHTTPResponse(json.dumps(payload).encode("utf-8"))]
            )
            with mock.patch.object(providers, "_build_opener", return_value=opener):
                with self.assertRaises(ValueError):
                    providers.complete(
                        "openai", "https://api.example.com/v1", "sk-1", "m", "hi"
                    )

        bad_ollama = [
            {"error": "model not found"},
            {"message": {}},
            {"message": {"content": None}},
            {"message": {"content": ""}},
        ]
        for payload in bad_ollama:
            opener = _FakeOpener(
                [_FakeHTTPResponse(json.dumps(payload).encode("utf-8"))]
            )
            with mock.patch.object(providers, "_build_opener", return_value=opener):
                with self.assertRaises(ValueError):
                    providers.complete(
                        "ollama", "http://127.0.0.1:11434", "", "m", "hi"
                    )

    def test_no_auto_retry_on_failure(self) -> None:
        for exc in (
            TimeoutError("timed out"),
            urllib.error.HTTPError(
                "https://api.example.com/v1/chat/completions", 500, "Err", {}, None
            ),
            providers._RedirectBlockedError(),
        ):
            with self.subTest(exc=type(exc).__name__):
                opener = _FakeOpener([exc])
                with mock.patch.object(providers, "_build_opener", return_value=opener):
                    with self.assertRaises(ValueError):
                        providers.complete(
                            "openai", "https://api.example.com/v1", "sk-1", "m", "hi"
                        )
                self.assertEqual(len(opener.calls), 1)

    def test_output_length_and_byte_limits(self) -> None:
        resp_body = json.dumps(
            {"model": "m1", "choices": [{"message": {"content": "A" * 50}}]}
        ).encode("utf-8")
        opener = _FakeOpener([_FakeHTTPResponse(resp_body)])
        with (
            mock.patch.object(providers, "_build_opener", return_value=opener),
            mock.patch.object(providers, "MAX_ANSWER_CHARS", 20),
        ):
            with self.assertRaises(ValueError):
                providers.complete(
                    "openai", "https://api.example.com/v1", "sk-1", "m1", "hi"
                )

        opener2 = _FakeOpener(
            [_FakeHTTPResponse(resp_body, headers={"Content-Length": "999999"})]
        )
        with (
            mock.patch.object(providers, "_build_opener", return_value=opener2),
            mock.patch.object(providers, "MAX_COMPLETE_BYTES", 100),
        ):
            with self.assertRaises(ValueError):
                providers.complete(
                    "openai", "https://api.example.com/v1", "sk-1", "m1", "hi"
                )

    def test_secret_never_leaks_in_exceptions_or_request_params(self) -> None:
        canary = "fixture-only-743-empty-value"
        failure_cases = [
            urllib.error.HTTPError(
                f"https://api.example.com/v1/chat/completions?leak={canary}",
                401,
                f"Unauthorized key={canary}",
                {"X-Echo": canary},
                io.BytesIO(f"bad key {canary}".encode("utf-8")),
            ),
            urllib.error.URLError(f"proxy error auth={canary}"),
            ssl.SSLError(f"cert failed {canary}"),
            TimeoutError(f"timeout {canary}"),
            _FakeHTTPResponse(f"invalid json {canary}".encode("utf-8")),
            _FakeHTTPResponse(
                b"", status=302, headers={"Location": f"https://evil/{canary}"}
            ),
        ]
        for outcome in failure_cases:
            with self.subTest(outcome=type(outcome).__name__):
                opener = _FakeOpener([outcome])
                with mock.patch.object(providers, "_build_opener", return_value=opener):
                    with self.assertRaises(ValueError) as ctx:
                        providers.complete(
                            "openai",
                            "https://api.example.com/v1",
                            canary,
                            "gpt-4o",
                            "hello",
                        )
                err = ctx.exception
                formatted = "".join(
                    traceback.format_exception(type(err), err, err.__traceback__)
                )
                self.assertNotIn(canary, str(err))
                self.assertNotIn(canary, repr(err))
                self.assertNotIn(canary, formatted)
                self.assertIsNone(err.__cause__)
                req, _ = opener.calls[0]
                self.assertNotIn(canary, req.full_url)
                self.assertNotIn(canary.encode("utf-8"), req.data or b"")

        # Invalid key with CRLF must also not leak the secret
        with self.assertRaises(ValueError) as ctx:
            providers.discover(
                "openai", "https://api.example.com/v1", f"{canary}\r\nX-Bad: 1"
            )
        self.assertNotIn(canary, str(ctx.exception))


class TestMacOSVault(unittest.TestCase):
    def test_put_get_update_delete_and_memory_cleanup(self) -> None:
        fake = _FakeMacVault()
        ref = str(uuid.uuid4())
        upper_ref = ref.upper()
        secret1 = "sk-mac-first-秘密-123"
        secret2 = "fixture-only-798-empty-value"

        with (
            mock.patch.object(providers.sys, "platform", "darwin"),
            mock.patch.object(
                providers, "_load_mac_vault_libs", return_value=(fake, fake)
            ),
        ):
            providers.vault_put(upper_ref, secret1)
            self.assertIn((b"AI-Legion-Open-v1", ref.encode("utf-8")), fake.store)
            self.assertEqual(providers.vault_get(ref), secret1)
            self.assertEqual(fake.live_content_bufs, {})
            self.assertEqual(fake.live_item_refs, {})

            # Update existing entry (duplicate -> find -> modify -> CFRelease)
            providers.vault_put(ref, secret2)
            self.assertEqual(providers.vault_get(upper_ref), secret2)
            self.assertEqual(fake.live_content_bufs, {})
            self.assertEqual(fake.live_item_refs, {})

            # Delete existing and repeat delete (idempotent)
            providers.vault_delete(ref)
            self.assertEqual(fake.live_item_refs, {})
            providers.vault_delete(ref)
            self.assertEqual(fake.live_item_refs, {})

            with self.assertRaises(ValueError):
                providers.vault_get(ref)

    def test_mac_vault_error_does_not_leak_secret(self) -> None:
        fake = _FakeMacVault()
        fake.force_add_status = providers._ERR_SEC_AUTH_FAILED
        ref = str(uuid.uuid4())
        canary = "fixture-only-831-empty-value"

        with (
            mock.patch.object(providers.sys, "platform", "darwin"),
            mock.patch.object(
                providers, "_load_mac_vault_libs", return_value=(fake, fake)
            ),
        ):
            with self.assertRaises(ValueError) as ctx:
                providers.vault_put(ref, canary)
        self.assertNotIn(canary, str(ctx.exception))
        self.assertEqual(fake.live_item_refs, {})
        self.assertEqual(fake.live_content_bufs, {})


class TestWindowsVault(unittest.TestCase):
    def test_put_get_update_delete_and_cred_free(self) -> None:
        fake = _FakeWinVault()
        ref = str(uuid.uuid4())
        secret1 = "sk-win-first-秘密-123"
        secret2 = "fixture-only-851-empty-value"

        with (
            mock.patch.object(providers.sys, "platform", "win32"),
            mock.patch.object(providers, "_load_win_vault_lib", return_value=fake),
            mock.patch.object(
                providers, "_win_get_last_error", side_effect=fake.get_last_error
            ),
            mock.patch.object(
                providers, "_win_set_last_error", side_effect=fake.set_last_error
            ),
        ):
            providers.vault_put(ref, secret1)
            target = f"AI-Legion-Open-v1:{ref}"
            self.assertIn(target, fake.store)
            blob, meta = fake.store[target]
            self.assertEqual(blob, secret1.encode("utf-8"))
            self.assertEqual(meta["Type"], providers._CRED_TYPE_GENERIC)
            self.assertEqual(meta["Persist"], providers._CRED_PERSIST_LOCAL_MACHINE)
            self.assertEqual(meta["UserName"], ref)
            self.assertEqual(meta["Comment"], "AI-Legion-Open-v1")

            self.assertEqual(providers.vault_get(ref), secret1)
            self.assertEqual(fake.live_allocs, {})

            providers.vault_put(ref.upper(), secret2)
            self.assertEqual(providers.vault_get(ref), secret2)
            self.assertEqual(fake.live_allocs, {})

            providers.vault_delete(ref)
            providers.vault_delete(ref)
            with self.assertRaises(ValueError):
                providers.vault_get(ref)

    def test_win_vault_errors_and_no_secret_leak(self) -> None:
        fake = _FakeWinVault()
        fake.force_write_error = providers._WIN_ERROR_ACCESS_DENIED
        ref = str(uuid.uuid4())
        canary = "fixture-only-889-empty-value"

        with (
            mock.patch.object(providers.sys, "platform", "win32"),
            mock.patch.object(providers, "_load_win_vault_lib", return_value=fake),
            mock.patch.object(
                providers, "_win_get_last_error", side_effect=fake.get_last_error
            ),
            mock.patch.object(
                providers, "_win_set_last_error", side_effect=fake.set_last_error
            ),
        ):
            with self.assertRaises(ValueError) as ctx:
                providers.vault_put(ref, canary)
            self.assertNotIn(canary, str(ctx.exception))

            fake.force_delete_error = providers._WIN_ERROR_ACCESS_DENIED
            with self.assertRaises(ValueError):
                providers.vault_delete(ref)


class TestVaultValidationAndHygiene(unittest.TestCase):
    def test_invalid_uuid_refs_rejected(self) -> None:
        valid_hex = uuid.uuid4().hex
        bad_refs = [
            "",
            "not-a-uuid",
            valid_hex,
            "{" + str(uuid.uuid4()) + "}",
            "urn:uuid:" + str(uuid.uuid4()),
            " " + str(uuid.uuid4()),
            None,
            12345,
        ]
        for ref in bad_refs:
            with self.subTest(ref=ref):
                with self.assertRaises(ValueError):
                    providers.vault_get(ref)  # type: ignore[arg-type]
                with self.assertRaises(ValueError):
                    providers.vault_delete(ref)  # type: ignore[arg-type]
                with self.assertRaises(ValueError):
                    providers.vault_put(ref, "sk-ok")  # type: ignore[arg-type]

    def test_invalid_vault_secrets_rejected(self) -> None:
        ref = str(uuid.uuid4())
        for bad_key in (
            "",
            "   ",
            None,
            123,
            "abc\x00def",
            "x" * (providers.MAX_VAULT_SECRET_BYTES + 1),
        ):
            with self.subTest(key_type=type(bad_key).__name__):
                with self.assertRaises(ValueError):
                    providers.vault_put(ref, bad_key)  # type: ignore[arg-type]

    def test_unsupported_platform_raises(self) -> None:
        ref = str(uuid.uuid4())
        with mock.patch.object(providers.sys, "platform", "linux"):
            with self.assertRaises(ValueError):
                providers.vault_put(ref, "sk-1")
            with self.assertRaises(ValueError):
                providers.vault_get(ref)
            with self.assertRaises(ValueError):
                providers.vault_delete(ref)

    def test_credentialw_struct_size_on_64bit(self) -> None:
        if ctypes.sizeof(ctypes.c_void_p) == 8:
            self.assertEqual(ctypes.sizeof(providers._FILETIME), 8)
            self.assertEqual(ctypes.sizeof(providers._CREDENTIALW), 80)

    def test_no_personal_paths_in_source(self) -> None:
        for path in (Path(providers.__file__), Path(__file__)):
            src = path.read_text(encoding="utf-8")
            for forbidden in ("/Users/", "C:\\Users\\", "/home/", "Desktop"):
                if path == Path(__file__) and forbidden in src:
                    # test_providers.py only mentions these strings in this guard list itself
                    self.assertEqual(src.count(forbidden), 1)
                else:
                    self.assertNotIn(forbidden, src)


if __name__ == "__main__":
    unittest.main()
