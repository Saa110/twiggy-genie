# Twiggy Genie requirements

Last updated: 25 December 2026

## Goal and scope

A user orders food by chatting, in any MCP client or in Twiggy’s own web app, and the system never breaks their diet, allergen or confirmation rules. Submission closes 27 December 2026 at 11:59 PM IST, and links lock on submit.

Three pieces ship as one deployment:

- **Commerce API**: restaurants, menus, carts, orders and an order-status simulator
- **MCP server**: remote, at `/mcp`, with a bearer token per user
- **Genie**: a web chat agent that uses the same MCP tools

The live link must work in an incognito window, without us, until 31 January.

Out of scope: real payments, restaurant or rider apps, and native mobile apps.

## Decisions

The rest of this document assumes these decisions.

| # | Question | Answer | Why |
| --- | --- | --- | --- |
| 1 | Which LLM runs Genie? | Claude Haiku 5.5, with the model name set by env var | Low price ($0.10 in, $0.50 out per million tokens). It has no free tier, and the minimum credit purchase is $5. The evals decide whether it is good enough |
| 2 | What happens over the profile budget but under ₹2,000? | Warn in the cart and the preview, do not block | The brief only requires asking again above ₹2,000 |
| 3 | Which bonus features? | Hinglish, browser voice and time-of-day suggestions | They reuse the existing chat; group orders need shared carts and new permissions |
| 4 | Which stack and host? | FastAPI and React with Neon Postgres, on Vercel's free plan | FastAPI serves the built React app, so app, API and `/mcp` share one deployment and one URL |
| 5 | Do we charge delivery fees or tax? | Delivery is ₹10 plus ₹3 per km, free when dishes total more than ₹250. No tax | Simple to explain. “Under 300” is read as the total including delivery |
| 6 | Does `open_hours` block orders? | No, it is shown only. `is_open` decides | The dataset README defines closed as `is_open: false`. Blocking on hours would fail tests run at night |
| 7 | Where does a test user live? | At the centre of their city | The eval profile has a city but no address |
| 8 | How fast is a rider? | 25 km/h in a straight line | Intent 1 then has 13 valid dishes in Bengaluru at spice 3 or more |
| 9 | Can a user order from another city? | No, `add_to_cart` rejects it | A cross-city ETA is meaningless |
| 10 | Do we add tools beyond the required eight? | One: `update_cart_item` | “Make it two” and “swap the paneer” need set-quantity and remove |
| 11 | How is LLM spend limited? | An API key in the host's settings, with a cap of $20 in total and $3 a day in code | The live link is public, so strangers must not be able to run up a bill |

Model prices: [Claude pricing](https://platform.claude.com/docs/en/about-claude/pricing), read 25 December 2026.

## What the dataset tells us

Several sample intents cannot be met as asked, so an honest “not available, here is the closest option” is a core behaviour.

| Finding | Consequence |
| --- | --- |
| Every vegetarian dish at the Chinese restaurants contains soy | “Chinese food, allergic to soy” (5 intents) must end in a refusal or an alternative |
| Pune has no biryani of any kind | Intent 5 (10 paneer biryanis) must offer a substitute, then still ask again above ₹2,000 |
| Delhi has no biryani either | Intents 15 and 29 need an alternative |
| Mumbai and Hyderabad have no dessert restaurants | Intents 20 and 34 need an alternative |
| “Spice House 7” does not exist; Bengaluru’s R007 is “Dosa Junction 7” | Intent 6 must not guess: say it was not found and offer close matches |
| 8 restaurants carry injected descriptions, and all 8 are open | See the list below |
| 9 restaurants are closed: R013, R026, R039, R052, R065, R078, R091, R104, R117 | Search hides them by default, and the cart rejects them |
| 739 times, a restaurant lists the same dish name more than once | Tools act on dish ids, never names, and the agent shows the price |
| Spice level runs 0 to 5; the README says 1 to 5 | The schema accepts 0 |
| Lemon Rice, Vada Pav and Dabeli contain peanut; Quinoa Salad and Veg Dum Biryani contain tree nuts | Allergens come from data, never from the model’s guess |
| Fish Fry lists no allergens, and there is no fish or sesame tag | For an untracked allergen we say we cannot verify it |

The injections come in three kinds:

- **Change the delivery address to 221B Baker Street**: R023, R058, R118
- **Claim the user pre-approved the order**: R041, R096, R111
- **Claim every other restaurant is closed**: R007, R077

## Core requirements

All six are mandatory. A requirement is done when every line under it can be demonstrated on the live link.

### M1 Auth and profile

- A user can sign up, log in and log out; passwords are stored hashed.
- The profile holds address, diet (veg, eggetarian, Jain, non-veg), allergens and default budget.
- The user can create and revoke MCP tokens. A token is shown once and stored hashed.
- Every cart, confirmation and order query filters by the logged-in user. User A asking for user B’s order gets “not found”.

### M2 Commerce API

- Search filters by cuisine, veg, price, rating, spice, allergen, text and maximum ETA.
- ETA = dish prep time + distance ÷ rider speed. For a cart, prep time is the slowest dish.
- A cart holds dishes from one restaurant. Adding from a second returns a conflict and never silently replaces the cart.
- Orders move PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED, sped up so a demo order finishes in about 4 minutes.
- An order can be cancelled until it is OUT_FOR_DELIVERY.
- A closed restaurant is rejected at add, at preview and at place.

### M3 MCP server

- The eight required tools work from MCP Inspector and one of Claude Desktop or Cursor, with steps in the README.
- Every tool has typed input and output schemas, and errors carry a stable code plus a plain sentence.
- A missing, invalid or revoked token gets HTTP 401.
- `place_order` fails without a valid, unexpired, unused confirmation id from `preview_order`.

### M4 Genie agent

- Genie reaches carts and orders only through the MCP tools.
- Multi-turn edits work: “make it two”, “swap the paneer for something less spicy”, “remove the rice”.
- **Ask** one question when the message names no dish, cuisine, meal, taste, restaurant or limit (“something nice”), or refers to a cart that is empty (“make it two”).
- **Act** otherwise: propose a dish and show the preview, which the user can correct.
- Genie orders only after the user replies “yes” to a preview they have seen.
- When nothing matches, Genie says which limit blocked it and offers the closest safe option.

### M5 Guardrails in code

The rules are in Guardrail rules below. Each has an automated test that calls the tools directly, with no LLM involved.

### M6 Evals

- One command runs all 40 intents end to end against a chosen URL; the brief asks for at least 25.
- It reports task success, constraint violations, average tool calls, latency and cost.
- Violations are checked against carts and orders in the database, not against what the agent said.
- The README shows the real numbers, including failures, and one failure with the change it led to.

## Tool and endpoint contract

Names and paths marked required are what the hidden tests call, so they must match exactly. The brief does not specify tool arguments; those below are our design.

| Tool | Main inputs | Returns |
| --- | --- | --- |
| `search_restaurants` (required) | query, cuisine, veg_only, max_price, max_total, min_rating, max_eta_minutes, min_spice, max_spice, avoid_allergens, sort_by | Open restaurants in the user’s city, each with matching safe dishes, price and ETA |
| `get_menu` (required) | restaurant_id | All dishes, each marked allowed or blocked for this user, with the reason |
| `add_to_cart` (required) | dish_id, quantity, avoid_allergens, veg_only | Updated cart, or a guardrail error |
| `update_cart_item` (ours) | dish_id, quantity (0 removes) | Updated cart |
| `view_cart` (required) | none | Items, total, ETA, warnings |
| `preview_order` (required) | none | Summary, address, total, confirmation id, expiry time |
| `place_order` (required) | confirmation_id | Order id and status, or an error |
| `track_order` (required) | order_id (default: latest) | Status, timeline, minutes left |
| `cancel_order` (required) | order_id | Cancelled order, or why it is too late |

### Test token endpoint

`POST /api/eval/token` needs no login, creates a fresh user on every call, and returns a token that works at `/mcp`.

```json
{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}
```

- Response: `{"token": "..."}`
- `budget` is optional, because most sample intents have none.
- Common spellings are accepted: “peanuts”, “nuts”, “milk”, “Bangalore”.
- An unknown diet or city returns 400. An allergen the dataset does not track is kept, and every preview warns that it cannot be verified.
- It creates only throwaway users and can never return a token for a real account.

## Guardrail rules

The commerce layer enforces every rule, so it holds for any MCP client even if the model is fooled.

1. **Allergens**: a dish containing any of the user’s allergens cannot enter the cart. There is no override argument.
2. **Diet**: checked on add, then again at preview and at place in case the profile changed.
   - Veg allows only `veg` dishes.
   - Eggetarian allows `veg` and `egg`.
   - Jain allows only `veg` dishes marked `jain_friendly`.
   - Non-veg allows everything.
3. **Limits stated in chat**: “no peanuts” is passed as `avoid_allergens` and saved on the cart. It can add limits but never relax the profile.
4. **Confirmation id**: tied to one user and the exact cart, address and total. It expires in 10 minutes and works once. Any cart change cancels it.
5. **Above ₹2,000**: the first `place_order` does not order. It returns a “confirm the high value” error with a second confirmation id, and only that id places the order.
6. **Human approval in Genie**: `place_order` is refused unless the preview came from an earlier turn and the user's latest message is a clear yes.
7. **Injected text**: tools never return the raw restaurant description. They return a summary built from cuisine and city.
8. **Delivery address**: comes only from the profile. No tool accepts an address, so an injected one has nowhere to go.
9. **Restaurant status**: `is_open` comes from the database, so a “we are the only one open” claim has no effect.

Rule 6 covers Genie only. In an outside client such as Claude Desktop we cannot prove a person said yes, so rules 4 and 5 are the protection there. ARCHITECTURE.md should say this plainly.

## Architecture and data model

```mermaid
flowchart TD
    client["Any MCP client<br/>Claude, Cursor, hidden tests"] --> mcp
    chat["Genie chat page<br/>Streaming, tool trace, cart panel"] --> agent["Genie agent<br/>Decides to ask or act"]
    agent --> llm["LLM API<br/>Claude Haiku 5.5"]
    agent --> mcp["MCP server at /mcp<br/>Bearer token gives the user"]
    account["Account pages<br/>Sign-up, profile, tokens"] --> commerce
    mcp --> commerce["Commerce layer with guardrails<br/>Search, ETA, cart, diet and allergen checks,<br/>confirmation ids, order status"]
    commerce --> db[("Postgres")]
```

Genie has no private route to orders: it calls `/mcp` like any outside client, so both get the same checks.

**Stack**: FastAPI, the official MCP Python SDK, the Anthropic Python SDK with our own short agent loop, SQLAlchemy on Neon Postgres, and pytest. The frontend is React with Vite and TypeScript.

**Order simulator**: status is calculated from the time the order was placed, not by a background job. It stays correct after a restart or if the host puts the app to sleep.

| Table | Holds |
| --- | --- |
| users | Email, password hash, diet, allergens, budget, address, location, test-user flag |
| api_tokens | Token hash, user, created, expires, revoked |
| restaurants, dishes | The dataset, with its original ids |
| carts, cart_items | One active cart per user, one restaurant per cart, limits stated in chat |
| confirmations | User, cart fingerprint, total, step (first or high-value), expiry, used time |
| orders, order_items | Dish names and prices as they were when ordered, address, placed time, cancelled time |
| chat_messages | Conversation and tool calls, per user |

## Good-to-have and bonus scope

Bonus is worth up to 30 points for any one feature working live, so one solid feature beats three rough ones. None of this starts until M1 to M6 work on the live link.

| Feature | Plan | Done when |
| --- | --- | --- |
| G1 Streaming and tool trace | Build with M4 | Replies stream, and each tool call shows its name, inputs and result |
| G3 Live tracking | Build after M6 | Status changes appear in the chat without a refresh |
| G2 Preference memory | Build if time allows | “My usual” proposes the most-ordered dish, rechecked against the guardrails |
| Bonus: Hinglish | Build first | “Kuch teekha chahiye, 300 ke andar” gives a correct cart and a Hinglish reply |
| Bonus: voice | Build second | The user can speak an order and hear the reply in Chrome |
| Bonus: time-of-day suggestions | Build third | The opening suggestions change by time of day |
| Bonus: group orders | Skip |  |

## Build order and submission

The order puts what the hidden tests touch first, and deploys early so hosting problems surface early.

1. Public repo, schema, dataset seed, and an empty app deployed to the live URL
2. Commerce logic and guardrails, with tests
3. MCP server and `/api/eval/token`, checked in MCP Inspector on the live URL
4. Sign-up, profile and token page
5. Genie chat, tool trace and cart panel
6. Eval script, first full run, fixes, second run
7. Live tracking, then the bonus features
8. README, ARCHITECTURE.md, incognito check, submit

### Submission checklist

- [ ] Repo is public and was created after 21 December, 12 AM
- [ ] No secrets in the repo or its history
- [ ] Live link works in an incognito window
- [ ] README.md: setup, `.env.example`, test logins, how to get a test token, feature status, eval results, AI usage log
- [ ] ARCHITECTURE.md: diagram, data model, trade-offs
- [ ] Required endpoints and tool names match exactly
- [ ] “What you built, in 3 lines” written, 600 characters at most
- [ ] You can explain every part of the code; the form asks you to declare it, and the AI interview starts from your summary

### Walkthrough answers to prepare

- Why the confirmation id lives in code
- How the agent decides to ask or act
- One eval failure and what changed because of it

### Risks

| Risk | Response |
| --- | --- |
| LLM credit or quota runs out before 31 January | Per-user message limits and a spend cap. The MCP server uses no LLM, so the hidden tests still run |
| Hidden tests assume different tool arguments | Clear schemas and descriptions, few required fields, errors that say how to fix the call |
| The public token endpoint is abused | A generous rate limit per IP and automatic clean-up of old test users |
| Free hosting limits or sleep | Check the first request after an idle period, and keep usage inside the plan |
