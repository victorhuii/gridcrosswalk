# Deployment

The [public walkthrough](https://gridcrosswalk.pages.dev/) serves recorded MCP calls and benchmark results from one pinned dataset. For live queries against the FERC snapshot, use the local CLI or local stdio MCP server.

| Component | Runtime |
| --- | --- |
| Walkthrough and benchmark tables | Cloudflare Pages static assets |
| Source acquisition and index builds | Local Python 3.14 and SQLite FTS5 |
| Search and reranking | Local CLI and read-only SQLite snapshots |
| MCP tools and resources | Local stdio subprocess using the pinned Python SDK |
| Evaluator labels and reviewer notes | Local files under the configured data directory |

Pages fits the static walkthrough because every allowed request can be answered from a file. Cloudflare Workers could host a future HTTP interface, but the current server uses stdio, OS-local immutable files and SQLite FTS5. Browser-hosted arbitrary retrieval would require an alternate storage and transport design, an access model and measured cost. This deployment uses no embeddings, paid AI APIs or separate backend service. [Pages direct upload](https://developers.cloudflare.com/pages/get-started/direct-upload/) · [Pages limits](https://developers.cloudflare.com/pages/platform/limits/) · [Workers Python runtime](https://developers.cloudflare.com/workers/languages/python/)

## Install the local release

On the tested Apple Silicon configuration, `.python-version` pins Python 3.14.2. The packaging metadata includes the SQL migration and public source definitions. Build from the checkout and install the wheel into a fresh environment.

```sh
python3 -m pip wheel --no-deps --wheel-dir dist .
python3 -m venv .venv-release
source .venv-release/bin/activate
python3 -m pip install 'dist/gridcrosswalk-0.1.0-py3-none-any.whl[mcp]'
python3 -m gridcrosswalk doctor
python3 -m gridcrosswalk --data-dir data fetch
python3 -m gridcrosswalk --data-dir data build
python3 scripts/smoke_installed.py --data-dir data
```

The wheel installs without the `[mcp]` extra for CLI-only usage. Set `--data-dir` to an absolute local path when launching outside the checkout. The source fetch verifies hashes before staging downloads, build verifies the raw cache before promotion, and serving uses read-only access. `doctor` checks runtime support and `inspect` checks the active database. Host-specific app configuration formats vary. A client accepting an MCP server map can use the following template.

```json
{
  "mcpServers": {
    "gridcrosswalk": {
      "command": "/absolute/path/to/.venv-release/bin/python3",
      "args": ["-m", "gridcrosswalk", "--data-dir", "/absolute/path/to/data", "serve"]
    }
  }
}
```

A clean-wheel test from outside the checkout downloaded both pinned PUDL inputs, built the expected 3,904 rows and 2,783 concepts, and connected via the official MCP SDK. The test exercised `suggest`, `explain`, manifest and concept resources, and the invalid-snapshot error. It negotiated protocol 2025-11-25.

## Publish or verify the static demo

Use a fresh destination and the existing authenticated Wrangler account. The bundler copies the six named browser assets and the Pages header configuration. It checks that the captured results and benchmark files identify the same snapshot.

```sh
python3 -m demo.bundle dist/pages
npx wrangler@4.169.1 pages deploy dist/pages --project-name gridcrosswalk --branch main
curl -fsS -I https://gridcrosswalk.pages.dev/
```

The deployment is manual, and [GitHub Actions](.github/workflows/checks.yml) checks packaging, tests, stdio integration and static bundle assembly on changes. The CI workflow uses read-only repository permission and requires no Cloudflare credential. Keep deploy credentials in Wrangler's authenticated local environment. The public bundle uses the same origin for every script and data request, with a content security policy, framing restrictions and no-referrer policy. Paths outside the bundle return the public index fallback. There are no hosted application endpoints that require API credentials, CORS or request rate limits. A successful root request and successful fetch of `recorded.json` check demo availability. [Pages response headers](https://developers.cloudflare.com/pages/configuration/headers/)

Production verification compared all six downloaded files byte for byte, checked response headers, then exercised the options, citations, evidence disclosures, empty state and error state in Chrome desktop and mobile viewports. The demo uses the Pages free tier and existing `pages.dev` hostname. No paid product was provisioned. Local builds and searches use the developer machine and public PUDL downloads.
