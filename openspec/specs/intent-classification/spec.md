# intent-classification Specification

## Purpose

Define the rule-based intent classification requirements for ShopAssist Query/Input module (`src/intent_classifier.py`), ensuring actionable order-cancellation requests route to `HANDOFF` (`USER_REQUEST`) while general policy inquiries remain on `RETRIEVE`.

## Requirements

### Requirement: HANDOFF Rule Coverage for Order Cancellation Requests
The rule-based intent classifier (`src/intent_classifier.py`) MUST distinguish between general order cancellation policy inquiries and actionable requests to cancel an order, routing actionable cancellation requests to `HANDOFF` without causing policy inquiries to trigger `HANDOFF` and without breaking existing `TicketStore` compatibility.

#### Scenario: Actionable order cancellation request triggers HANDOFF
- **WHEN** a user submits an actionable request to cancel an order (e.g.,「幫我取消訂單」、「我要取消這筆訂單」、「可以幫我取消訂單嗎？」)
- **THEN** `classify()` routes the query to `HANDOFF` with `reason_code = "USER_REQUEST"` (per approved `D-C10-03` Option 2, without modifying `TicketStore` schema or adding a new Reason Code)

#### Scenario: Order cancellation policy inquiry remains RETRIEVE
- **WHEN** a user asks about order cancellation rules or procedures (e.g.,「取消訂單的規定是什麼？」、「如何取消訂單？」、「下單後可以取消訂單嗎？」)
- **THEN** `classify()` routes the query to `RETRIEVE` without triggering `HANDOFF`
