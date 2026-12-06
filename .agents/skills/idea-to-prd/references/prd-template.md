# PRD template

Write for a smart non-technical reader. Plain language, short paragraphs, tables only where comparing. Broad yet informative: cover each section, keep each tight. Omit a section only if truly irrelevant, and say why in a line.

```markdown
# <Name>: Product Requirements

*Status: Draft · Date: <today> · Mode: New product | Feature on existing product*

## 1. Summary
Three to five sentences: what this is, for whom, why now, and the recommended direction.

## 2. Problem and audience
- Who has this problem, and in what situation
- What they do today instead, and why that falls short
- Why it matters (impact if solved)

## 3. Current state   *(existing product)*  /  Starting point   *(new product)*
What users can do today in this area, in plain language, including relevant limits. For a new product: what exists today (manual process, workaround, nothing).

## 4. Goals and non-goals
- Goals: 3-5 outcomes, stated as results for users or the business
- Non-goals: what this deliberately will not do (prevents scope creep)

## 5. How similar products handle this
For each of 3-5 products: approach, strengths, gaps, link. Then a short "Patterns" paragraph: table stakes, where products diverge, opportunities.

## 6. Options and tradeoffs
For each of 2-4 options:
- **What it is** (2-3 sentences)
- **Pros / Cons**
- **Best when** / **Risk if wrong**
- For existing products: **Fit with today's product** and **relative size** (small / medium / large)

Then a comparison table across the options on the 4-5 criteria that matter most here (e.g. user value, effort, risk, differentiation, time to first release).

**Recommendation:** which option and why, plus what would change your mind.

## 7. Proposed experience
Walk through the recommended option as a user would experience it: key steps, what they see, what happens when things go wrong. Plain prose or a numbered flow; no screens-as-code.

## 8. Scope
- **Must-have (first release)**
- **Nice-to-have**
- **Later / out for now**

## 9. Risks, assumptions, open questions
- Risks, each with a possible mitigation
- Assumptions we're relying on and haven't verified
- Open questions, each tagged with who can answer it
- *(existing product)* **What this touches:** areas of the product affected and the relative size of change, in product terms

## 10. Success measures
3-5 signals that would tell us it worked (adoption, task completion, retention, support load, revenue), with a rough target or direction where reasonable.

## Sources
Links used in section 5.
```