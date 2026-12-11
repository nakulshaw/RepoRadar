import asyncio
import importlib.util
import unittest
from unittest.mock import patch

try:
    from reporadar.mcp_server import BearerTokenMiddleware, OAuthIntrospectionVerifier
except RuntimeError:
    BearerTokenMiddleware = None
    OAuthIntrospectionVerifier = None


@unittest.skipIf(importlib.util.find_spec("mcp") is None, "install the mcp extra to run MCP auth tests")
class McpAuthTests(unittest.IsolatedAsyncioTestCase):
    async def test_oauth_introspection_accepts_active_scoped_token_for_this_resource(self):
        import httpx

        verifier = OAuthIntrospectionVerifier(
            "https://issuer.example/introspect", "client", "secret",
            "https://reporadar.example/mcp", "https://issuer.example",
        )
        payload = {
            "active": True,
            "iss": "https://issuer.example",
            "aud": "https://reporadar.example/mcp",
            "scope": "reporadar:read",
            "sub": "user-1",
            "client_id": "consumer",
        }
        original_client = httpx.AsyncClient
        with patch(
            "httpx.AsyncClient",
            side_effect=lambda **kwargs: original_client(
                transport=httpx.MockTransport(lambda _request: httpx.Response(200, json=payload)),
                **kwargs,
            ),
        ):
            token = await verifier.verify_token("opaque-access-token")

        self.assertIsNotNone(token)
        self.assertEqual(token.subject, "user-1")
        self.assertIn("reporadar:read", token.scopes)

    async def test_oauth_introspection_rejects_wrong_resource_or_missing_scope(self):
        import httpx

        verifier = OAuthIntrospectionVerifier(
            "https://issuer.example/introspect", "client", "secret",
            "https://reporadar.example/mcp", "https://issuer.example",
        )
        for payload in (
            {"active": True, "aud": "https://other.example/mcp", "scope": "reporadar:read"},
            {"active": True, "aud": "https://reporadar.example/mcp", "scope": "profile"},
            {"active": False, "aud": "https://reporadar.example/mcp", "scope": "reporadar:read"},
        ):
            original_client = httpx.AsyncClient
            with patch(
                "httpx.AsyncClient",
                side_effect=lambda **kwargs: original_client(
                    transport=httpx.MockTransport(
                        lambda _request, data=payload: httpx.Response(200, json=data)
                    ),
                    **kwargs,
                ),
            ):
                self.assertIsNone(await verifier.verify_token("opaque-access-token"))

    async def test_shared_bearer_middleware_rejects_missing_token(self):
        called = False

        async def app(_scope, _receive, _send):
            nonlocal called
            called = True

        middleware = BearerTokenMiddleware(app, "x" * 32)
        sent = []

        async def send(message):
            sent.append(message)

        await middleware(
            {"type": "http", "path": "/mcp", "headers": []},
            lambda: asyncio.sleep(0), send,
        )

        self.assertFalse(called)
        self.assertEqual(sent[0]["status"], 401)

    async def test_shared_bearer_middleware_accepts_matching_token(self):
        called = False

        async def app(_scope, _receive, _send):
            nonlocal called
            called = True

        token = "x" * 32
        middleware = BearerTokenMiddleware(app, token)
        await middleware(
            {"type": "http", "path": "/mcp", "headers": [(b"authorization", f"Bearer {token}".encode())]},
            lambda: asyncio.sleep(0), lambda _message: asyncio.sleep(0),
        )

        self.assertTrue(called)


if __name__ == "__main__":
    unittest.main()
