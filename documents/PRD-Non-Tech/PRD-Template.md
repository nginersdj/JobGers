---
doc_type: prd
doc_id: PRD
product_name: "<name>"
version: 0.1
status: draft                 # draft | needs-input | ready-for-next-stage | approved
created: YYYY-MM-DD
updated: YYYY-MM-DD
owner: "<human owner>"
source_idea_ref: "§1.1"       # raw idea is preserved verbatim below
handoff:
  next_agent: architect       # reads this file to produce 02-TECH-DOC.md
  blocking_questions: []      # list of Q-ids that must be answered first
  counts:                     # agent fills these in for quick validation
    personas: 0
    journeys: 0
    functional_requirements: 0
    business_rules: 0
    quality_expectations: 0
    open_questions: 0
---

> **Writing rules for this document:** plain language only. No technology names, no database/API/server words. Describe what users see and what the product does, and why. Anything an engineer would decide goes to the Tech Doc, not here.

# 1. Overview

## 1.1 Original idea (verbatim, never edit)
> <paste the user's raw idea exactly as given>

## 1.2 Refined product statement
<2–4 sentences: who it is for, what it lets them do, why it is better than what they do today.>

## 1.3 Problem
- **Who has the problem:** PER-xxx
- **What the problem is today:** <current workaround and its pain>
- **Why now:** <trigger / opportunity>

## 1.4 Goals and non-goals
| ID | Goal | Linked metric |
|---|---|---|
| G-01 | <outcome> | MET-001 |

**Non-goals (explicitly out of scope):**
- <thing people might assume is included but is not>

## 1.5 Success metrics
| ID | Metric | How it is measured (in plain words) | Target | Time frame |
|---|---|---|---|---|
| MET-001 | <e.g. share of new users who finish setup> | <…> | <…> | <…> |

---

# 2. Users

## 2.1 Personas
### PER-001: <name / role>
- **Description:** <who they are>
- **Goals:** <what they want>
- **Frustrations today:** <…>
- **Experience level:** <beginner / expert with this kind of product>
- **Frequency of use:** <daily / occasionally>
- **Access context:** <phone, desktop, shared device, low connectivity…>

## 2.2 Roles and permissions
| Capability (plain words) | PER-001 | PER-002 | Admin | Not signed in |
|---|---|---|---|---|
| <e.g. view own history> | ✔ | ✔ | ✔ | ✘ |

---

# 3. Scope

## 3.1 Release slices
| Slice | Contains (FR ids) | Rationale |
|---|---|---|
| MVP | FR-001, FR-002 … | <smallest thing that proves the idea> |
| Next | … | … |
| Later / ideas | … | … |

## 3.2 Priority scale used below
`must` = product is not usable without it · `should` = important, can slip · `could` = nice to have · `wont` = deliberately excluded now

---

# 4. User journeys

> One block per journey. A journey is an end-to-end flow a persona goes through. Include the unhappy paths.

## JRN-001: <journey name>
- **Persona:** PER-001
- **Trigger:** <what makes the user start>
- **Goal / success state:** <what "done" looks like to the user>
- **Linked requirements:** FR-001, FR-002

| Step | Who acts | What they do | What the product does / shows | Alternate or failure path |
|---|---|---|---|---|
| 1 | User | <action> | <response, message, screen state> | <what if it goes wrong → see FR-0xx> |
| 2 | … | … | … | … |

**Screens / states involved:** <list by plain names: "Sign-up form", "Confirmation page">
**End state:** <what is true after the journey: what the user has, what the system has recorded (in plain words)>

---

# 5. Functional requirements

> Each requirement is one testable capability. Acceptance criteria are written as Given / When / Then so a tester (or an AI agent) can verify them without interpretation.

## FR-001: <short name>
- **Priority:** must
- **Persona(s):** PER-001
- **Journey(s):** JRN-001 (step 2)
- **Description:** <what the product must do, in plain language>
- **Why it matters:** <link to goal G-xx / metric MET-xxx>
- **Inputs from the user:** <fields / choices, with allowed values and limits in plain words>
- **Outputs to the user:** <what they see / receive>
- **Business rules applied:** BR-001
- **Acceptance criteria:**
  - **FR-001.AC1** Given <situation>, when <action>, then <observable result>.
  - **FR-001.AC2** Given <error situation>, when <action>, then <message / behaviour>.
- **Empty / loading / error behaviour:** <what the user sees in each>
- **Out of scope for this requirement:** <…>

*(repeat for each FR)*

---

# 6. Business rules

| ID | Rule (plain statement) | Applies to | Example | Exception |
|---|---|---|---|---|
| BR-001 | <e.g. a booking can be cancelled free up to 24h before start> | FR-004 | <worked example with numbers> | <…> |

---

# 7. Communications

| ID | Message / notification | Trigger | Audience | Channel preference (plain: email, text, in-product) | Content summary | Frequency limits |
|---|---|---|---|---|---|---|
| COM-001 | <…> | <…> | PER-001 | <…> | <…> | <…> |

---

# 8. Quality expectations (plain language, not technical)

| ID | Area | Expectation in user terms | Measurable target | Priority |
|---|---|---|---|---|
| NFR-001 | Speed | <"Search results feel instant"> | <"under 2 seconds for 95% of searches">| must |
| NFR-002 | Availability | <"Users can book at any time of day"> | <"down no more than X per month"> | should |
| NFR-003 | Privacy & data | <what personal data is collected, who sees it, how long it is kept, deletion on request> | <…> | must |
| NFR-004 | Accessibility | <who must be able to use it> | <standard if any> | should |
| NFR-005 | Languages / regions / currencies | <…> | <…> | … |
| NFR-006 | Expected scale | <users, volume now / in 1 yr / in 3 yrs> | <numbers> | must |
| NFR-007 | Compliance / legal | <rules that apply> | <…> | must |
| NFR-008 | Supported devices | <phones / browsers / offline needs> | <…> | … |

---

# 9. Edge cases and failure scenarios

| ID | Situation | Expected product behaviour | Related FR |
|---|---|---|---|
| EC-001 | <user loses connection halfway through payment> | <…> | FR-010 |
| EC-002 | <two users act on the same item at once> | <…> | FR-004 |
| EC-003 | <user abuses / spams / enters unexpected data> | <…> | … |

---

# 10. Administration and operations (non-technical)

- **Who runs the product day to day:** <role>
- **What they need to see or control:** <e.g. review reports, refund a customer, switch a feature off>
- **Support scenarios:** <the top 5 things users will ask support>
- **Content / data that must be manageable without a developer:** <…>

---

# 11. Dependencies, assumptions, risks

| ID | Type (dependency / assumption / risk) | Description | Impact if wrong | Mitigation / owner |
|---|---|---|---|---|
| ASM-001 | assumption | <…> | <…> | <…> |
| RISK-001 | risk | <…> | <…> | <…> |

---

# 12. Open questions

| ID | Question | Why it matters | Blocks (IDs) | Owner | Status (open / answered) | Answer |
|---|---|---|---|---|---|---|
| Q-001 | <…> | <…> | FR-003 | human | open | |

---

# 13. Glossary
| Term | Meaning in this product |
|---|---|
| <term> | <plain definition> |

---

# 14. Traceability summary (agent fills in)

| Goal / Metric | Journeys | Requirements |
|---|---|---|
| G-01 / MET-001 | JRN-001 | FR-001, FR-002 |

---

# 15. Validation checklist (agent must tick every box before setting status to `ready-for-next-stage`)

- [ ] Original idea preserved verbatim in §1.1
- [ ] Every persona appears in at least one journey
- [ ] Every journey has a failure path, and every step references the requirements it needs
- [ ] Every FR has priority, persona, journey link, ≥1 acceptance criterion in Given/When/Then, and error behaviour
- [ ] Every FR is linked to a goal or metric (no orphan features)
- [ ] Every business rule has a worked example
- [ ] Quality expectations have measurable numbers, or an open question explaining why not
- [ ] Roles/permission matrix covers every FR
- [ ] No technology terms appear anywhere (scan for: database, API, server, microservice, framework, cloud…)
- [ ] All unknowns are `Q-` or `ASM-` items, none are hidden in prose
- [ ] `handoff.counts` matches the document





your task is to create skills and agents orchestration inside folder
    @[.agents] to make a detailed tech PRD from a non tech PRD , the
  detailed PRD
    should follow the template @documents/PRD-Tech/PRD-Tech-template.md
  and
    final created should also be stored inside @documents/PRD-Tech/ .
    I want that the agent should ask multiple quesiton on tech decisions
  to be taken and suggest options for selecting the tradeoff(not have to
  include in PRD but need to be researched). agent should use web as well  
  if needed to validate anything. Main aim of these is to finalise  the
  tech related decision for a product idea.