# Architecture

One FastAPI service serves the web page, the REST API, `/mcp` and Genie. The database is Supabase PostgreSQL.

```mermaid
flowchart LR
  Web[Web page] -->|/api/chat| Genie
  Genie -->|chooses tools| Groq[Groq LLM]
  Genie -->|MCP + user token| MCP[/mcp: 8 tools/]
  External[Claude, Cursor, Inspector] -->|MCP + user token| MCP
  Web -->|REST| API[Commerce API]
  MCP --> Shop[shop.py: all rules]
  API --> Shop
  Shop --> DB[(PostgreSQL)]
```

## Data model

| Table | Holds |
|---|---|
| users | login, password hash, address, city, diet, allergens, budget |
| restaurants, dishes | the dataset, with its original ids |
| cart_items | user, dish, quantity |
| previews | confirmation id, user, exact cart, expiry, used flag |
| orders | user, cart snapshot, time placed, cancelled flag |
| chats | recent messages and the order waiting for "yes" |

## Ordering safely

1. `add_to_cart` checks city, open status, allergens and diet.
2. `preview_order` checks again and stores the exact cart with a 5-minute id.
3. `place_order` needs that id, the same user and an unchanged cart. The id works once.
4. In Genie the model is never given `place_order`. Code calls it after the user types "yes", twice above Rs 2000.

Restaurant descriptions are untrusted and are never returned to any AI.

## Trade-offs

- **One service:** easy to deploy and explain, but the parts cannot scale separately.
- **Status from elapsed time:** no background worker, and it survives restarts.
- **Own JWT, no OAuth:** simple for testing, but clients must be able to set a bearer header.
- **Pattern matching for spoken rules:** predictable, but it misses unusual wording, Hindi included. The profile is the reliable place for allergies.
- **No migrations:** `seed.py` creates missing tables but does not alter existing ones.
