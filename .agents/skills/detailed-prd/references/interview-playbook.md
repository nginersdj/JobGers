# PRD Interview Playbook & Impasse Protocol

Use this playbook during `prd-interviewer` rounds to gather every detail needed by `documents/PRD-Non-Tech/PRD-Template.md` without overwhelming the user.

## Rules of Engagement
- **Batch size:** 3 to 6 questions per turn.
- **Offer defaults:** Pair open-ended questions with a concrete example or best-guess default.
- **Plain words only:** Never ask about databases, APIs, servers, frameworks, or cloud providers.
- **No repeat questions:** Check the raw idea and prior turns before asking.
- **Concrete over vague:** Turn adjectives ("fast", "reliable", "simple") into observable user behaviors or numbers.

---

## Discovery Question Bank (Mapped to Template Sections)

### Round 1 — Overview & Personas (§1, §2.1)
1. **Personas (§2.1):** Who are the main types of people who will use this product (e.g., buyer, seller, manager, admin)? For each: how experienced are they, how often will they use it, and on what devices/connectivity?
2. **Problem & Workaround (§1.3):** What do these people do today to solve this problem, what is most painful about that workaround, and why solve it now?
3. **Goals & Metrics (§1.4, §1.5):** What are the 2–4 biggest outcomes you want, and what measurable target (number + timeframe, e.g., "60% of new users complete first booking within 7 days") proves success?
4. **Non-Goals (§1.4):** What might someone reasonably assume is included that you explicitly want to leave **out**?

### Round 2 — Scope, Journeys & Permissions (§2.2, §3, §4)
1. **Release Slices (§3.1):** What is the smallest **MVP** that proves the idea? What belongs in **Next**, and what should be parked in **Later / ideas**?
2. **Core Journeys (§4):** For each persona, what are the 1–3 end-to-end journeys they go through (trigger -> steps -> "done" state)?
3. **Unhappy Paths (§4):** In those journeys, what are the most common ways things go wrong (e.g., invalid input, cancelled mid-way, item unavailable, payment declined) and what should the user see?
4. **Permissions (§2.2):** Which actions can each persona perform, what can an Admin do, and what (if anything) can a signed-out visitor do?

### Round 3 — Functional Details, Business Rules & Communications (§5, §6, §7)
1. **Inputs, Outputs & States (§5):** For the core MVP capabilities:
   - What specific information must the user enter (including **every prerequisite field** needed to produce downstream outputs—such as contact details for generated documents—plus allowed values, limits, and how the user edits/fixes uploaded or imported content afterward)?
   - What should appear when there is no data yet (empty), while waiting (loading), or when something fails (error)?
2. **Matching, Caps & State Lifecycles (§5, §6):**
   - **Define subjective words:** If the product "matches", "ranks", or finds "relevant" items, what exact rules decide a match—and how are **missing/unlisted fields** handled (e.g., a listing with no salary when the user set a minimum salary)?
   - **Caps & overflow:** For every numeric cap or batch size (e.g., "20–30 items/day" or "up to 50 sources"), what happens to **leftovers/overflow** (held for next run, ranked and dropped, or never marked seen?) and do sub-categories **share** the limit or have separate limits?
   - **Entity lifecycles & out-of-order updates:** For any item that changes status (orders, bookings, jobs, applications), what are all valid states, which transitions are allowed, what does cancelling/withdrawing do, and how are **out-of-order updates** handled (e.g., an older status arriving after a more advanced one)?
3. **External Connections & Sync Behaviour (§5, §6):** For any external service the product reads from or connects to (email inbox, calendar, job boards, payment provider):
   - Which **specific provider(s)** must be supported in MVP (e.g., Gmail only, Outlook too, or any provider)?
   - Is checking **manual or automatic**, how far back does it look (lookback window), and exactly what content is saved vs. discarded?
4. **Business Rules & Communications (§6, §7):** What other strict rules govern eligibility, pricing, cancellations, approvals, or expiry (with concrete worked examples, exact boundary wording, and exceptions)? What emails, text messages, or in-product notifications should users receive, what triggers each, and with what frequency caps?

### Round 4 — Platform, Privacy, Quality, Edge Cases, Operations & Risks (§8, §9, §10, §11, §13)
1. **Platform, Delivery & Distribution (§8 `NFR-008`, §10):**
   - Don't stop at "desktop" or "mobile": is it an **installed app** or a **local/hosted workspace opened in a browser**?
   - Which **operating systems** (Windows, macOS, Linux, iOS, Android) must be supported?
   - Who installs it, and if copies are shared with other people, how do they install it and receive updates?
2. **Privacy vs. External/AI Processing & Backup (§8 `NFR-003`, `NFR-007`):**
   - What personal data is collected, who sees it, how long is it kept, and can users delete it on request?
   - **External / AI processing check:** If the product uses smart generation, matching, or analysis on user data, is it acceptable for that data (e.g., resumes, documents, email snippets) to be sent to an **online AI or external processing service**, or must processing stay strictly on-device?
   - **Backup & portability:** If the user switches computers or devices, how do they back up and restore their saved records?
3. **Quality Expectations & Realistic Measurement (§8 `NFR-001`–`NFR-008`, §1.5):**
   - **Speed & Reliability (`NFR-001`, `NFR-002`):** How fast should key actions feel? For reliability, match the delivery model (uptime % for always-on hosted services; startup time, crash recovery, and zero data loss for local desktop/mobile apps).
   - **Accessibility, Languages, Scale:** Any accessibility standard, languages/regions/currencies, and expected scale (now / 1 yr / 3 yrs)?
   - **Metric measurement (§1.5):** Confirm how each `MET-xxx` will actually be measured (especially in private or single-user products where central tracking does not exist).
4. **Edge Cases, Ops & Third-Party Risks (§9, §10, §11, §13):**
   - **Edge cases:** Connection drops mid-action, concurrent/duplicate items, ambiguous or out-of-order updates, unexpected input.
   - **Day-to-day ops:** Who runs it, self-management controls, top ~5 support questions, and content editable without a developer.
   - **Third-party access & ToS risks:** Do any external sites or platforms restrict automated access, require sign-in, or risk blocking the product—and does that threaten any success metric (`MET-xxx`)? Plus key assumptions, dependencies, and Glossary terms.

---

## Impasse Detection & Resolution Protocol

An **impasse** prevents infinite questioning when the user genuinely cannot or does not want to provide an answer right now.

### Trigger Conditions (Any 1 triggers impasse)
1. **Explicit user signal:** User says "I don't know", "skip", "decide later", "we're stuck", "finalize as-is", or "stop asking".
2. **Retry cap reached:** The same blocking question remains unanswered or unmeasurable after **2 consecutive follow-up rounds**.
3. **External dependency:** The answer requires another stakeholder, legal counsel, or future market research not available in this session.

### Required Handling on Impasse
- **Low-risk reversible gap + user approves a default:** Record as `ASM-xxx` in §11 (`Type: assumption`, with `Impact if wrong` and `Mitigation / owner`).
- **Blocking unresolved gap:** Record as `Q-xxx` in §12 (`Status: open`, `Owner: human`, explicit `Blocks (IDs)`), AND add `Q-xxx` to frontmatter `handoff.blocking_questions`.
- **Never hide unknowns in prose** (no `TBD`, `TODO`, `???`, or silent guesses).
- **Document status:** Set frontmatter `status: needs-input` (never `ready-for-next-stage` while blocking questions remain or any of the 11 checklist items fail).
