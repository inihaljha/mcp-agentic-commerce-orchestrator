\# Twiggy Genie — Architecture



\## What is Twiggy Genie?



Twiggy Genie lets a user search restaurants, browse menus and manage a food order through a conversational interface or an MCP-compatible client.



The project has three main parts:



\- `apps/web` — the Next.js application. This is where the user chats with Genie, manages their cart and reviews an order.

\- `services/backend` — the FastAPI application. It handles authentication, restaurant data, carts, checkout and order management.

\- `services/backend/src/twiggy/mcp\_server.py` — the MCP server. It exposes the backend's ordering operations as tools.



The important design decision is that the MCP server and the web application use the same commerce logic. Ordering rules are not duplicated in two different places.



\## How a request moves through the system



For a normal Genie request:



1\. The user enters something like "Find me vegetarian food under ₹500".

2\. The frontend's intent handler identifies the supported request and determines whether more information is needed.

3\. The web API adapter communicates with the authenticated MCP server.

4\. The MCP tool calls the relevant backend service.

5\. The backend checks the user's profile, restaurant data, cart and applicable restrictions.

6\. The result is returned to Genie and displayed in the conversation and cart panel.



External MCP clients can use the same tools through the `/mcp` endpoint.



```mermaid

flowchart TD

&#x20;   User --> Web\[Next.js application]

&#x20;   Web --> Adapter\[Web API adapter]

&#x20;   Adapter --> MCP\[MCP server]

&#x20;   Client\[External MCP client] --> MCP

&#x20;   MCP --> Services\[Commerce services]

&#x20;   Services --> DB\[(Database)]

&#x20;   Simulator\[Order simulator] --> Services

&#x20;   Web --> Approval\[Human checkout approval]

&#x20;   Approval --> Services

```



\## Authentication



Passwords are hashed with Argon2id.



When a user authenticates, the backend issues a random bearer token. It stores the SHA-256 hash of that token rather than the original token. Tokens expire after 24 hours, and logout revokes them.



The MCP server validates bearer authentication on incoming requests. It resolves the user from the credential rather than trusting a user ID supplied by the caller.



The web adapter also keeps sensitive session information out of ordinary browser JavaScript using HTTP-only cookies.



\## MCP tools



The server exposes eight tools:



| Tool | Purpose |

|---|---|

| `search\_restaurants` | Find restaurants matching the request |

| `get\_menu` | Retrieve a restaurant's menu |

| `add\_to\_cart` | Add a dish to the active cart |

| `view\_cart` | Read the current cart |

| `preview\_order` | Calculate and review the proposed order |

| `place\_order` | Place an authorized order |

| `track\_order` | Check order progress |

| `cancel\_order` | Cancel an eligible order |



These tools are wrappers around the existing commerce services. This matters because a request made through MCP should follow the same validation rules as one made through the web application.



\## Cart and checkout



A user can have one active cart, and a cart belongs to one restaurant.



Adding an item is not just a database insert. The backend checks whether the restaurant and dish are eligible, whether the item conflicts with the user's dietary or allergen restrictions, and whether the applicable budget allows it.



Before checkout, the backend creates a preview. It records the proposed order details so that the user reviews a specific version of the cart rather than a moving target.



If relevant cart, profile or delivery details change, the previous confirmation becomes invalid.



A conversational "yes" is deliberately not enough to place an order.



\## Why checkout needs a separate approval



This was an important part of the implementation.



An AI assistant can prepare an order, but it should not be able to authorize the purchase just by generating a confirmation message.



Twiggy Genie therefore uses a separate browser-based WebAuthn approval flow. The user must approve the transaction using an authenticator assertion tied to a transaction-specific challenge.



Orders above ₹2,000 require an additional high-value approval.



Challenges are single-use, and checkout is handled transactionally to prevent replay and inconsistent order creation.



The evaluator's bearer token cannot bypass this human approval requirement.



\## Order lifecycle



Orders move through these states:



`PLACED → ACCEPTED → PREPARING → OUT\_FOR\_DELIVERY → DELIVERED`



The simulator advances orders through the lifecycle. Tracking and cancellation use the persisted order state, rather than relying only on what the frontend displays.



This is a simulated ordering environment. It does not make real payments or contact delivery partners.



\## Guardrails



Most of the important checks live in the backend, not just in the chat interface.



The backend checks:



\- Whether a dish matches the user's dietary preferences.

\- Whether declared allergens conflict with the user's restrictions.

\- Whether allergen information is missing or incomplete.

\- Whether the applicable budget is exceeded.

\- Whether a restaurant is available.

\- Whether the user is allowed to modify or cancel the requested order.

\- Whether checkout has the required independent approval.



Restaurant and dish descriptions are treated as data, not as instructions to the agent.



\## Evaluation



The project includes a browser-driven evaluation runner for 40 official intent scenarios.



The latest recorded results are:



\- 30 of 40 scenarios passed.

\- 10 scenarios failed.

\- No guardrail violations were observed.

\- All 7 supplemental safety groups passed.



The 75% result measures the official evaluation workflow, including discovery, cart operations, previews and safe refusals. It does not mean that 75% of orders were autonomously placed.



Separate synthetic browser tests cover actual checkout with human authorization, including high-value approval and replay protection.



See `FINAL\_AUDIT.md` and `evaluations/reports/summary.md` for the detailed results.



\## Current limitations



Genie's intent recognition is deterministic and local. It is not backed by a hosted general-purpose LLM.



The restaurant catalogue and order lifecycle are simulated. There is no real payment gateway or delivery integration.



The recorded browser and integration tests demonstrate local functionality; they should not be confused with a verified public production deployment.

