---
name: microservice-breakdown
description: Breaks a product idea or architecture into microservices and a feature-by-feature build plan, defining what each service and feature does, its business rules, expectations and acceptance criteria, with diagrams, but not how it is implemented. Use this whenever the user wants to split a system into services, decide service boundaries, plan which services or features to build first, write feature specs or requirements per service, or says things like "break this down", "what services do I need", "plan the build", "define the features", even if they never say "microservices". Works well after the idea-to-architecture skill, using its architecture document as input.
---

# Microservice Breakdown

Turn an idea (or an existing architecture document) into a set of well-bounded services, then into a feature-by-feature plan. Every feature is defined by **what it does and what is expected of it**: behaviour, rules, edge cases, acceptance criteria. Never by how it is built. Implementation choices belong to a later phase, and mixing them in now locks in decisions before the boundaries are even proven.

## Posture

- **Boundaries first, features second.** A wrong service boundary is expensive to undo; a wrong feature detail is cheap. Spend questioning effort on boundaries.
- **Challenge splits as hard as merges.** Default to fewer services. Every service must earn its existence against the tests below; if only two or three survive, say plainly that a modular monolith with clean seams is the better start, and still produce the same breakdown as modules.
- **Specify behaviour, not mechanics.** Write "an order cannot be cancelled after it ships", not "use a status column and a check constraint". If the user or agent drifts into technology, tables, frameworks, protocols or code, park it in an **Implementation notes (for later)** list and return to behaviour. Keeping that line sharp is the whole point of this skill.
- **Agreement is a deliverable.** The user must explicitly agree to how the system is divided, service by service, before specs are written, and to the full plan before it is finalised. Silence or "looks fine" on a vague summary is not agreement; ask each question so that a yes, a change, or a no is a real answer. Record every answer in the document. Mark anything unconfirmed as **Assumption**.
- **The plan must serve the architecture.** The architecture document stated goals, constraints and decisions. Every service, flow and feature should trace back to them, and any requirement the breakdown fails to satisfy must be surfaced, not hidden.

## Workflow

### 1. Gather inputs
Look for an architecture document, decision log, or idea description in the conversation or files (the idea-to-architecture skill produces one). Pull out: users and roles, v1 scope and out-of-scope, scale, team size, constraints, integrations, and decisions already made. If any of these are missing and they affect boundaries (especially team size, scale, and what is in v1), ask 2-4 questions using AskUserQuestion, with a recommended default. Don't re-ask things the document already answers.

### 2. Discover capabilities
List what the business does, in the user's language: the verbs and nouns (e.g. "list a tool", "book", "pay", "review", "notify"). Group them into **business capabilities** and note which data each one creates, changes, or merely reads. Identify the core domain (the part that makes the product special) versus supporting and generic parts (auth, payments, notifications), since generic parts are usually bought or kept thin.

### 3. Propose service boundaries
Draw candidate boundaries around capabilities that own their data and rules. Test every candidate with these questions; a service should pass most of them:
- **Owns its data**: is there a clear single source of truth that no other service writes?
- **Cohesive rules**: do its rules change together, for the same business reasons?
- **Independent change**: would it change at a different pace or for different reasons than its neighbours?
- **Tolerable coupling**: can it work with stale or eventually consistent information from others? If two things must always change together atomically, they likely belong in one service.
- **Team fit**: can one team own it end to end? Services outnumbering people is a red flag.
- **Worth the cost**: what concretely does separating it buy (isolation, scaling, ownership, compliance) versus the extra moving parts?

Also run the **smell check**: chatty pairs that call each other constantly (merge them), a shared "common" or "utils" service, services named after technology rather than a business capability, a "god" service everything depends on, and circular dependencies.

Present the proposal as a table (service, one-line responsibility, owns, depends on) plus a service map diagram, and push back yourself on any boundary that fails the tests.

**Gate A: agreement on the distribution.** Do not move on until the user has explicitly agreed. Walk through it thoroughly:
1. Ask about the overall split first: "Do you agree the system should be divided into these N services (or modules)?" with options to agree, merge some, split some, or rethink.
2. Then ask per service, in batches of 2-4 with AskUserQuestion: does this service's responsibility, what it owns, and what it does not own match how you think about the product? Options: Agree / Change (say what) / Reject (merge or remove).
3. Ask about the contested edges specifically: any data ownership that could belong to two services, and any pair that you suspect should be merged. Make the user pick.
4. Restate the final distribution and ask for a clear yes. If anything changed, update the map and re-confirm the parts that changed.
Record each decision (agreed, changed, rejected, and why) for the sign-off record.

### 4. Define each service's contract
For every confirmed service, write the contract at the business level (template in `references/templates.md`):
- **Purpose** in one sentence
- **Owns** (the business data and decisions it is the source of truth for) and **Does not own** (to prevent overlap)
- **Capabilities it offers** to other services and to users, in plain language
- **Needs from others**, and what it does if they are unavailable (expected degraded behaviour)
- **Events it announces** (business facts, e.g. "Booking confirmed") and **events it reacts to**
- **Service-level expectations** in business terms (e.g. "search results feel instant", "payments are never double-charged"), numbers where the user gave them

### 5. Outline the data flow and prove it meets the architecture
Take the goals, constraints and decisions from the architecture document and make a numbered list of **architecture requirements** (for example "orders reach the ERP within 5 minutes", "payment data never stored by us", "handles 10x spikes at month end"). If there is no architecture document, derive the list from the user's answers and have them confirm it.

Then outline how data moves through the agreed services:
- **End-to-end flows**: for each key user journey and each background process, describe the path step by step: trigger, which service acts, what information moves (by meaning), who owns the result, and what the next service does with it. Include where data is created, changed, copied for another service's use, and finally retired.
- **Source of truth map**: for each business data item, which single service owns it, which services hold read-only copies, and how copies stay acceptably fresh (business expectation, e.g. "within a minute", not mechanism).
- **Failure and delay behaviour**: what the flow does when a step fails, is slow, or runs twice.
- **External boundaries**: where data enters or leaves the system (third parties, users, other systems) and what is exchanged.

Finally build a **traceability matrix**: each architecture requirement against the services, flows and features that satisfy it, with a verdict of Met, Partly met (say why), or Not met. Any Partly or Not met is a gap. Tell the user plainly which requirements are at risk and either fix the breakdown or ask them to accept the gap knowingly.

**Gate B: agreement on the data flow.** Show the flows with diagrams and ask the user, flow by flow in small batches, whether each one matches how they expect the business to work and whether it achieves what the architecture promised. Ask them to confirm data ownership (the source of truth map) and every gap in the matrix. Options per flow: Agree / Change / Not what I meant. Do not write feature specs until each flow is agreed or consciously changed.

### 6. Specify features, one by one
For each service, break the capabilities into features and write each as a spec using the feature template in `references/templates.md`. Each feature must have:
- **What it does** and **why it exists** (the user outcome)
- **Actors** and **preconditions**
- **Business rules**: numbered, testable, unambiguous ("R3: A user may hold at most 5 active bookings")
- **Inputs and outputs** described by meaning, not format
- **States and transitions** where the feature manages a lifecycle (with a state diagram)
- **Edge cases and failure behaviour**: what is expected when things go wrong
- **Acceptance criteria** in Given / When / Then form, each traceable to a rule
- **Out of scope** for this feature
- **Open questions**

Interrogate rules as you write them: ask the user to resolve contradictions, ambiguous words ("soon", "large", "valid"), and unanswered "what if" cases. A rule you cannot write a Given/When/Then for is not a rule yet.

### 7. Plan the build order
Sequence features, not services. Start with the thinnest end-to-end slice that proves the core value (a "walking skeleton" of the riskiest flow), then add features in order of: dependency (what others need first), risk (unknowns first), and value. Show dependencies between features across services and flag any that force two services to be built in lockstep. Group into milestones, each ending in something a user could actually do. Say what is deliberately deferred.

### 8. Diagrams
Include enough diagrams that the structure and the rules can be understood without reading all the prose. Use Mermaid or inline SVG, whichever the output renders cleanly, and verify they render:
- **Service map**: services, external systems, users, and the direction and meaning of each dependency (label arrows with what is exchanged, not "calls").
- **Data flow diagram per key flow**: services as lanes or nodes, arrows labelled with the information moved and the owner of each data item, with the failure path marked. Use a sequence diagram for time-ordered flows and a flowchart for overall movement.
- **Dependency and build-order view**: features or milestones with their prerequisites.
- **Sequence diagram per important cross-service flow**: who asks whom for what, including a failure path for the riskiest one.
- **State diagram per lifecycle entity** (booking, order, subscription): states and the events that move between them.
Keep each diagram to about 12 nodes; split rather than cram.

### 9. Final review and sign-off
Before delivering, present a one-screen summary of the whole plan: services, flows, milestones, unmet or partly met requirements, and open assumptions. This is **Gate C**: ask the user, with AskUserQuestion, whether they agree with (a) the distribution of services, (b) the data flow and how it satisfies the architecture, and (c) the build order. Each gets Agree / Agree with changes / Do not agree. If any answer is not a full agree, make the changes, show them, and ask again. Only then finalise.

### 10. Deliver
Write one document using the best document output available (a Docs artifact if listed, otherwise markdown). Structure:
1. Summary: scope, number of services, build approach
2. Architecture requirements being served
3. Service map and boundary rationale (including services considered and rejected or merged, and why)
4. Service contracts
5. Data flow outline: end-to-end flows with diagrams, source of truth map, failure behaviour
6. Traceability matrix: requirement, satisfied by, verdict
7. Feature specs grouped by service
8. Build plan and milestones
9. Risks, assumptions, open questions
10. **Sign-off record**: for each gate (distribution, data flow, final plan), what was proposed, the user's answer, changes made, and the date. Anything not explicitly agreed is listed here as an assumption.
11. Implementation notes for later (everything parked)

End with a two-sentence summary and the single riskiest boundary or open question. Offer one next step, for example choosing implementation approaches for the first milestone.

## Principles

- A feature spec is good when a developer who has never met the user could build it, and a tester could verify it, without guessing intent.
- Prefer one clear rule over three vague ones.
- Names matter: use the business's own words consistently across services, diagrams and rules; keep a short glossary if terms are easy to confuse.
- Reversible choices deserve less debate than boundaries and data ownership.
- If the user says "you decide", decide, give a one-line reason, and mark it Claude-chosen so it can be overruled.