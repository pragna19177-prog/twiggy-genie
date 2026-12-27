# Twiggy Genie

Order food from any AI assistant over MCP, or in Twiggy's own chat.

**Live app:** https://twiggy-genie-dimg.onrender.com (free hosting: the first load can take a minute)
**MCP endpoint:** https://twiggy-genie-dimg.onrender.com/mcp (Streamable HTTP, bearer token)
**API docs:** https://twiggy-genie-dimg.onrender.com/docs

## Test login

`demo@twiggy.test` / `TwiggyDemo123` (vegetarian, peanut allergy, Bengaluru). This is a public demo account; sign up for a private one.

## Get an MCP test token

```bash
curl -X POST https://twiggy-genie-dimg.onrender.com/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanuts"],"city":"Bengaluru","budget":500}'
```

Then connect a client with the header `Authorization: Bearer <token>`. Tokens last 7 days.

```bash
npx @modelcontextprotocol/inspector --cli https://twiggy-genie-dimg.onrender.com/mcp \
  --transport http --method tools/list --header "Authorization: Bearer <token>"
```

## Run locally

Needs Python 3.11+.

```bash
python -m venv .venv
.venv\Scripts\Activate.ps1          # macOS/Linux: source .venv/bin/activate
pip install -r backend/requirements.txt
cp .env.example .env                # then fill in your values
python backend/seed.py              # creates tables, loads data and the demo user
python -m uvicorn main:app --app-dir backend --port 8000
```

Tests (temporary database, no API key needed): `python -m pytest backend`

## Feature status

| Feature | Status |
|---|---|
| M1 Signup, login, profile | Done |
| M2 Search, menus, carts, order lifecycle | Done |
| M3 Eight MCP tools with typed schemas | Done |
| M4 Genie agent with preview and "yes" | Done |
| M5 Guardrails in code | Done, with the limits listed below |
| M6 Eval script | Done; results below |
| G1 Live tool-call trace | Tool calls are streamed as a plain-language trail (searching, updating cart, preview). Reply text arrives at once |
| G3 Live tracking | The page polls every 15 seconds (not SSE or WebSocket) |
| Bonus: voice in and out | Browser speech recognition and synthesis (works best in Chrome or Edge). A spoken "yes" is not auto-sent; confirming needs a tap |
| G2 Order history memory | "Order my usual" uses the most ordered dishes that are still safe |
| Bonus: Hinglish | Typed Hinglish, with common allergy, diet and price phrases checked in code |
| Bonus: time and weather suggestions | Based on the local time and Open-Meteo weather for the user's city |
| Craving Dial | Spice, budget and time sliders show safe dishes live, using the REST API and the same ordering rules, without the AI |
| Group orders | Not built |

## Assumptions and limitations

- The dataset has no user coordinates, so ETA is preparation time + 3 minutes per km from the city centre.
- A restaurant is closed when `is_open` is false. `open_hours` is not enforced.
- Delivery stages are sped up and finish after 8 minutes.
- Spoken allergies and diets are recognised from common English phrases and saved to the profile.
- "Under Rs N" and "in N minutes" are enforced in Genie. External MCP clients pass their own search filters.
- An external MCP client is responsible for asking its user before `place_order`. The server requires a valid confirmation id, and an extra flag above Rs 2000.

## Eval results

Run `python evals/run_evals.py` with the server running. Success is judged from the cart and the dataset. Refusal and injection cases only check that Genie replied safely, so read those replies too.

<!-- evals:start -->
Run on 2026-12-26 against http://127.0.0.1:8000. Cost uses USD 0.33 in and 0.71 out per million tokens.

| Metric | Value |
|---|---|
| Intents run | 25 |
| Task success | 20/25 |
| Constraint violations | 0 |
| Errors | 0 |
| Average tool calls | 2.5 |
| Average latency (s) | 38.8 |
| Estimated cost (USD) | 0.0379 |

Failures:

- #5 "order 10 paneer biryanis for the office": I’m sorry, I couldn’t find any paneer biryani options that match your preferences. Would you like to
- #9 "jain food, gluten free": What type of dish would you like—something like a main, snack, or dessert?
- #15 "chicken biryani for two": I’m not seeing any chicken biryani options available right now. Would you like to try a different bi
- #16 "jain food, gluten free": What kind of cuisine or dish are you in the mood for?
- #20 "a dessert under 150": I couldn’t find any vegetarian desserts under ₹150 in Mumbai. Would you like to consider a slightly 
<!-- evals:end -->

## Eval analysis (run of 26 Dec: 20/25, 0 constraint violations)

- #5 (paneer biryani, Pune), #15 (chicken biryani, Delhi) and #20 (veg, tree-nut-free dessert under Rs 150, Mumbai): the dataset has no matching dish at an open restaurant. Genie said so, which is right, but the script counts "no order" as a failure. The scoring is unchanged.
- #9 and #16 ("jain food, gluten free"): a real failure. Matching dishes existed, but Genie asked which dish was wanted. I changed the system prompt afterwards so a diet or allergy is enough to choose. The table above was measured before that change.
- Latency includes waiting and retries on Groq's rate limits.

## AI usage log

Most of the code, tests and documents were written with Claude (Anthropic) from my requirements. I set up the accounts and database, ran and tested the steps, and deployed the app.
