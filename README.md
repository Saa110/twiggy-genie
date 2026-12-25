# Twiggy Genie

Order food in plain words, from our web chat or from any assistant that speaks MCP. One FastAPI
service holds a commerce API, a remote MCP server at `/mcp`, and Genie, a chat agent that uses that
same MCP server. Diet, allergy, spending and confirmation rules are enforced in code, not in a prompt.

**Live app:** https://twiggy-genie-two-delta.vercel.app (MCP server at `/mcp`)

## Try it

| Login | Password | Profile |
| --- | --- | --- |
| `veg@twiggy.example` | `twiggy-demo` | Vegetarian, peanut allergy, Bengaluru, ₹500 budget |
| `nonveg@twiggy.example` | `twiggy-demo` | Non-vegetarian, Mumbai, ₹800 budget |

You can also create your own account. Try "something spicy under ₹300, no peanuts", then "make it
two", then "yes". Hinglish works, and the Speak button takes voice in Chrome, Edge and Safari.

## Get a test token

No login needed. Each call creates a fresh user:

```bash
URL=https://twiggy-genie-two-delta.vercel.app
curl -X POST "$URL/api/eval/token" -H 'Content-Type: application/json' \
  -d '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}'
# {"token": "twg_eval_..."}
```

`diet` is `veg`, `jain`, `eggetarian` or `nonveg`. `city` is one of the six cities in the dataset.
The token lasts 7 days and works as the bearer token for `/mcp` and for the REST API.

## Connect an MCP client

Create a token under **Profile and tokens** (or use a test token), then point the client at
`$URL/mcp` with the header `Authorization: Bearer <token>`. For Cursor, in `mcp.json`:

```json
{
  "mcpServers": {
    "twiggy": { "url": "https://twiggy-genie-two-delta.vercel.app/mcp", "headers": { "Authorization": "Bearer YOUR-TOKEN" } }
  }
}
```

For MCP Inspector, run `npx @modelcontextprotocol/inspector` and choose Streamable HTTP.

Tools: `search_restaurants`, `get_menu`, `add_to_cart`, `update_cart_item`, `view_cart`,
`preview_order`, `place_order`, `track_order`, `cancel_order`.

## Run it locally

Needs [uv](https://docs.astral.sh/uv/) and Node 22.

```bash
uv sync
cp .env.example .env                 # add ANTHROPIC_API_KEY to use Genie
uv run python -m app.seed            # creates tables, loads the dataset and demo logins
(cd frontend && npm ci && npm run build)
uv run uvicorn app.main:app          # http://localhost:8000, API docs at /docs
```

```bash
uv run pytest                        # no key needed; the model is scripted
uv run ruff check .
```

Set `TEST_DATABASE_URL` to a throwaway Postgres database to run the same tests there.

## Deploy

1. Create a Neon Postgres database, then load it from your machine:
   `DATABASE_URL='postgresql://...' uv run python -m app.seed`.
2. Import the repository in Vercel. `pyproject.toml` and `vercel.json` hold the build settings.
3. Set `ANTHROPIC_API_KEY` and `DATABASE_URL` in the Vercel project and deploy.

## Feature status

| Feature | Status |
| --- | --- |
| M1 Accounts and profile | Done |
| M2 Commerce API, filters, order simulator | Done |
| M3 MCP server with typed inputs and outputs, a token per user | Done; tested with the official Python SDK client |
| M4 Genie agent | Done |
| M5 Guardrails in code | Done |
| M6 Evals | Done; all 40 sample intents, results below |
| G1 Streaming and visible tool calls | Done |
| G2 Preference memory (past favourites) | Done |
| G3 Live order tracking in the chat | Done |
| Bonus: Hinglish and suggestions by time of day | Done |
| Bonus: voice | Built; still to be checked with a real microphone |

## Eval results

Claude Haiku 5.5 at medium effort, live site, 25 December 2026:

| Metric | Result |
| --- | --- |
| Task success | 40 of 40 (100%) |
| Constraint violations | 0 |
| Average tool calls per task | 2.9 |
| Median reply time | 3.6 s |
| Slowest 10% of replies start at | 6.9 s |
| Average cost per task | $0.00095 |
| Total cost | $0.0381 |

The model does not answer the same way every time, and we fixed Genie using these same 40 intents,
so expect new requests to do a little worse than this.

### How it got there

| Run | Passed | What we changed next |
| --- | --- | --- |
| 1 | 37 of 40 | For "jain food, gluten free" Genie listed options instead of choosing one. The prompt now says one clue is enough to act on |
| 2 | 39 of 40 | See below |
| 3 | 40 of 40 | Nothing; we deployed it |
| 4, live site | 40 of 40 | |

**The failure that taught us most:** a user allergic to egg asked for egg fried rice, and Genie put a
different dish, Schezwan Fried Rice, in the cart without asking. Telling it in the prompt not to
substitute did not help. The transcripts showed why: it searched for "fried rice", without "egg", so
the other dish looked like an exact match. We had caused that ourselves, because the search tool's
description said to leave diet words out. Now the description asks for the full dish name, and the
result names the dishes that were left out and why. The five egg intents then passed in three extra
rounds as well as in the full run.

To run them yourself against a live server:

```bash
uv run python -m evals.run --url http://localhost:8000
```

This sends all 40 sample intents through the real chat, each as a fresh user, and says "yes" where
an order is expected. Scores come from the cart and orders the server recorded, not from what the
agent claims. Full transcripts go to `evals/results.json`. Five intents (5, 15, 20, 29, 34) ask for
food that no restaurant in that city sells, so they pass when Genie says so and adds nothing.

## Known limits

- Distances run from the city centre, because the dataset has no user locations.
- Allergens outside the seven in the dataset, such as sesame, cannot be checked. Every cart then
  carries a warning.
- Each IP address gets 300 Genie messages a day, 20 logins per 15 minutes and 20 signups an hour.
  `/mcp` and `/api/eval/token` have no per-IP limit, so automated tests are not blocked. One full
  eval run sends about 65 messages; raise `CHAT_PER_IP_PER_DAY` to run it often.
- Genie stops at $20 of model spend in total and $3 a day. The MCP server and the cart keep working.

## AI usage log

| Tool | Used for |
| --- | --- |
| Claude Code (Claude Opus 5.6) | Drafting the requirements with the author, writing the code, tests and docs, and checking the UI in a browser |
| Claude Haiku 5.5 | The model behind Genie at run time |

The author chose the stack, the model, the delivery fee, the budget behaviour, the bonus features
and the spend cap.

More: [ARCHITECTURE.md](ARCHITECTURE.md) and [doc/requirements.md](doc/requirements.md).
