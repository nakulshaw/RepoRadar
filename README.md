# RepoRadar

**Trace the code and tests connected to a Python change.**

RepoRadar is an open-source code relationship explorer for Python repositories. It builds a persistent graph with [Relate](https://relatedb.ai/) and uses that graph to estimate which functions, files, and tests may be affected by a change. Explore results in the Streamlit app, from the command line, or through read-only MCP tools that any compatible AI client can use.

## Why RepoRadar

Code changes rarely stay within one function. RepoRadar connects declarations, imports, calls, test setup, and observed test behavior so developers and AI agents can follow those relationships instead of searching files one at a time.

The Relate graph runs as an embedded database in the application. There is no hosted graph service or account to create. The graph persists on disk between runs.

## What you can evaluate

- Index a local Python folder or a Git repository URL.
- Search indexed functions, classes, modules, and files.
- Inspect likely affected code and tests, with paths and relationship evidence.
- View the impact graph in the Streamlit app.
- Run a repository's pytest suite to add observed test coverage and call evidence.
- Ask any MCP-compatible client to list indexed repositories, search symbols, inspect relationships, or get change-impact reports.

Impact is an estimate based on source code and test behavior that RepoRadar can observe. Read the [known limitations](#limitations) before relying on a report.

## Quick start

### Requirements

- Python 3.10 or newer
- Git, for Git URL indexing
- pip

Clone the repository, create an environment, and install the app with its development, UI, MCP, and AI provider dependencies:

```bash
git clone https://github.com/OWNER/REPORADAR.git
cd reporadar
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e '.[dev,ui,mcp,llm]'
```

The built-in summary provider is the default and does not need an API key. To use OpenAI or Gemini explanations, set `OPENAI_API_KEY` or `GEMINI_API_KEY` in your environment, or put the key in an untracked `.env` file and restart the app.

### Try the sample project

Index the included example and request an impact report from the command line:

```bash
reporadar scan examples/sample_project --db .reporadar/graph.rl
reporadar impact shop.pricing.calculate_total --db .reporadar/graph.rl
```

Start the visual app:

```bash
streamlit run frontend/app.py
```

Add a local folder or Git URL in the app, choose a function, and select **Analyze change impact**. The same `.reporadar/graph.rl` file is used by the command-line and local app unless `REPORADAR_DB_PATH` is set.

### Run the checks

```bash
python -m unittest discover -s tests -v
```

The Relate integration test uses a temporary on-disk graph and starts a fresh process to verify persistence. Install the project dependencies before running the full suite.

## How it works

```mermaid
flowchart LR
    Repo[Python repository] --> Scan[AST scanner]
    Scan --> Graph[(Relate graph)]
    Graph --> Impact[Impact analyzer]
    Impact --> UI[Streamlit app]
    Impact --> CLI[Command line]
    Graph --> MCP[MCP tools]
    MCP --> Client[Any MCP client]
```

The scanner reads Python syntax trees and records files, modules, classes, functions, imports, and calls it can resolve confidently. The analyzer traverses graph relationships to assemble an evidence-backed report. When requested, the coverage workflow runs pytest and records test coverage and observed calls for behavior exercised by that test run.

## Command line

```bash
# Index a local Python project
reporadar scan /path/to/project --db .reporadar/graph.rl

# Index the default branch of a Git repository (HTTPS or SSH)
reporadar scan --url https://github.com/OWNER/REPOSITORY.git --db .reporadar/graph.rl

# Analyze a symbol, qualified name, file path, or indexed symbol ID
reporadar impact package.module.function --db .reporadar/graph.rl

# Run pytest and save test-to-code evidence
reporadar test-impact /path/to/project --db .reporadar/graph.rl --timeout 120
```

Git URL indexing uses a temporary shallow checkout and stores the graph under a stable URL-based repository ID. The checkout is removed after indexing. Private repositories work when Git credentials are already configured; do not put credentials in the URL.

## MCP integration

RepoRadar exposes four read-only MCP tools:

| Tool | Purpose |
| --- | --- |
| `list_indexed_repositories` | List repositories in the graph. |
| `search_code_symbols` | Search functions, classes, and modules in one repository. |
| `get_relationship_evidence` | Inspect graph edges and their source evidence. |
| `get_change_impact` | Return likely callers and tests for a target. |

For a local MCP client, use standard input/output transport:

```bash
reporadar-mcp --db /absolute/path/to/.reporadar/graph.rl
```

An MCP client configuration generally looks like this; the exact settings location depends on the client:

```json
{
  "mcpServers": {
    "reporadar": {
      "command": "/absolute/path/to/reporadar/.venv/bin/reporadar-mcp",
      "args": ["--db", "/absolute/path/to/reporadar/.reporadar/graph.rl"]
    }
  }
}
```

For remote clients, RepoRadar serves Streamable HTTP at `/mcp` and validates OAuth bearer tokens against an external authorization server. See [Deployment](#deployment) for setup. This is standard MCP connectivity and is not tied to a particular AI provider. An AI service's API key enables model access; it does not, by itself, connect that model to MCP tools.

## Configuration

| Setting | Purpose |
| --- | --- |
| `REPORADAR_DB_PATH` | Persistent Relate graph path. Defaults to `.reporadar/graph.rl`. |
| `REPORADAR_LLM_PROVIDER` | Explanation provider: `deterministic`, `openai`, or `gemini`. |
| `OPENAI_API_KEY` | Optional key for OpenAI explanations. |
| `GEMINI_API_KEY` | Optional key for Gemini explanations. |
| `REPORADAR_MCP_OAUTH_ISSUER_URL` | OAuth authorization server issuer URL. |
| `REPORADAR_MCP_OAUTH_RESOURCE_URL` | Exact public MCP URL, for example `https://mcp.example.com/mcp`. |
| `REPORADAR_MCP_OAUTH_INTROSPECTION_URL` | RFC 7662 token introspection endpoint. |
| `REPORADAR_MCP_OAUTH_CLIENT_ID` | Resource server's OAuth client ID. |
| `REPORADAR_MCP_OAUTH_CLIENT_SECRET` | Resource server's OAuth client secret. |
| `REPORADAR_MCP_OAUTH_CLIENT_AUTH_METHOD` | Introspection authentication: `client_secret_basic` or `client_secret_post`. |

Copy `.env.example` to `.env` for local configuration. `.env` and other secret files are ignored by Git. Never commit API keys, OAuth secrets, or repository credentials.

## Deployment

The Docker Compose setup builds the Streamlit app and MCP server as separate non-root containers and mounts the same persistent graph volume in both.

1. Choose a Docker host with persistent storage and an HTTPS ingress. Set up an external OAuth identity provider that supports RFC 7662 token introspection.
2. Copy the example settings and enter the identity provider values:

   ```bash
   cp .env.example .env
   ```

3. In the identity provider, register the public URL ending in `/mcp` as a resource, issue the `reporadar:read` scope for it, enable token introspection, and create client credentials for RepoRadar.
4. Set the five `REPORADAR_MCP_OAUTH_*` values in `.env`. Keep the client secret private. Configure the hosting platform to send UI traffic to port `8501` and MCP traffic to port `8765`, with HTTPS in front of both.
5. Build the images and index a repository into the persistent graph:

   ```bash
   docker compose build
   docker compose run --rm --no-deps \
     -v /absolute/path/to/project:/source:ro \
     reporadar-ui reporadar scan /source --db /data/graph.rl
   ```

6. Start the services and review their logs:

   ```bash
   docker compose up -d
   docker compose logs -f
   ```

The compose file binds to loopback by default. Set the corresponding `REPORADAR_UI_BIND_ADDRESS` and `REPORADAR_MCP_BIND_ADDRESS` to `0.0.0.0` only when the platform's HTTPS ingress controls access. RepoRadar does not include user login for the Streamlit app; protect it with platform authentication or an identity-aware proxy before making it public. MCP users granted `reporadar:read` can query every repository in the graph, so restrict that scope to trusted clients. Per-user and per-repository authorization is not implemented.

Use one UI instance and one MCP instance per graph volume. The MCP tools are read-only. Do not scale either service across replicas that access the same embedded graph file. Back up the persistent `/data` volume. When hosting the UI, Git URLs or mounted container folders are available to it; a path on your laptop is not.

For private local HTTP testing, run `reporadar-mcp --transport streamable-http` on loopback. An optional shared bearer token can be set with `REPORADAR_MCP_BEARER_TOKEN`; it must be at least 32 characters and is not a replacement for OAuth on a public service.

## Limitations

- Analysis covers Python source and relationships the scanner can resolve with confidence. Ambiguous calls are omitted instead of guessed.
- Static links are estimates. Runtime test evidence only describes code exercised by the tests that were run; untested dynamic behavior may be missing.
- Calls in subprocesses, native extensions, generated code without matching source symbols, and external packages are not fully modeled.
- Git URL mode indexes the selected default branch. Test execution requires the repository's dependencies to be available in the environment.
- Reports support code review; they do not prove that every affected behavior has been found.

## Repository layout

```text
reporadar/
  frontend/             Streamlit application
  reporadar/            Python package: scanner, Relate store, analyzer, MCP server
  examples/
    sample_project/     Small Python project for a quick demonstration
  tests/                Unit and integration tests
  Dockerfile            MCP service image
  Dockerfile.ui         Streamlit app image
  compose.yaml          Local and single-host deployment
```

## Contributing

Issues and pull requests are welcome. Please include a focused description of the change and run the test suite before submitting:

```bash
python -m unittest discover -s tests -v
```

## License

RepoRadar is distributed under the MIT License. See [LICENSE](LICENSE).

## References

- [Relate Python embedding guide](https://relatedb.ai/docs/guides/embed/python/)
- [Relate Python API reference](https://relatedb.ai/docs/reference/api/python/)
- [Model Context Protocol](https://modelcontextprotocol.io/)
