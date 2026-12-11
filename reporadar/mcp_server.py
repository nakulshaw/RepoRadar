"""Read-only MCP tools over a persistent RepoRadar Relate database."""

from __future__ import annotations

import argparse
import hmac
import os
import sys
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from dotenv import load_dotenv

load_dotenv()

try:
    from mcp.server.fastmcp import FastMCP
    from mcp.server.auth.provider import AccessToken
    from mcp.server.auth.settings import AuthSettings
except ImportError as exc:  # pragma: no cover - depends on the optional MCP extra
    raise RuntimeError("Install RepoRadar with the 'mcp' extra to run its MCP server") from exc

from .analyzer import ImpactAnalyzer
from .explainer import DeterministicExplainer
from .graph import RelateStore


MIN_BEARER_TOKEN_LENGTH = 32


class BearerTokenMiddleware:
    """Protect the HTTP MCP endpoint with a constant-time shared-token check."""

    def __init__(self, app: Any, token: str):
        self.app = app
        self.expected = token.encode("utf-8")

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope["type"] != "http" or scope.get("path", "").rstrip("/") != "/mcp":
            await self.app(scope, receive, send)
            return

        headers = {key.lower(): value for key, value in scope.get("headers", [])}
        supplied = headers.get(b"authorization", b"").decode("latin-1")
        scheme, _, credential = supplied.partition(" ")
        if scheme.lower() != "bearer" or not credential or not hmac.compare_digest(
            credential.encode("utf-8"), self.expected
        ):
            from starlette.responses import JSONResponse

            response = JSONResponse(
                {"error": "unauthorized", "message": "A valid bearer token is required."},
                status_code=401,
                headers={"WWW-Authenticate": "Bearer"},
            )
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)


class OAuthIntrospectionVerifier:
    """Validate opaque OAuth access tokens through an RFC 7662 endpoint."""

    def __init__(self, endpoint: str, client_id: str, client_secret: str,
                 resource_url: str, issuer_url: str, client_auth_method: str = "client_secret_basic"):
        for name, value in (("issuer", issuer_url), ("introspection endpoint", endpoint), ("resource", resource_url)):
            parsed = urlsplit(value)
            if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
                raise ValueError(f"OAuth {name} URL must be an HTTPS URL without embedded credentials")
        resource = urlsplit(resource_url)
        if resource.path != "/mcp" or resource.query or resource.fragment:
            raise ValueError("OAuth resource URL must be the canonical public MCP URL ending in /mcp")
        if not client_id.strip() or not client_secret:
            raise ValueError("OAuth client ID and client secret must not be empty")
        self.endpoint = endpoint
        self.client_id = client_id
        self.client_secret = client_secret
        self.resource_url = resource_url.rstrip("/")
        self.issuer_url = issuer_url.rstrip("/")
        if client_auth_method not in {"client_secret_basic", "client_secret_post"}:
            raise ValueError("OAuth client auth method must be client_secret_basic or client_secret_post")
        self.client_auth_method = client_auth_method

    async def verify_token(self, token: str) -> AccessToken | None:
        import httpx

        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(5.0)) as client:
                form = {"token": token, "token_type_hint": "access_token"}
                kwargs: dict[str, Any] = {"data": form}
                if self.client_auth_method == "client_secret_basic":
                    kwargs["auth"] = (self.client_id, self.client_secret)
                else:
                    form.update({"client_id": self.client_id, "client_secret": self.client_secret})
                response = await client.post(self.endpoint, **kwargs)
                response.raise_for_status()
                result = response.json()
        except (httpx.HTTPError, ValueError):
            return None

        if not isinstance(result, dict) or result.get("active") is not True:
            return None
        token_issuer = result.get("iss")
        if token_issuer is not None and str(token_issuer).rstrip("/") != self.issuer_url:
            return None
        expires_at = result.get("exp")
        if expires_at is not None:
            try:
                expires_at = int(expires_at)
            except (TypeError, ValueError):
                return None
            if expires_at <= int(time.time()):
                return None

        audience = result.get("aud")
        if isinstance(audience, str):
            audience = [audience]
        resource = result.get("resource")
        if isinstance(resource, list):
            resource_matches = self.resource_url in resource
        else:
            resource_matches = resource == self.resource_url
        if not resource_matches and not (
            isinstance(audience, list) and self.resource_url in audience
        ):
            return None

        raw_scopes = result.get("scope", "")
        scopes = raw_scopes.split() if isinstance(raw_scopes, str) else []
        if "reporadar:read" not in scopes:
            return None
        client_id = str(result.get("client_id") or result.get("azp") or "oauth-client")
        return AccessToken(
            token=token,
            client_id=client_id,
            scopes=scopes,
            expires_at=expires_at,
            resource=self.resource_url,
            subject=str(result["sub"]) if result.get("sub") is not None else None,
            claims={"iss": result.get("iss")} if result.get("iss") else None,
        )


def create_server(
    db_path: str | Path,
    *,
    oauth_issuer_url: str | None = None,
    oauth_resource_url: str | None = None,
    oauth_introspection_url: str | None = None,
    oauth_client_id: str | None = None,
    oauth_client_secret: str | None = None,
) -> FastMCP:
    store = RelateStore(Path(db_path).expanduser())
    oauth_values = (
        oauth_issuer_url, oauth_resource_url, oauth_introspection_url,
        oauth_client_id, oauth_client_secret,
    )
    if any(oauth_values) and not all(oauth_values):
        raise ValueError("OAuth requires issuer, resource URL, introspection URL, client ID, and client secret")
    auth = None
    token_verifier = None
    if all(oauth_values):
        auth = AuthSettings(
            issuer_url=oauth_issuer_url,
            resource_server_url=oauth_resource_url,
            required_scopes=["reporadar:read"],
            validate_token_resource=True,
        )
        token_verifier = OAuthIntrospectionVerifier(
            oauth_introspection_url, oauth_client_id, oauth_client_secret,
            oauth_resource_url, oauth_issuer_url,
            os.getenv("REPORADAR_MCP_OAUTH_CLIENT_AUTH_METHOD", "client_secret_basic"),
        )
    server = FastMCP(
        "RepoRadar",
        instructions=(
            "Read-only access to a local RepoRadar code relationship graph. "
            "First list indexed repositories, then scope symbol and impact queries to a repository_id. "
            "Returned paths and evidence describe static estimates or observed test behavior."
        ),
        auth=auth,
        token_verifier=token_verifier,
        stateless_http=True,
        max_request_body_size=1024 * 1024,
        max_sessions=100,
    )

    def require_repository(repository_id: str) -> None:
        ids = {item["repository_id"] for item in store.list_repositories()}
        if repository_id not in ids:
            raise ValueError("Unknown repository_id. Call list_indexed_repositories first.")

    @server.tool()
    def list_indexed_repositories() -> list[dict[str, Any]]:
        """List repositories already indexed in the configured Relate graph."""
        return store.list_repositories()

    @server.tool()
    def search_code_symbols(repository_id: str, query: str = "", limit: int = 50) -> list[dict[str, Any]]:
        """Search functions, classes, and modules in one indexed repository."""
        require_repository(repository_id)
        return store.search_symbols(repository_id, query, limit)

    @server.tool()
    def get_relationship_evidence(repository_id: str, symbol_id: str = "",
                                  relation_type: str = "", limit: int = 100) -> list[dict[str, Any]]:
        """Read graph edges and their source evidence, optionally filtered by symbol or relation."""
        require_repository(repository_id)
        return store.relationships(repository_id, symbol_id, relation_type, limit)

    @server.tool()
    def get_change_impact(repository_id: str, target: str, max_depth: int = 5) -> dict[str, Any]:
        """Return evidence-backed callers and likely tests for a target in one repository."""
        require_repository(repository_id)
        report = ImpactAnalyzer(store, DeterministicExplainer()).analyze(
            target, max_depth=max_depth, repository_id=repository_id
        )
        return report.to_dict()

    return server


def create_http_app(server: FastMCP, bearer_token: str | None, store: RelateStore | None = None):
    """Create a health-checked Streamable HTTP app, optionally bearer protected."""
    from starlette.responses import JSONResponse
    from starlette.routing import Route

    async def health(_request):
        try:
            repositories = store.list_repositories() if store is not None else None
        except Exception:
            return JSONResponse({"status": "unavailable", "service": "reporadar-mcp"}, status_code=503)
        payload = {"status": "ok", "service": "reporadar-mcp"}
        if repositories is not None:
            payload["indexed_repositories"] = len(repositories)
        return JSONResponse(payload)

    app = server.streamable_http_app()
    app.routes.append(Route("/healthz", health, methods=["GET"]))
    if bearer_token:
        app.add_middleware(BearerTokenMiddleware, token=bearer_token)
    return app


def main() -> None:
    parser = argparse.ArgumentParser(description="Expose a RepoRadar graph to AI clients over MCP")
    parser.add_argument("--db", type=Path, default=Path(os.getenv("REPORADAR_DB_PATH", ".reporadar/graph.rl")),
                        help="Relate graph file to expose (default: REPORADAR_DB_PATH or .reporadar/graph.rl)")
    parser.add_argument("--transport", choices=("stdio", "streamable-http"), default="stdio")
    parser.add_argument("--host", default="127.0.0.1", help="HTTP bind address; defaults to loopback only")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument(
        "--bearer-token", default=os.getenv("REPORADAR_MCP_BEARER_TOKEN"),
        help="Optional local/private shared token (or REPORADAR_MCP_BEARER_TOKEN); OAuth is recommended for production",
    )
    args = parser.parse_args()
    try:
        server = create_server(
            args.db,
            oauth_issuer_url=os.getenv("REPORADAR_MCP_OAUTH_ISSUER_URL"),
            oauth_resource_url=os.getenv("REPORADAR_MCP_OAUTH_RESOURCE_URL"),
            oauth_introspection_url=os.getenv("REPORADAR_MCP_OAUTH_INTROSPECTION_URL"),
            oauth_client_id=os.getenv("REPORADAR_MCP_OAUTH_CLIENT_ID"),
            oauth_client_secret=os.getenv("REPORADAR_MCP_OAUTH_CLIENT_SECRET"),
        )
        if args.transport == "stdio":
            server.run(transport="stdio")
        else:
            loopback_hosts = {"127.0.0.1", "localhost", "::1"}
            oauth_enabled = bool(os.getenv("REPORADAR_MCP_OAUTH_ISSUER_URL"))
            if oauth_enabled and args.bearer_token:
                raise ValueError("Use OAuth for deployment or a shared token for local use, not both")
            if args.host not in loopback_hosts and not oauth_enabled:
                raise ValueError(
                    "Refusing public HTTP without OAuth resource-server configuration. "
                    "Configure all REPORADAR_MCP_OAUTH_* values."
                )
            if args.bearer_token and len(args.bearer_token) < MIN_BEARER_TOKEN_LENGTH:
                raise ValueError(f"MCP bearer token must be at least {MIN_BEARER_TOKEN_LENGTH} characters")

            server.settings.host = args.host
            server.settings.port = args.port
            if args.host not in loopback_hosts:
                from mcp.server.transport_security import TransportSecuritySettings

                resource = os.environ["REPORADAR_MCP_OAUTH_RESOURCE_URL"]
                parts = urlsplit(resource)
                if parts.scheme != "https" or not parts.netloc:
                    raise ValueError("The public MCP resource URL must use HTTPS")
                default_origin = f"{parts.scheme}://{parts.netloc}"
                extra_hosts = [value.strip() for value in os.getenv("REPORADAR_MCP_ALLOWED_HOSTS", "").split(",") if value.strip()]
                extra_origins = [value.strip() for value in os.getenv("REPORADAR_MCP_ALLOWED_ORIGINS", "").split(",") if value.strip()]
                allowed_hosts = list(dict.fromkeys([
                    parts.netloc,
                    f"127.0.0.1:{args.port}",
                    f"localhost:{args.port}",
                    f"[::1]:{args.port}",
                    *extra_hosts,
                ]))
                allowed_origins = list(dict.fromkeys([default_origin, *extra_origins]))
                server.settings.transport_security = TransportSecuritySettings(
                    enable_dns_rebinding_protection=True,
                    allowed_hosts=allowed_hosts,
                    allowed_origins=allowed_origins,
                )
            import uvicorn

            uvicorn.run(
                create_http_app(server, args.bearer_token, RelateStore(args.db)),
                host=args.host,
                port=args.port,
                log_level="info",
                proxy_headers=True,
                forwarded_allow_ips=os.getenv("REPORADAR_TRUSTED_PROXY_IPS", "127.0.0.1"),
            )
    except Exception as exc:
        print(f"reporadar-mcp: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc


if __name__ == "__main__":
    main()
