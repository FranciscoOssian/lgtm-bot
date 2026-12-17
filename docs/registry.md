# Connector registry (private)

lgtm-bot's list of connectors (MCP servers) the user can add is **one JSON file kept outside this repo** (a GitHub gist). The app reads it from a URL:
- `REGISTRY_URL` in `.env`. `docker compose build` downloads it into the image, so the list is there even offline.
- On start, the server downloads it again when its copy is missing or older than 6 hours. This also covers running without Docker, where the copy is `back/registry.json`, which git ignores.
- **Connectors → Registry** in the app: paste another URL and it is downloaded at once. It is kept only if it is a valid file, and it wins over `.env` until you go back. The repo holds no copy and depends on no particular source: the file can be built from any catalog, or by hand, as long as it follows the format below.

Rules for what goes in:
- Prefer **official** servers (run by the company that makes the product, on its own domain) and mark them `"official": true`; they are listed first.
- Mark endpoints built for one specific client (e.g. a path just for Claude) with `"made_for"`: they may refuse this app.
- Nothing secret: a secret gist is unlisted, but anyone with the link can read it.

To update: replace `registry.json` in the gist, keeping the file name. The raw URL `https://gist.githubusercontent.com/<user>/<gist-id>/raw/registry.json` always serves the latest revision.

## Format (`lgtm-bot.registry/v1`)

```jsonc
{
  "schema": "lgtm-bot.registry/v1",
  "generated_at": "2026-12-16T22:00:00+00:00",
  "sources": [...],                          // free-form: where the entries came from
  "categories": {"files": "Files & docs", "mail": "Mail & calendar", ...},  // display order
  "popular": ["google-drive-drivemcp", ...],
  "entries": [{
    "id": "google-drive-drivemcp",            // stable slug
    "name": "Google Drive", "tagline": "...", "description": "...(≤600 chars)", "icon": "https://...",
    "publisher": {"name": "Google", "url": "https://cloud.google.com"},
    "official": true,
    "verified": "partner",                     // who reviewed it: free text, e.g. "partner" (reviewed directory) or "manual"
    "category": "files", "tags": ["productivity", "data"],
    "connect": {
      "transport": "http",                     // "http" | "sse" | "stdio"
      "url": "https://drivemcp.googleapis.com/mcp/v1",
      "url_template": null,                    // regex for per-tenant URLs (NetSuite, Salesforce…) when url is null
      "auth": "oauth",                         // "none" | "oauth" | "api_key"
      "oauth_registration": "client_required", // "dynamic" | "client_required" | null (unknown)
      "headers": [],                           // HTTP headers the user fills in (api_key)
      "setup": "…",                            // one paragraph shown before connecting, or null
      "made_for": null,                        // "claude" = endpoint built for Claude
      "command": null, "args": []              // stdio only
    },
    "tools": ["copy_file", "search_files", ...],
    "links": {"docs": "...", "support": "...", "privacy": "...", "directory": "..."},
    "added": "2026-03-18", "rank": 1, "source": "…"
  }]
}
```

Everything in the file is third-party text. The app caps lengths, never renders it as HTML and never connects anything without a click.

## Sign-in (OAuth)

Connectors with `"auth": "oauth"` show **Sign in with …** in the app. It follows the MCP authorization spec (`back/app/oauth.py`):
1. The app asks the server, discovers who authorises it (RFC 9728, then RFC 8414) and registers itself when the service allows it (RFC 7591). No setup needed.
2. You sign in on the service's own page, with PKCE (S256).
3. The service sends the browser back to `<this app's address>/oauth/callback`, and the back-end swaps the code for tokens. Tokens are refreshed shortly before they expire.

Services that don't let apps register themselves (`"oauth_registration": "client_required"`, e.g. Google) ask for a client ID and secret. Create a *web application* OAuth client at the service, and add the callback address the app shows as an allowed redirect URI. That address is per origin, so register one for every address you sign in from.

**The address must be listed in `FRONTEND_ORIGINS`** (`.env`). Sign-in only returns to the app's own addresses. With Tailscale, add `https://<machine>.<tailnet>.ts.net`.

## The address and Google

- `ts.net` is on the Public Suffix List, Tailscale's own entry. So `<tailnet>.ts.net` counts as a registrable ("top private") domain, which is what Google checks redirect URIs against. That means `https://<machine>.<tailnet>.ts.net/oauth/callback` should be accepted. This was checked against the rule, not yet tried in the Google console.
- The MagicDNS name stays the same across local deploys. It changes only if the machine or the tailnet is renamed.
- For Google: enable the product's API and its MCP API in a Google Cloud project, configure the consent screen with the scopes from the docs (while it is in *Testing*, only the test users you list can sign in), then create the OAuth client.
