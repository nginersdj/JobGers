# Decision areas: probing questions and common traps

Read the section for the area you are in. Use these as raw material for counter-questions; rephrase to fit the user's idea and level. Don't ask all of them.

## Contents
1. Purpose and success
2. Scale and load
3. Constraints
4. Data
5. System shape
6. Stack and platform
7. Integrations
8. Security and privacy
9. Operations
10. Risks and unknowns

## 1. Purpose and success
- Who is the first real user, and what do they do today instead?
- What is the one thing v1 must do well? What would you cut if the deadline halved?
- How will you know in 3 months that it worked (a number)?
- Trap: feature lists standing in for a purpose. Ask for the outcome, not the screens.

## 2. Scale and load
- How many users on day 1, in a year? How many concurrent at peak?
- What is the data growth per day or per user?
- Is traffic steady or spiky (launches, month-end, batch imports)?
- What latency is "fast enough" for the main action? Does anything truly need realtime?
- Trap: "it must scale." Ask: scale to what, and what is the cost of being wrong by 10x?

## 3. Constraints
- Team size, skills, and who maintains it after launch?
- Budget ceiling per month for infra? Deadline?
- Existing systems, accounts, or vendor commitments that must be reused?
- Compliance (GDPR, HIPAA, SOC 2, data residency)?
- Trap: choosing a stack the team can't operate. Ask who gets paged.

## 4. Data
- List the 5-10 core entities and how they relate.
- Where is the single source of truth for each?
- Which operations need strong consistency (money, inventory) versus eventual?
- Retention, deletion, export, and backup requirements?
- Trap: picking a database before knowing access patterns. Ask the top 5 queries first.

## 5. System shape
- Could one deployable unit handle this for the first year? What specifically would break?
- What work must happen outside the request (emails, imports, AI calls, reports)? Needs a queue?
- Which parts change at different rates or need different scaling?
- Trap: microservices for a team of one to three. Make them name the pain that justifies it.

## 6. Stack and platform
- Language/framework: which constraint from section 3 does it satisfy?
- Managed database/hosting versus self-run: who handles upgrades and failures?
- Web, mobile, or both? Native, cross-platform, or responsive web? Offline needed?
- Trap: resume-driven choices. Ask what the boring alternative would cost them.

## 7. Integrations
- Which third parties are on the critical path? What happens when each is down or slow?
- Rate limits, pricing at scale, data ownership, lock-in?
- Build versus buy for auth, payments, search, email, analytics.
- Webhooks or polling? Idempotency and retries?
- Trap: assuming the vendor API behaves like its marketing page. Suggest a small spike.

## 8. Security and privacy
- Who are the user roles and what can each do? Single-tenant or multi-tenant?
- What data is sensitive (PII, payments, health)? Who may see it?
- Auth: build, or use a managed provider and SSO?
- Secrets, audit logs, encryption at rest and in transit?
- Trap: "we'll add auth later." It shapes the data model, so decide now.

## 9. Operations
- Environments (dev, staging, prod) and how code reaches production?
- What do you need to see when it breaks: logs, metrics, alerts?
- Backup and restore: has the restore ever been tested?
- Expected monthly cost and what cost spike would hurt (egress, AI calls, per-seat vendors)?
- Trap: no observability until the first outage.

## 10. Risks and unknowns
- What is the single assumption that, if false, kills the project?
- What is the cheapest experiment that would test it?
- What are you most afraid to ask about?
- Which decisions here are hard to reverse? Have those had enough scrutiny?