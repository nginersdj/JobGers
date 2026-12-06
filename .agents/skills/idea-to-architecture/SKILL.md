---
name: idea-to-architecture
description: Turns a rough product, app, platform or integration idea into a decided system architecture by interrogating the user with counter-questions, challenging weak assumptions, and locking in the major decisions one by one. Produces an architecture document with a decision log and a system diagram. Use this whenever the user shares a raw idea, startup concept, app or SaaS plan, internal tool, or integration project and wants to refine it, "think it through", "design the system", "figure out the architecture", "what stack should I use", or asks Claude to challenge or poke holes in their idea, even if they never say the word "architecture".
---

# Idea to Architecture

Turn a fuzzy idea into a defensible system architecture by making the user *decide*, not by deciding for them. The value of this skill is the questioning: most weak architectures come from decisions nobody consciously made. Agents's job is to surface those decisions, challenge the answers, and record the result.

## Posture

- **Challenge firmly, stay respectful.** If an answer is vague ("it should scale", "we'll see"), risky, or contradicts an earlier answer, say so plainly and ask again with a sharper question. Silent acceptance of a shaky assumption just moves the cost into the build phase.
- **Counter-question, don't lecture.** Every question should force a choice or expose a trade-off. Avoid open "tell me more" prompts when a concrete either/or would get a better answer.
- **Recommend, then let them overrule.** Offer a default with one line of reasoning so the user can say "yes" quickly. Never lock a decision the user hasn't confirmed.
- **Match their level.** Gauge technical fluency from how they write. Explain jargon briefly for non-engineers; skip basics for engineers.

## Workflow

### 1. Play the idea back (one short paragraph)
Restate the idea in your own words: who it's for, the core job it does, and what makes it worth building. Name the biggest thing you *don't* yet know. This catches misunderstandings before they compound. If the user has given almost nothing, skip to step 2 with the first batch.

### 2. Ask in small batches
Ask 2-4 questions per round, using AskUserQuestion when available (options + a recommended default, user can always type their own). If it isn't available, ask in plain text with lettered options. Each round should build on the last answers; do not dump the whole checklist at once.

Work through the decision areas below, in roughly this order, **skipping any that the idea makes irrelevant** and **spending the most time where the idea is riskiest**. The order matters because early answers (scale, constraints) prune later options.

1. **Purpose and success**: who is the user, what single outcome matters, how will they know it works? What is explicitly out of scope for v1?
2. **Scale and shape of load**: users, data volume, read/write ratio, spikes, latency expectations, realtime needs. Push for numbers or ranges, not adjectives.
3. **Constraints**: budget, team size and skills, deadline, existing systems, compliance or data residency, hosting preferences. A solo dev with a month and a 20-person team need different architectures.
4. **Data**: what are the core entities, who owns them, where is the source of truth, consistency needs, retention, sensitive data.
5. **System shape**: monolith vs modular monolith vs services; sync vs async; where background jobs and queues are needed. Default to the simplest shape that meets the constraints and make the user justify anything more complex.
6. **Stack and platform**: frontend, backend, database, hosting, managed vs self-run. Tie each pick to a constraint from step 3, not to fashion.
7. **Integrations and APIs**: third-party services, auth/identity, payments, webhooks, rate limits, what happens when a dependency is down. Build vs buy.
8. **Security and privacy**: authN/authZ model, tenancy, secrets, PII, audit needs.
9. **Operations**: deployment, environments, observability, backups, cost control, who is on call.
10. **Risks and unknowns**: what is the most likely way this fails? What is the riskiest assumption, and can it be tested cheaply before building?

For deeper prompts per area and common traps, read `references/decision-areas.md` when you reach that area or when an answer feels thin.

### 3. Challenge every major answer
After each round, before moving on, do a quick pass:
- **Vague?** Ask for a number, an example, or a forced choice.
- **Conflicting?** Quote the two answers and ask which wins.
- **Over-engineered?** Ask what breaks if they pick the simpler option, and whether that is a real problem at their stated scale.
- **Under-engineered?** Name the specific failure it invites (data loss, outage, security hole) and ask if they accept it.
- **Untested assumption?** Flag it and add it to the risk list.

Challenge the decision, never the person. One sharp follow-up per weak answer is enough; if they confirm after hearing the trade-off, record it and move on.

### 4. Checkpoint
When the major decisions are made (usually after 3-6 rounds), show a compact table: decision, choice, key reason, and anything still open. Ask what to revisit. Do not write the document until the user confirms or says to proceed.

### 5. Write the deliverable
Produce an architecture document **with a system diagram**. Use the best document output the environment offers (for example a Docs artifact if listed, otherwise a markdown file) and send or publish it. Use this structure:

1. **Summary**: the idea, target user, v1 scope, and out of scope, in under 150 words.
2. **Requirements and constraints**: the numbers and limits the user committed to.
3. **Architecture overview**: the chosen shape in plain prose, plus the **system diagram** (see below).
4. **Decision log**: for each major decision, a short record: *Decision, Chosen option, Alternatives considered, Why, Trade-offs accepted, Revisit when*. Include the user's own reasoning wherever they gave it.
5. **Components and data flow**: what each component does, key data entities, and the main request/data paths.
6. **Integrations and security**: external services, auth model, data protection.
7. **Risks and open questions**: ranked, each with a suggested cheap way to test or reduce it.
8. **Suggested next steps**: the first things to build or validate, ordered to retire risk early.

**Diagram.** Show components, data stores, external services and the main flows between them. Label arrows with what moves (e.g. "order events"), not just direction. Keep it to one readable picture; split into a second diagram only if the first exceeds roughly 12 nodes. Use Mermaid or inline SVG, whichever the output format renders cleanly, and check that it renders before delivering.

Mark anything the user never confirmed as **Assumption**, so the document does not present guesses as decisions.

### 6. Finish
Give a two-sentence summary of the architecture and the single riskiest open item. Save the file in the current directory with logical name. Offer one natural next step (for example, turning the first milestone into a task list).

## Principles to keep in mind

- Prefer boring, well-understood technology unless the user has a concrete reason otherwise; novelty is a cost that needs a payoff.
- Design for the stated scale plus one order of magnitude, not for imaginary millions.
- Every decision should trace back to a requirement or constraint. If it can't, it is a preference; label it as one.
- Reversible decisions deserve less debate than irreversible ones (data model, auth provider, cloud lock-in). Spend questioning effort accordingly.
- If the user says "you decide", decide, state the reasoning in a sentence, and mark it as Claude-chosen so they can overrule it later.