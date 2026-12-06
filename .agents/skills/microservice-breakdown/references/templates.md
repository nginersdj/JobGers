# Templates

Use these as the shape of the output. Keep language behavioural: no technology, schemas, protocols, or code.

## Contents
1. Service contract
2. Feature spec
3. Mermaid snippets
4. Example rule and acceptance criteria

## 1. Service contract

```
### <Service name>
**Purpose:** one sentence.
**Owns:** the business data and decisions it is the single source of truth for.
**Does not own:** things people might wrongly assume it owns (and who does).
**Offers:** capabilities, in plain language.
**Needs from others:** <service>: what, and expected behaviour if unavailable.
**Announces:** business facts it publishes (past tense, e.g. "Booking confirmed").
**Reacts to:** facts from others, and what it does in response.
**Service expectations:** business-level quality expectations, with numbers where known.
```

## 2. Feature spec

```
#### F<id>: <Feature name>   (Service: <name>, Milestone: <n>)
**What it does:** ...
**Why:** user outcome.
**Actors:** ...
**Preconditions:** ...
**Business rules:**
- R1: ...
- R2: ...
**Inputs / outputs (by meaning):** ...
**States and transitions:** (state diagram if it has a lifecycle)
**Edge cases and failure behaviour:**
- If <situation>, then <expected outcome>.
**Acceptance criteria:**
- AC1 (R1): Given ..., when ..., then ...
**Out of scope:** ...
**Depends on:** F<id>, other services.
**Open questions:** ...
```

## 3. Mermaid snippets

Service map:
```mermaid
flowchart LR
  User((Renter)) --> Listings
  Listings -- "item availability" --> Bookings
  Bookings -- "payment request" --> Payments
  Bookings -. "booking confirmed" .-> Notifications
```

Sequence with a failure path:
```mermaid
sequenceDiagram
  participant B as Bookings
  participant P as Payments
  B->>P: Request payment for booking
  alt payment succeeds
    P-->>B: Payment confirmed
  else payment fails
    P-->>B: Payment declined
    B->>B: Release held item
  end
```

State diagram:
```mermaid
stateDiagram-v2
  [*] --> Requested
  Requested --> Confirmed: owner accepts
  Requested --> Declined: owner declines
  Confirmed --> Cancelled: renter cancels before start
  Confirmed --> Completed: item returned
```

## 4. Example rule and acceptance criteria

Weak: "Users can cancel bookings if it's not too late."
Strong:
- R3: A renter may cancel a confirmed booking up to 24 hours before its start time for a full refund.
- R4: Cancelling within 24 hours of start refunds 50% of the rental fee.
- AC3 (R3): Given a confirmed booking starting in 30 hours, when the renter cancels, then the booking becomes Cancelled and a full refund is requested.
- AC4 (R4): Given a confirmed booking starting in 10 hours, when the renter cancels, then 50% of the fee is refunded.