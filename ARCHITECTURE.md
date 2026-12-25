# Architecture

```mermaid
flowchart LR
  Web["Web app (React)"] -->|"/api, cookie"| API["REST routes"]
  Web -->|"/api/chat, SSE"| Genie["Genie agent"]
  Genie -->|"MCP, user's token"| MCP["MCP server /mcp"]
  Other["Cursor, Claude, any MCP client"] -->|"MCP, bearer token"| MCP
  Genie --> LLM["Claude Haiku 5.5"]
  API --> Core["Commerce core and guardrails"]
  MCP --> Core
  Core --> DB[("Postgres")]
```

One FastAPI service. The REST routes and the MCP tools are thin wrappers around the same functions,
so no route can skip a rule. Genie has no private access: it calls `/mcp` through the MCP protocol
with the user's own token, exactly like an outside client. That call stays inside the process.

## Where things are

| File | Holds |
| --- | --- |
| `app/guardrails.py` | May this user have this dish? Diet and allergens |
| `app/commerce.py` | Cart, preview, place, track, cancel |
| `app/search.py` | Restaurant search and menus |
| `app/mcp_server.py` | The nine tools, their schemas, and the bearer check |
| `app/agent.py` | Genie's loop, prompt and history |
| `app/consent.py` | Is this message a clear yes? |
| `app/spend.py` | The LLM spend cap |
| `app/ratelimit.py` | Per-IP limits on login, signup and chat |
| `app/config.py` | Every tunable number |
| `app/main.py` | REST routes and event streams |

## Data model

```mermaid
erDiagram
  USER ||--o{ TOKEN : has
  USER ||--|| CART : has
  CART ||--o{ CART_ITEM : holds
  USER ||--o{ CONFIRMATION : previews
  USER ||--o{ ORDER : places
  ORDER ||--o{ ORDER_ITEM : contains
  RESTAURANT ||--o{ DISH : sells
  USER ||--o{ CONVERSATION : has
  CONVERSATION ||--o{ CHAT_MESSAGE : contains
```

Order items copy the dish name and price, so an old order never changes. Tokens are stored only as
SHA-256 hashes, and passwords as Argon2 hashes. Dataset ids (`R001`, `D0001`) are kept.

## How an order gets placed

1. `preview_order` checks the cart again and stores a confirmation tied to this user and to the
   cart's exact contents.
2. The user sees the preview and says yes.
3. `place_order` spends the confirmation with one conditional `UPDATE`. It fails if the id is
   unknown, someone else's, expired (10 minutes), already used, or if the cart has changed. Two
   simultaneous calls cannot both win.
4. If the total is above ₹2,000, that first yes only produces a second confirmation id. The order
   needs another yes.

**Why this lives in code.** A model can be talked into skipping a step, and an outside MCP client
runs a prompt we do not control. The server cannot be persuaded: without a valid id there is no
order.

**One honest limit.** An MCP server cannot see whether a person really said yes; an outside client
could preview and place on its own. Our tool descriptions tell it not to, and ids and the ₹2,000 rule
still apply. In Genie we do see the user's words, so `agent.py` adds a second gate: `place_order` is
refused unless the preview came from an earlier turn and the latest message is a clear yes. "Yes but
make it two" is not.

## What happens on a retry

| Call repeated | Result |
| --- | --- |
| `place_order` with the same id | No second order. The error names the order the id already placed |
| `update_cart_item` | Same cart, because it sets the quantity |
| `cancel_order` | Still cancelled; the reply says so |
| `preview_order` | A new id. The older one stops working |
| `add_to_cart` | **Adds again**, because "add" means one more. The preview shows the quantity before anyone says yes |

## Guardrails

| Risk | What stops it |
| --- | --- |
| Allergen or wrong diet | Checked on search, add, preview and place. There is no override argument |
| Allergy mentioned only in chat | Saved on the cart by `avoid_allergens`; it can only add limits |
| Instructions hidden in restaurant descriptions | Descriptions are never returned by any tool |
| Changed delivery address | No tool accepts an address. It comes from the profile page |
| Closed restaurant, other city | Refused when adding and again when ordering |
| Password guessing, one person using up Genie | Per-IP limits, counted in the database |
| Runaway LLM cost | Worst-case cost is reserved before each call and settled after it |

## How Genie decides to ask or act

If the message has anything to search with (a dish, cuisine, taste, price, time), Genie acts, shows a
preview, and lets the user correct it. A wrong guess costs nothing because nothing is ordered without
a yes. If there is nothing to search with ("something nice"), or the message points at something that
does not exist ("make it two" with an empty cart), it asks one question. This choice is in the prompt,
because a mistake is only a small annoyance. Anything that could cause harm is in code.

## Trade-offs

| Choice | Gain | Cost |
| --- | --- | --- |
| One service | One URL and one deploy | Parts cannot scale separately |
| Order status worked out from elapsed time | No background job; survives restarts | Status changes only on a fixed schedule |
| Stateless MCP over HTTP | Works on serverless hosting | The server cannot push messages to MCP clients |
| Order tracking checks the database every 3 seconds and streams changes | Simple and reliable | A query every 3 seconds per open order |
| Descriptions dropped, not filtered | No injection wording can slip through | Harmless descriptions are lost too |
| Clear yes: every word must be on a known list | Predictable and testable | An unusual yes means Genie asks again |
| Claude Haiku 5.5 | Low price: $0.10 in and $0.50 out per million tokens | Less able on complicated requests |
