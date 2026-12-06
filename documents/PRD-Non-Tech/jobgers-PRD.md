---
doc_type: prd
doc_id: PRD
product_name: "Jobgers"
version: 0.1
status: ready-for-next-stage
created: 2026-12-03
updated: 2026-12-03
owner: "Product Owner (Active Job Seeker)"
source_idea_ref: "§1.1"
handoff:
  next_agent: architect
  blocking_questions: []
  counts:
    personas: 1
    journeys: 5
    functional_requirements: 11
    business_rules: 7
    quality_expectations: 8
    open_questions: 0
---

> **Writing rules for this document:** plain language only. No technology names, no database/API/server words. Describe what users see and what the product does, and why. Anything an engineer would decide goes to the Tech Doc, not here.

# 1. Overview

## 1.1 Original idea (verbatim, never edit)
> I want to make a tool that help me orchestrate my application process and help me search for new jobs on a daily basis. I want to automate my job applying as much as possible.

## 1.2 Refined product statement
Jobgers is a strictly single-user personal desktop workspace (packaged so another person can set up their own separate copy) that helps an active job seeker in India discover 20–30 new, non-duplicate job openings on demand from LinkedIn, watched company career pages, and public company hiring portals such as Greenhouse. When the user approves a listing, Jobgers prepares a role-tailored resume (strictly selecting, rephrasing, and reordering bullet points from the user's extended master resume without inventing anything), a tailored cover letter, and a recommended list of skills to mention. After the user applies directly using the job link and marks the role as Applied, Jobgers tracks every application and updates its progress automatically from incoming emails so no opportunity is forgotten.

## 1.3 Problem
- **Who has the problem:** PER-001
- **What the problem is today:** The job seeker manually checks LinkedIn and individual company career pages every day, manually edits and reshapes their resume for each opening, submits applications one by one, and tries to track progress by searching through their email inbox—frequently forgetting where and when they applied.
- **Why now:** The user is actively job searching right now and losing hours every day to repetitive manual searching, resume tailoring, and fragmented email tracking.

## 1.4 Goals and non-goals
| ID | Goal | Linked metric |
|---|---|---|
| G-01 | Surface 20–30 new, non-duplicated relevant job openings in India on demand without manual browsing across multiple sites | MET-001 |
| G-02 | Produce accurate, role-tailored application packs (customized resume, cover letter, and key skills to mention) strictly from the user's real career points | MET-002, MET-003 |
| G-03 | Maintain a single, reliable application tracker updated from incoming emails so the user never forgets where or when they applied | MET-004 |
| G-04 | Assist with personalized cold outreach to company hiring managers while keeping sending strictly manual | MET-005 |

**Non-goals (explicitly out of scope):**
- Automatically filling out or submitting application forms on external job sites on the user's behalf
- Submitting any application or sending any outreach message without the user performing the send action themselves
- Multi-user shared workspaces, team collaboration, or simultaneous multi-user access on a single copy
- Interview scheduling, interview preparation, or mock interviews
- Salary negotiation guidance or offer comparison tools
- Out-of-product notifications (such as alert emails or text messages)

## 1.5 Success metrics
| ID | Metric | How it is measured (in plain words) | Target | Time frame |
|---|---|---|---|---|
| MET-001 | Daily new unique job discovery | Count of new, non-duplicate relevant openings returned per user-triggered fetch | 20–30 new unique openings per daily run (when available across configured sources) | Within 14 days of first setup |
| MET-002 | Application preparation effort | Active time spent by the user preparing resume, cover letter, and skills list for an approved opening | Under 5 minutes per approved job (down from 15–20+ minutes manually) | Within 30 days of daily use |
| MET-003 | Resume truthfulness accuracy | Share of generated resumes containing zero fabricated roles, degrees, metrics, or skills not present in the extended master resume | 100% factual accuracy (0 invented claims) | Ongoing from day 1 |
| MET-004 | Application tracking completeness | Share of confirmed applications whose latest status matches the corresponding company emails without manual spreadsheet hunting | At least 90% of status-changing emails matched or flagged for review accurately | Within 30 days of active job search |
| MET-005 | Cold outreach readiness (Next slice) | Share of applied roles for which Jobgers surfaces at least one relevant hiring manager contact and a ready-to-review draft message | At least 70% of applied roles with an identified hiring manager contact | Within 30 days of Next slice release |

---

# 2. Users

## 2.1 Personas
### PER-001: Active Job Seeker (Personal Workspace Owner)
- **Description:** An individual professional actively searching for roles in India who uses their own personal copy of Jobgers (packaged cleanly so peers can also set up their own independent single-user copy).
- **Goals:** Discover 20–30 fresh, non-duplicate relevant openings on demand, get accurate tailored application materials quickly, never lose track of submitted applications, and optionally reach out to hiring managers.
- **Frustrations today:** Repetitive daily browsing across LinkedIn and company career pages, manually reshuffling resume points for every application, and losing track of where and when they applied across scattered emails.
- **Experience level:** Comfortable using desktop productivity tools and editing structured resume documents; wants accuracy and control rather than black-box automation.
- **Frequency of use:** Daily during an active job hunt.
- **Access context:** Personal desktop computer only (opens directly without a sign-in gate; standard desktop screen with an internet connection for fetching jobs, generating packs, and checking email).

## 2.2 Roles and permissions
> Jobgers is strictly single-user per personal copy and opens directly on the owner's desktop. The personal owner (`PER-001`) also serves as the sole operator (`Admin`) of their own copy. There is no separate signed-out public experience because the workspace is private to the owner's machine.

| Capability (plain words) | PER-001 | Admin (Self-Operator) | Not signed in |
|---|---|---|---|
| Configure master profile, extended resume points, and search preferences (FR-001) | ✔ | ✔ | ✘ |
| Manage job sources and pause or resume individual sources (FR-002) | ✔ | ✔ | ✘ |
| Trigger on-demand job discovery and view deduplicated job feed (FR-003) | ✔ | ✔ | ✘ |
| Review, approve, skip, and restore archived job listings (FR-004) | ✔ | ✔ | ✘ |
| Generate tailored application pack (resume, cover letter, skills list) for an approved job (FR-005) | ✔ | ✔ | ✘ |
| Edit, regenerate with custom guidance, and export/copy the application pack (FR-006) | ✔ | ✔ | ✘ |
| Confirm "Applied" status, manage Application Tracker, and export tracker spreadsheet (FR-007) | ✔ | ✔ | ✘ |
| Connect read-only email inbox, run email status checks, and resolve ambiguous email matches (FR-008) | ✔ | ✔ | ✘ |
| View/dismiss in-product notifications and delete individual items or all personal data (FR-009) | ✔ | ✔ | ✘ |
| Find hiring manager contacts and generate editable cold outreach drafts (FR-010) | ✔ | ✔ | ✘ |
| View application response insights and silent-application follow-up reminders (FR-011) | ✔ | ✔ | ✘ |

---

# 3. Scope

## 3.1 Release slices
| Slice | Contains (FR ids) | Rationale |
|---|---|---|
| MVP | FR-001, FR-002, FR-003, FR-004, FR-005, FR-006, FR-007, FR-008, FR-009 | Delivers the complete daily loop: setup extended master resume and sources, trigger daily deduplicated job discovery, approve roles, generate accurate tailored packs, confirm applied roles, and track status from email. |
| Next | FR-010 | Adds hiring manager contact discovery and cold outreach message drafting (for manual user sending) once the core discovery-to-tracking workflow is proven. |
| Later / ideas | FR-011 | Adds insights on which resume versions earn callbacks and gentle in-product reminders to follow up on silent applications. |

## 3.2 Priority scale used below
`must` = product is not usable without it · `should` = important, can slip · `could` = nice to have · `wont` = deliberately excluded now

---

# 4. User journeys

## JRN-001: First-time personal workspace setup
- **Persona:** PER-001
- **Trigger:** User opens their personal Jobgers desktop workspace for the first time to prepare for daily job searching.
- **Goal / success state:** Master extended resume points, India job search preferences, watched job sources, and read-only email connection are saved so Jobgers is ready for its first job fetch.
- **Linked requirements:** FR-001, FR-002, FR-008

| Step | Who acts | What they do | What the product does / shows | Alternate or failure path |
|---|---|---|---|---|
| 1 | User | Uploads or pastes their extended master resume document containing all career bullet points and enters target job titles, India locations/remote preference, experience level, optional INR salary floor, and exclusion terms. | Validates the document and preferences, saves them to personal records, and displays a "Profile Ready" summary. (FR-001) | If the resume file is empty, unreadable, or exceeds size limits, shows a clear plain-language error explaining how to fix it without losing other entered fields → see FR-001. |
| 2 | User | Enables LinkedIn, adds up to 50 company career pages, and selects public company hiring portals (such as Greenhouse) to monitor. | Saves the source list and checks that each web address is valid. (FR-002) | If a company career link is malformed or unreachable, highlights that specific entry so the user can correct or pause it while keeping valid sources active → see FR-002. |
| 3 | User | Grants read-only email inbox access so Jobgers can detect application status emails. | Confirms read-only connection is active and displays "Email Tracking Connected". (FR-008) | If the user declines or email authorization fails, displays a clear notice that tracking will work in manual-only mode until email is connected → see FR-008. |

**Screens / states involved:** "Welcome & Setup screen", "Master Resume & Preferences editor", "Job Sources manager", "Email Connection panel"
**End state:** The user's extended master resume, search preferences, active job sources, and optional read-only email connection are stored persistently in their personal workspace.

---

## JRN-002: On-demand daily job discovery and approval
- **Persona:** PER-001
- **Trigger:** User opens Jobgers for their daily job-hunting session and clicks "Fetch New Jobs".
- **Goal / success state:** User reviews today's deduplicated list of 20–30 new India job openings, skips irrelevant roles, and approves the roles they want tailored application packs for.
- **Linked requirements:** FR-003, FR-004, FR-009

| Step | Who acts | What they do | What the product does / shows | Alternate or failure path |
|---|---|---|---|---|
| 1 | User | Clicks "Fetch New Jobs" on the Daily Feed screen. | Displays a progress indicator showing which sources are being checked, removes duplicates seen in the last 60 days, and populates up to 20–30 new job listings with direct links. (FR-003) | If fewer than 20 new matches exist, displays all available new listings and suggests broadening preferences; if connection drops mid-fetch, keeps already-found listings and shows a Retry button → see FR-003, FR-009. |
| 2 | Product | Completes the fetch run. | Shows an in-product notification banner summarizing how many new unique openings were added (and any paused/failing source warnings). (FR-009) | If one source fails while others succeed, displays a partial-success notice identifying the failing source so the user can pause or inspect it → see FR-009. |
| 3 | User | Scans each listing's title, company, location, salary (if listed), and link, then clicks "Approve" on target roles or "Skip" on unwanted ones. | Moves approved jobs to the "Approved — Ready to Prepare" list and hides skipped jobs from the active feed. (FR-004) | If the user skips a job by mistake, they can open the Skipped/Archived view and restore it to the active feed → see FR-004. |

**Screens / states involved:** "Daily Job Feed", "In-Product Notification Banner", "Approved List", "Archived & Skipped Jobs view"
**End state:** Approved jobs are added to the preparation list for application pack generation, skipped jobs are removed from the active feed, and all seen listings are recorded for 60-day deduplication.

---

## JRN-003: Prepare tailored application pack, apply, and confirm
- **Persona:** PER-001
- **Trigger:** User opens an approved job listing to prepare their tailored application materials and submit their application on the company's site.
- **Goal / success state:** User exports an accurate customized resume and cover letter, applies directly on the external job link, and confirms "Applied" so the role enters the Application Tracker.
- **Linked requirements:** FR-005, FR-006, FR-007

| Step | Who acts | What they do | What the product does / shows | Alternate or failure path |
|---|---|---|---|---|
| 1 | User | Opens an approved job and clicks "Generate Application Pack". | Reads the job description and selects, rephrases, and reorders bullet points strictly from the user's extended master resume to produce a tailored resume, tailored cover letter, and recommended skills list. (FR-005) | If the job description cannot be read or generation fails due to a dropped connection, shows an error with options to paste the job description manually or retry → see FR-005. |
| 2 | User | Reviews the generated resume, cover letter, and skills list; optionally edits text directly or enters a short instruction (e.g., "emphasize system design points") to regenerate; then downloads the resume/cover letter as PDF and copies the skills list. | Updates the saved draft immediately on edit or regeneration, highlights which master resume points were selected, and provides downloadable PDF files and one-click copy confirmation. (FR-006) | If export fails or user wants to undo a regeneration, allows reverting to the previous generated version without losing edits → see FR-006. |
| 3 | User | Opens the original job link in their browser, completes and submits the application themselves, returns to Jobgers, and clicks "Mark as Applied". | Records the application date, company, role title, job link, and saved tailored resume version into the Application Tracker with status "Applied". (FR-007) | If the user decides not to apply after reviewing the external posting, they can click "Withdraw / Skip" instead of "Mark as Applied" so it does not enter the tracker → see FR-007. |

**Screens / states involved:** "Application Pack Workspace", "Resume & Cover Letter Editor", "External Job Link", "Application Tracker"
**End state:** The confirmed application and the exact tailored resume/cover letter used are permanently stored in the Application Tracker with status "Applied".

---

## JRN-004: Track application progress from email updates
- **Persona:** PER-001
- **Trigger:** User opens the Application Tracker or triggers an email status check to see responses from companies they applied to.
- **Goal / success state:** Tracked applications reflect the latest status from incoming company emails (including multiple distinct roles at the same company), with any ambiguous emails flagged for quick manual resolution.
- **Linked requirements:** FR-007, FR-008, FR-009

| Step | Who acts | What they do | What the product does / shows | Alternate or failure path |
|---|---|---|---|---|
| 1 | User | Opens the Application Tracker and clicks "Check Emails" (or views newly detected updates). | Scans the connected read-only inbox for messages matching tracked companies and roles, and updates high-confidence matches (e.g., Applied → Under Review → Interview → Offer / Rejected). (FR-008) | If email access expired or needs re-approval, displays an in-product prompt to reconnect email without altering existing tracker records → see FR-008. |
| 2 | Product | Detects a status change or an ambiguous email (such as a reply from a company where the user applied to two different roles). | Displays an in-product notification badge showing updated applications and flags ambiguous emails as "Needs Your Review" without overwriting either application. (FR-008, FR-009) | If an incoming email is unrelated (e.g., newsletter or promotional mail), ignores it automatically; if falsely flagged, user can click "Dismiss" → see FR-008, FR-009. |
| 3 | User | Reviews any flagged ambiguous email, links it to the specific application record, updates notes or overrides any status manually, or exports the tracker to a spreadsheet. | Saves the updated application status and timeline note, or downloads a spreadsheet file containing all tracked applications. (FR-007, FR-008) | If the user wants to remove an old or mistaken entry, they can delete the record with a confirmation prompt → see FR-007, FR-009. |

**Screens / states involved:** "Application Tracker Table", "Application Detail Timeline", "Ambiguous Email Review Drawer", "In-Product Notification Center"
**End state:** Every confirmed application shows accurate, up-to-date status and email history, including separate records when multiple roles were applied to at the same company.

---

## JRN-005: Hiring manager cold outreach and response review (Next / Later)
- **Persona:** PER-001
- **Trigger:** After marking a role as Applied, the user wants to reach out to the hiring manager personally or review which resume approaches get the best response.
- **Goal / success state:** User gets relevant hiring manager contact suggestions and an editable cold outreach message to send manually, and (in Later slice) can review callback insights and follow-up reminders.
- **Linked requirements:** FR-010, FR-011

| Step | Who acts | What they do | What the product does / shows | Alternate or failure path |
|---|---|---|---|---|
| 1 | User | Opens a tracked application and clicks "Find Hiring Manager & Draft Message". | Searches public company and professional profiles to list likely hiring manager contacts (name, role title, public profile link) and drafts a short personalized cold message referencing the role and the user's real background. (FR-010) | If no hiring manager contact can be identified with confidence, informs the user clearly and still provides an editable template message they can address manually → see FR-010. |
| 2 | User | Edits the draft message, clicks "Copy Message", sends it manually outside Jobgers, and marks outreach as "Sent". | Records the outreach date and contact on the application timeline without ever auto-sending anything. (FR-010) | If the user decides not to reach out, they can discard the draft with no effect on the application record → see FR-010. |
| 3 | User | Opens the "Insights & Follow-Ups" view (Later slice) to check response rates and silent applications. | Displays summary response rates across tracked applications and highlights roles with no response after 14 days so the user can decide whether to follow up. (FR-011) | If fewer than 5 applications have been tracked, displays a friendly empty-state message explaining that insights appear once more applications are logged → see FR-011. |

**Screens / states involved:** "Application Detail — Cold Outreach Panel", "Insights & Follow-Ups View"
**End state:** User has manually sent a tailored outreach message (logged in the tracker) and has clear visibility into application response patterns.

---

# 5. Functional requirements

## FR-001: Configure master profile, extended resume points, and search preferences
- **Priority:** must
- **Persona(s):** PER-001
- **Journey(s):** JRN-001 (step 1)
- **Description:** Allow the user to upload or paste their extended master resume document containing all career bullet points, and configure their India job search preferences (target job titles, preferred cities or remote-in-India, experience level, optional minimum salary in INR, and exclusion keywords or companies).
- **Why it matters:** Enables accurate daily matching (G-01) and provides the sole factual source for truthful resume tailoring (G-02, MET-003).
- **Inputs from the user:** Extended master resume document (structured resume source document, PDF, or Word file up to 10 MB, or pasted structured text); up to 10 target job titles; preferred India locations and/or remote toggle; experience level (e.g., Entry, Mid, Senior, Lead); optional minimum annual salary in INR; up to 50 exclusion keywords or excluded company names.
- **Outputs to the user:** Confirmation message ("Profile & Master Resume Saved"), parsed summary of available resume sections and bullet points, and editable preference summary.
- **Business rules applied:** BR-001
- **Acceptance criteria:**
  - **FR-001.AC1** Given the user is on the setup screen, when they upload a valid extended master resume document and save at least 1 target job title and India location preference, then Jobgers saves all entries persistently and displays a "Profile Ready" confirmation with a preview of the stored resume points.
  - **FR-001.AC2** Given the user uploads an empty, corrupted, or oversized (over 10 MB) resume file, when they attempt to save, then Jobgers blocks the upload and displays a plain-language error message explaining the issue while preserving all other entered preference fields.
- **Empty / loading / error behaviour:** *Empty:* Shows a guided checklist prompting the user to add their extended master resume and target titles. *Loading:* Shows "Reading your resume points..." progress indicator. *Error:* Displays an inline red message specifying the invalid field or unreadable file with a "Try another file" action.
- **Out of scope for this requirement:** Automatic resume writing from scratch without user-supplied career points.

## FR-002: Manage job sources and pause broken sources
- **Priority:** must
- **Persona(s):** PER-001
- **Journey(s):** JRN-001 (step 2)
- **Description:** Allow the user to enable LinkedIn, add or remove up to 50 specific company career pages, and add public company hiring portals (such as Greenhouse), as well as pause, edit, or resume any individual source without developer help.
- **Why it matters:** Ensures daily discovery covers all places the user currently checks manually (G-01, MET-001).
- **Inputs from the user:** Toggle for LinkedIn; company name and career page or hiring portal web address (up to 50 watched companies); pause/resume toggle per source; delete action per source.
- **Outputs to the user:** Organized list of configured job sources showing each source's status (Active, Paused, or Needs Attention) and last checked date.
- **Business rules applied:** BR-003
- **Acceptance criteria:**
  - **FR-002.AC1** Given the user adds a valid company career page or Greenhouse hiring portal address, when they click Save, then the source appears in their active sources list and is included in the next triggered job fetch.
  - **FR-002.AC2** Given a previously added source fails during a fetch or the user enters an invalid web address, when they view the Job Sources screen, then Jobgers marks that source as "Needs Attention" with a clear reason and lets the user edit or pause it without blocking other active sources.
- **Empty / loading / error behaviour:** *Empty:* Prompts the user to enable LinkedIn and add at least one company career page or hiring portal. *Loading:* Displays "Checking source link..." while validating a new address. *Error:* Highlights the specific broken link with an inline message ("This link could not be reached—check the address or pause this source").
- **Out of scope for this requirement:** Automatically creating user accounts on job boards or bypassing private login-only portals.

## FR-003: Trigger on-demand daily job discovery and view deduplicated feed
- **Priority:** must
- **Persona(s):** PER-001
- **Journey(s):** JRN-002 (step 1)
- **Description:** Allow the user to manually trigger a job fetch that checks all active configured sources (LinkedIn, watched company career pages, and public hiring portals like Greenhouse), filters against preferences and exclusions, removes duplicates seen in the last 60 days across all sources, and presents 20–30 new unique India job openings with direct links.
- **Why it matters:** Directly fulfills daily discovery of 20–30 non-duplicated openings without manual browsing (G-01, MET-001).
- **Inputs from the user:** Click on "Fetch New Jobs" button; optional filter/sort controls on the feed (by company, source, posted date, or location).
- **Outputs to the user:** A clean Daily Feed listing each new opening's job title, company name, India location/remote tag, salary (in INR if published), source label, date found, and direct job link, plus a run summary showing total new unique openings found.
- **Business rules applied:** BR-002, BR-003
- **Acceptance criteria:**
  - **FR-003.AC1** Given the user has configured preferences and at least one active source, when they click "Fetch New Jobs", then Jobgers fetches matching openings, excludes any duplicate seen within the last 60 days across sources, and displays up to 20–30 new unique listings with working links.
  - **FR-003.AC2** Given fewer than 20 new unique matches exist across all active sources, when the fetch completes, then Jobgers displays all found new listings and shows a helpful notice suggesting the user broaden search titles or add more sources.
  - **FR-003.AC3** Given the internet connection drops mid-fetch, when the interruption occurs, then Jobgers preserves any listings already retrieved during that run and displays a clear error banner with a "Retry Fetch" button.
- **Empty / loading / error behaviour:** *Empty:* Displays "No fetched jobs yet—click Fetch New Jobs to run your search." *Loading:* Shows live progress text ("Checking LinkedIn, Greenhouse, and watched companies...") without freezing navigation to the tracker. *Error:* Shows a clear top banner naming which source(s) failed and a "Retry" button.
- **Out of scope for this requirement:** Automatic scheduled background fetching without user trigger.

## FR-004: Review, approve, skip, and restore job openings
- **Priority:** must
- **Persona(s):** PER-001
- **Journey(s):** JRN-002 (step 3)
- **Description:** Allow the user to triage fetched job openings by marking each as "Approve" (moving it to the application preparation list) or "Skip" (hiding it from the active feed), while auto-archiving unreviewed listings after 14 days and allowing restoration from the archive.
- **Why it matters:** Keeps the user in full control of which roles receive tailored application packs and prevents feed clutter (G-01, G-02).
- **Inputs from the user:** Click "Approve" or "Skip" on a job card; search or filter in the Skipped/Archived view; click "Restore" on an archived or skipped listing.
- **Outputs to the user:** Immediate removal of the triaged card from the Daily Feed, updated count badges on "Approved" and "Archived", and an undo toast for accidental skips.
- **Business rules applied:** BR-005
- **Acceptance criteria:**
  - **FR-004.AC1** Given a new job appears in the Daily Feed, when the user clicks "Approve", then the listing moves to the "Approved — Ready to Prepare" list and is ready for application pack generation.
  - **FR-004.AC2** Given an unreviewed job has remained in the Daily Feed for 14 days, when the user opens Jobgers on day 15, then the job is moved automatically to the Archived list and can still be searched and restored by the user.
  - **FR-004.AC3** Given the user skips a job by mistake, when they click "Undo" or open Archived/Skipped and click "Restore", then the job returns to the active feed without losing its details.
- **Empty / loading / error behaviour:** *Empty:* Shows "All caught up! No unreviewed jobs left in today's feed." *Loading:* Instant visual transition with brief confirmation indicator. *Error:* If saving the triage action fails, keeps the card in place and shows "Could not save your choice—please try again."
- **Out of scope for this requirement:** Bulk automatic approval of all fetched jobs without user review.

## FR-005: Generate tailored application pack for an approved job
- **Priority:** must
- **Persona(s):** PER-001
- **Journey(s):** JRN-003 (step 1)
- **Description:** For any approved job opening, generate a complete tailored application pack consisting of: (1) a customized resume built strictly by selecting, rephrasing, and reordering bullet points from the user's extended master resume (never inventing facts), (2) a tailored cover letter, and (3) a recommended set of key skills to highlight during the application.
- **Why it matters:** Cuts manual tailoring time dramatically while guaranteeing 100% factual accuracy (G-02, MET-002, MET-003).
- **Inputs from the user:** Selection of an approved job; click "Generate Application Pack"; optional manual paste of the job description if the external listing text was incomplete.
- **Outputs to the user:** Side-by-side or tabbed view displaying the customized resume preview, tailored cover letter, and bulleted list of recommended skills to mention, plus a clear mapping indicator showing that all points come from the master resume.
- **Business rules applied:** BR-001
- **Acceptance criteria:**
  - **FR-005.AC1** Given an approved job with a readable job description and a saved extended master resume, when the user clicks "Generate Application Pack", then Jobgers produces a tailored resume, cover letter, and skills list where 100% of roles, degrees, metrics, and skills originate strictly from the user's master resume.
  - **FR-005.AC2** Given the external job link does not provide readable job description text, when the user clicks "Generate Application Pack", then Jobgers prompts the user to paste the job description text manually instead of generating a generic or inaccurate pack.
- **Empty / loading / error behaviour:** *Empty:* Shows "Select an approved job and click Generate Application Pack to tailor your materials." *Loading:* Shows "Selecting your best matching resume points and drafting cover letter..." status message. *Error:* Displays "Could not generate the pack right now—check your connection and click Retry" without discarding the approved job.
- **Out of scope for this requirement:** Inventing new job experience, credentials, or skills not present in the user's extended master resume.

## FR-006: Edit, regenerate, and export/copy the tailored application pack
- **Priority:** must
- **Persona(s):** PER-001
- **Journey(s):** JRN-003 (step 2)
- **Description:** Allow the user to directly edit the generated resume, cover letter, and skills list inside Jobgers, regenerate any part with a short custom instruction (e.g., "emphasize leadership impact"), revert to the prior version if desired, download the resume and cover letter as PDF (and editable source/text copy), and one-click copy the cover letter or skills list.
- **Why it matters:** Keeps the user in full control of final wording and ensures fast, accurate handoff to the external application site (G-02, MET-002, MET-003).
- **Inputs from the user:** Direct text edits; optional short regeneration guidance (up to 300 characters); click "Regenerate", "Revert", "Download PDF", or "Copy".
- **Outputs to the user:** Updated live preview, downloadable PDF files named cleanly (e.g., `Resume-Company-Role.pdf`), and a brief "Copied!" confirmation indicator.
- **Business rules applied:** BR-001
- **Acceptance criteria:**
  - **FR-006.AC1** Given a generated application pack is open, when the user enters a regeneration instruction (such as "emphasize distributed systems points") and clicks "Regenerate", then Jobgers updates the draft while still obeying BR-001 (no fabricated claims) and keeps the previous version available to revert.
  - **FR-006.AC2** Given the user finishes reviewing and editing their tailored resume and cover letter, when they click "Download PDF" or "Copy", then Jobgers saves their latest edits and delivers a properly formatted PDF file or copies the exact text to the clipboard.
  - **FR-006.AC3** Given PDF export encounters a formatting error, when the user clicks "Download PDF", then Jobgers displays a clear error message explaining the issue and still allows copying or downloading the plain/source text so the user is never blocked.
- **Empty / loading / error behaviour:** *Empty:* Export buttons remain disabled until an application pack has been generated. *Loading:* Shows "Regenerating draft..." or "Preparing PDF..." while processing. *Error:* Preserves all user edits in the editor and displays a clear inline retry banner.
- **Out of scope for this requirement:** Uploading the exported files directly into external job portals automatically.

## FR-007: Confirm "Applied" status and manage the Application Tracker
- **Priority:** must
- **Persona(s):** PER-001
- **Journey(s):** JRN-003 (step 3), JRN-004 (step 3)
- **Description:** Allow the user to explicitly mark an approved job as "Applied" after submitting on the external site, adding it to the persistent Application Tracker with company name, role title, job link, application date, exact tailored resume/cover letter used, current status (*Applied*, *Under Review*, *Interview*, *Offer*, *Rejected*, *Withdrawn*), and personal notes. Supports tracking multiple distinct applications to the same company separately, manual status overrides, searching/filtering, and exporting the tracker as a spreadsheet file.
- **Why it matters:** Eliminates forgotten applications and creates a single reliable record of every submission (G-03, MET-004).
- **Inputs from the user:** Click "Mark as Applied" (with optional custom application date if applied earlier); manual status selection; free-text notes; search/filter criteria; click "Export Spreadsheet".
- **Outputs to the user:** Searchable Application Tracker table and individual Application Detail timeline view showing all stored details and linked tailored documents; downloadable spreadsheet file on export.
- **Business rules applied:** BR-004
- **Acceptance criteria:**
  - **FR-007.AC1** Given the user has applied externally to an approved job, when they click "Mark as Applied", then Jobgers adds a new entry to the Application Tracker with status "Applied", today's date, the job link, and the linked tailored resume version.
  - **FR-007.AC2** Given the user applies to two different roles at the same company (e.g., "Senior Product Engineer" and "Platform Engineer" at Acme India), when they mark both as Applied, then Jobgers stores and displays both as distinct tracked applications without merging or overwriting either record.
  - **FR-007.AC3** Given the user wants a backup or offline copy of their applications, when they click "Export Spreadsheet", then Jobgers downloads a complete spreadsheet file containing all tracked applications and their current statuses.
- **Empty / loading / error behaviour:** *Empty:* Displays "No tracked applications yet—mark an approved job as Applied after submitting to start tracking." *Loading:* Displays brief loading state while loading large history or generating export. *Error:* If saving a note or status change fails, keeps the unsaved text visible and prompts "Save failed—click Retry."
- **Out of scope for this requirement:** Automatically adding jobs to the tracker without the user confirming they applied.

## FR-008: Read-only email connection and automatic application status tracking
- **Priority:** must
- **Persona(s):** PER-001
- **Journey(s):** JRN-001 (step 3), JRN-004 (steps 1–3)
- **Description:** Allow the user to connect their email inbox with strictly read-only permission so Jobgers can scan incoming emails for responses related to tracked applications, automatically update high-confidence status changes (*Applied → Under Review → Interview → Offer / Rejected*), and flag any ambiguous email (such as a reply from a company where the user applied to multiple roles) for quick manual assignment.
- **Why it matters:** Removes manual inbox hunting and keeps the Application Tracker accurate automatically (G-03, MET-004).
- **Inputs from the user:** Authorize or disconnect read-only email access; click "Check Emails"; for flagged ambiguous emails, select the matching application or click "Dismiss / Not an application update".
- **Outputs to the user:** Updated application statuses with attached email subject, date, and brief summary snippet on the application timeline; a "Needs Your Review" list for ambiguous emails.
- **Business rules applied:** BR-004, BR-006
- **Acceptance criteria:**
  - **FR-008.AC1** Given a tracked application exists for "Acme India — Senior Engineer" and a clear interview invitation email arrives referencing that company and role, when the user runs an email check, then Jobgers updates the application status to "Interview" and logs the email date and summary on the application timeline.
  - **FR-008.AC2** Given the user has two active tracked applications at the same company and an incoming email mentions only the company name without specifying the role, when Jobgers scans the email, then Jobgers does NOT overwrite either application and instead flags the email in-product for the user to link manually or dismiss.
  - **FR-008.AC3** Given email authorization has expired or been revoked, when an email check runs, then Jobgers leaves all existing tracker records untouched and displays an in-product banner prompting the user to reconnect email.
- **Empty / loading / error behaviour:** *Empty:* Shows "Email not connected—connect read-only email access to track responses automatically." *Loading:* Shows "Checking recent emails for application updates..." indicator. *Error:* Displays clear reconnect or retry guidance without losing any tracker data.
- **Out of scope for this requirement:** Sending, replying to, deleting, or modifying any emails in the user's inbox.

## FR-009: In-product notifications and personal data deletion controls
- **Priority:** should
- **Persona(s):** PER-001
- **Journey(s):** JRN-002 (step 2), JRN-004 (step 2)
- **Description:** Provide an in-product notification center (badges and dismissible banners inside Jobgers only—no external emails or texts) for job fetch summaries, email status updates, ambiguous email flags, and source/email errors, alongside immediate self-service controls to delete any individual job, document, tracker entry, or all personal data.
- **Why it matters:** Keeps the user informed inside the workspace without external noise and ensures full privacy and ownership over personal data (G-01, G-03, NFR-003).
- **Inputs from the user:** Click notification bell/banner to inspect or dismiss notifications; click "Delete" on an individual record or "Clear All Personal Data" (with confirmation step) in Settings.
- **Outputs to the user:** Unread notification count badge, clear chronological list of in-product alerts with direct links to affected items, and immediate confirmation when data is deleted.
- **Business rules applied:** BR-006
- **Acceptance criteria:**
  - **FR-009.AC1** Given a job fetch finishes or an email check detects a status change or ambiguous email, when the user is viewing Jobgers, then an in-product notification appears with a direct link to the relevant feed or tracker item and zero external emails or text messages are sent.
  - **FR-009.AC2** Given the user requests deletion of a specific tracked application or selects "Clear All Personal Data" and confirms, when the action runs, then Jobgers permanently removes the selected personal records immediately and confirms completion.
- **Empty / loading / error behaviour:** *Empty:* Notification panel displays "No new notifications." *Loading:* Brief confirmation spinner during full data clear. *Error:* If a deletion fails, displays "Could not delete the selected item—please retry" and keeps the state consistent.
- **Out of scope for this requirement:** Out-of-product email digests, SMS alerts, or mobile push notifications.

## FR-010: Hiring manager contact discovery and cold outreach drafting (Next slice)
- **Priority:** should
- **Persona(s):** PER-001
- **Journey(s):** JRN-005 (steps 1–2)
- **Description:** For any tracked application, search public company and professional information to suggest relevant hiring manager contacts (name, title, public profile link) and prepare a short, editable cold outreach message referencing the specific role and the user's real background so the user can copy and send it manually.
- **Why it matters:** Improves response rates by making targeted cold outreach fast while keeping sending strictly human-controlled (G-04, MET-005).
- **Inputs from the user:** Click "Find Hiring Manager & Draft Message" on a tracked application; edit draft text; click "Copy Message"; optional toggle "Mark Outreach Sent" with date.
- **Outputs to the user:** List of up to 5 suggested hiring manager contacts with profile links, an editable personalized message draft, and an outreach status badge on the application timeline.
- **Business rules applied:** BR-001, BR-007
- **Acceptance criteria:**
  - **FR-010.AC1** Given a tracked application exists, when the user clicks "Find Hiring Manager & Draft Message", then Jobgers displays relevant publicly listed hiring manager contacts (when found) and an editable personalized outreach draft that uses only real background points from the user's master resume.
  - **FR-010.AC2** Given no confident hiring manager contact is found for a company, when the search completes, then Jobgers states clearly that no contact was confirmed and still provides a role-tailored message template the user can copy and send manually.
- **Empty / loading / error behaviour:** *Empty:* Shows "No outreach drafted yet—click Find Hiring Manager & Draft Message to prepare a note." *Loading:* Shows "Looking up hiring manager contacts and drafting your note..." indicator. *Error:* Displays "Contact lookup unavailable right now—you can still draft and copy a message manually."
- **Out of scope for this requirement:** Automatically sending LinkedIn messages, InMails, or cold emails on the user's behalf.

## FR-011: Application response insights and follow-up reminders (Later slice)
- **Priority:** could
- **Persona(s):** PER-001
- **Journey(s):** JRN-005 (step 3)
- **Description:** Provide a simple in-product summary showing application counts by status, response rate over time, and gentle in-product reminders highlighting tracked applications that have remained in "Applied" status with no email response for 14 or more days.
- **Why it matters:** Helps the user see which tailored resume emphasis works best and avoid letting silent applications go cold (G-02, G-03).
- **Inputs from the user:** Open "Insights & Follow-Ups" view; optionally filter by date range or dismiss a follow-up reminder.
- **Outputs to the user:** Visual summary of total applied, interview rate, and rejection rate, plus a list of silent applications eligible for a manual follow-up.
- **Business rules applied:** BR-004
- **Acceptance criteria:**
  - **FR-011.AC1** Given the user has at least 5 tracked applications, when they open "Insights & Follow-Ups", then Jobgers displays accurate counts by status, overall response percentage, and flags any application with no update for 14+ days.
  - **FR-011.AC2** Given the user has fewer than 5 tracked applications, when they open "Insights & Follow-Ups", then Jobgers shows a friendly message explaining how many more tracked applications are needed for meaningful summary rates while still listing any 14-day silent applications.
- **Empty / loading / error behaviour:** *Empty:* Displays "Track at least 5 applications to see response trends here." *Loading:* Brief loading indicator while calculating summaries. *Error:* Shows "Could not load summary right now—click Retry."
- **Out of scope for this requirement:** Automated follow-up email sending or market-wide salary benchmarking.

---

# 6. Business rules

| ID | Rule (plain statement) | Applies to | Example | Exception |
|---|---|---|---|---|
| BR-001 | **Strict Truthfulness (Selection-Only Tailoring):** Tailored resumes, cover letters, and outreach drafts may only select, rephrase, and reorder real experience, projects, education, and skills from the user's extended master resume; Jobgers must never fabricate or invent any claim. | FR-001, FR-005, FR-006, FR-010 | User's master resume has 18 bullet points across 3 past roles (none mentioning public speaking). For a job asking for public speaking and team leadership, Jobgers selects and reorders 8 real team-leadership bullets from the master resume and omits public speaking instead of inventing it. | None—no fabrication is permitted under any circumstance. |
| BR-002 | **60-Day Cross-Source Deduplication:** A fetched job opening is treated as a duplicate and hidden if the exact job link, or the same company + job title + city/remote location, was already fetched within the last 60 days across any configured source. | FR-003 | On Dec 3, "Razorpay — Senior Engineer — Bengaluru" is found on both LinkedIn and Razorpay's Greenhouse board. Jobgers shows it once. If it reappears on Dec 20 (17 days later), it is hidden as a duplicate. On Feb 5 (64 days later), it may appear again as a fresh opening. | User may manually view and restore a previously skipped or archived job from the Archive view. |
| BR-003 | **User-Triggered Discovery Only:** Job discovery runs exclusively when the user manually clicks "Fetch New Jobs" (never automatically in the background), targeting 20–30 new unique matching openings per run. | FR-002, FR-003 | User opens Jobgers at 10:30 AM and clicks "Fetch New Jobs"; Jobgers checks active sources and returns 26 new unique openings. If the user does not click the button on Sunday, zero fetches occur that day. | None. |
| BR-004 | **Explicit Applied Confirmation & Separate Multi-Role Tracking:** Only jobs the user explicitly marks as "Applied" enter the Application Tracker, and each applied role is stored as an independent record even when multiple roles belong to the same company. | FR-007, FR-008, FR-011 | User approves 10 jobs, generates packs for 6, and clicks "Mark as Applied" on 4—including both "Data Engineer" and "Analytics Engineer" at Swiggy. Only those 4 appear in the tracker, with the two Swiggy roles tracked as 2 separate rows. | User may manually log an external application directly into the tracker if they found it outside Jobgers. |
| BR-005 | **14-Day Feed Auto-Archive:** Unreviewed job openings left in the Daily Feed without being Approved or Skipped automatically move to the Archived list after 14 days so the active feed stays focused. | FR-004 | A job fetched on Dec 1 that is never clicked moves automatically to Archived on Dec 15 (14 days later). | User can search Archived jobs and click "Restore" at any time to bring a role back into active review. |
| BR-006 | **High-Confidence Email Matching Only:** Incoming emails automatically update a tracked application's status only when company and role match with high confidence; any ambiguous email (especially when multiple roles exist at the same company) is flagged for manual user review instead of guessing. | FR-008, FR-009 | User applied to 2 roles at Zepto. An email arrives with subject "Update on your Zepto application" without naming the role. Jobgers keeps both Zepto records unchanged and raises an in-product notification so the user can assign the email to the right role or dismiss it. | User can always manually override any application's status directly in the tracker. |
| BR-007 | **Manual-Send-Only Cold Outreach:** Jobgers may discover hiring manager contacts and draft personalized outreach messages, but must never send any message automatically on the user's behalf. | FR-010 | For an applied role at PhonePe, Jobgers lists 2 engineering managers and prepares a 4-sentence draft message. The user edits sentence 2, copies the text, and sends it themselves outside Jobgers. | None. |

---

# 7. Communications

| ID | Message / notification | Trigger | Audience | Channel preference (plain: email, text, in-product) | Content summary | Frequency limits |
|---|---|---|---|---|---|---|
| COM-001 | Job fetch completed summary | User-triggered job fetch finishes | PER-001 | In-product only | Count of new unique openings added (e.g., "24 new openings found"), plus notice if fewer than 20 matches were found or if a source failed | Once per triggered fetch run |
| COM-002 | Application status updated from email | Email check matches a clear status change (Under Review, Interview, Offer, Rejected) | PER-001 | In-product only | Company name, role title, old status → new status, and link to open the application timeline | Batched per email check run (grouped if multiple updates arrive together) |
| COM-003 | Ambiguous email needs review | Email check finds a likely company reply that cannot be matched with high confidence (e.g., multiple roles at the same company) | PER-001 | In-product only | Sender, email subject, matched company, and direct buttons to assign to a specific tracked role or dismiss | Once per ambiguous email until resolved or dismissed |
| COM-004 | Source or email connection issue | A watched company career page/portal fails to load or read-only email permission expires | PER-001 | In-product only | Name of affected source or email connection, plain-language reason, and direct "Fix / Pause / Reconnect" action | Once per affected source per failed run (no repeated popups while paused) |
| COM-005 | Silent application follow-up reminder (Later slice) | A tracked application stays in "Applied" with no email update for 14+ days | PER-001 | In-product only | Company name, role title, days since applying, and option to mark followed-up or dismiss | At most once per application per 14-day quiet period |

---

# 8. Quality expectations (plain language, not technical)

| ID | Area | Expectation in user terms | Measurable target | Priority |
|---|---|---|---|---|
| NFR-001 | Accuracy & Speed | Accuracy of job matching, deduplication, and factual resume tailoring is prioritized over raw speed; wait times remain reasonable for daily desktop use | 0% invented resume claims; ≥95% duplicate removal across configured sources; triggered job fetch completes within 10 minutes; application pack generation completes within 2 minutes; feed and tracker navigation responds within 3 seconds for 95% of actions | must |
| NFR-002 | Availability | User can open their personal Jobgers workspace on their desktop whenever they want to review saved jobs or track applications | Available 99% of the time when launched on the user's desktop; saved feed and tracker records remain viewable offline, while fetching new jobs, generating packs, and checking email require an active internet connection | should |
| NFR-003 | Privacy & data | Extended master resume points, tailored resumes/cover letters, watched sources, job links, tracked applications, and matched email snippets are stored persistently and privately for the single user only; email access is strictly read-only | 100% single-user isolation per copy; read-only email scope only; records retained until the user deletes individual items or clears all personal data, with deletion completing immediately (under 5 seconds) | must |
| NFR-004 | Accessibility | Clear desktop layout with legible typography, strong contrast, and keyboard navigation for daily review | Meets standard desktop readability and keyboard navigation basics (WCAG 2.1 Level AA contrast and focus order for core flows) | should |
| NFR-005 | Languages / regions / currencies | English-only interface tailored for job seekers applying to roles in India | 1 language (English); 1 target region (India, including Indian cities and remote-in-India roles); 1 primary currency (INR / ₹) | must |
| NFR-006 | Expected scale | Minimal individual scale per copy, packaged cleanly so another person can run their own independent single-user copy | 1 active user per copy; 20–30 fetched jobs/day (~600–900/month) and up to 500 tracked applications per active job search; 1 personal user now, up to 10 independent personal copies in 1 year, up to 50 in 3 years | must |
| NFR-007 | Compliance / legal | Respects public job-listing access rules and user-authorized read-only email scanning; protects personal career data under India's data-privacy expectations | 100% user-authorized read-only email access; zero automated form submission or impersonation; full user-initiated data export and deletion aligned with India DPDP Act principles | must |
| NFR-008 | Supported devices | Desktop computer experience only, opening directly on the user's personal machine | Supports modern desktop screens (minimum 1280×720 resolution); mobile phones and tablets are not required | must |

---

# 9. Edge cases and failure scenarios

| ID | Situation | Expected product behaviour | Related FR |
|---|---|---|---|
| EC-001 | Internet connection drops halfway through a triggered job fetch or while generating an application pack | Preserves any job listings already collected during that run and keeps all existing tracker records and manual edits intact; displays a clear in-product notice with a "Retry" button | FR-003, FR-005, FR-009 |
| EC-002 | The exact same job opening appears on both LinkedIn and a company's Greenhouse hiring portal during the same fetch | Detects the match via BR-002 and displays only a single combined listing in the Daily Feed so the user never sees duplicate cards | FR-003 |
| EC-003 | User applies to two different roles at the same company and receives a generic status email that does not name which role it refers to | Keeps both tracked applications stored separately without overwriting either; flags the email in-product as "Needs Your Review" so the user can assign it to the correct role or dismiss it | FR-007, FR-008, FR-009 |
| EC-004 | User uploads an empty or corrupted master resume file, or enters a broken company career page link | Rejects invalid resume uploads with a clear plain-language explanation without wiping other preferences; marks broken source links as "Needs Attention" while allowing all other valid sources to continue working | FR-001, FR-002 |
| EC-005 | A job listing's external page has no readable job description text or has already closed when the user tries to generate an application pack | Alerts the user that the listing text could not be read, offers a text box to paste the job description manually, or lets the user skip/remove the expired listing cleanly | FR-004, FR-005 |

---

# 10. Administration and operations (non-technical)

- **Who runs the product day to day:** The job seeker themselves (`PER-001`), operating their own single-user personal copy of Jobgers (with the workspace packaged so another individual can run their own separate copy).
- **What they need to see or control:**
  - Edit or replace their extended master resume bullet points and search preferences at any time
  - Add, edit, pause, or remove watched company career pages and public hiring portals (such as Greenhouse)
  - Connect, pause, or reconnect read-only email inbox access
  - Manually override any tracked application status or resolve flagged ambiguous emails
  - Export their complete Application Tracker to a spreadsheet file
  - Delete individual records or clear all personal data immediately
- **Support scenarios:**
  1. "Why did a watched company career page stop returning jobs?" (User sees source status "Needs Attention" and can update the link or pause it.)
  2. "Why did Jobgers find fewer than 20 jobs today?" (User sees a clear summary explaining all configured sources were checked and suggesting broader filters or additional companies.)
  3. "An email from a company where I applied to two roles didn't auto-update my tracker." (User sees the flagged email in the Ambiguous Email Review drawer and links it in one click.)
  4. "My email status check stopped working." (User sees an in-product prompt explaining read-only email permission expired and clicks "Reconnect".)
  5. "I want to tweak a bullet point or emphasize a different skill in my tailored resume." (User edits directly in the workspace or clicks Regenerate with a short instruction.)
- **Content / data that must be manageable without a developer:** Extended master resume points, target job titles, India locations, INR salary floor, exclusion keywords/companies, watched company career pages and hiring portals, tailored resume/cover letter text, application tracker statuses/notes, and cold outreach message drafts.

---

# 11. Dependencies, assumptions, risks

| ID | Type (dependency / assumption / risk) | Description | Impact if wrong | Mitigation / owner |
|---|---|---|---|---|
| DEP-001 | dependency | Public accessibility of job listings on LinkedIn, watched company career pages, and public hiring portals such as Greenhouse | Fewer than 20–30 new openings found per triggered run or individual sources failing to load | Support multiple independent sources, allow pausing/editing individual sources, and let the user paste a job description manually if needed (Owner: Product Owner) |
| DEP-002 | dependency | User's email provider allowing read-only inbox access for scanning application updates | Automatic email status updates stop working until re-authorized | Keep full manual tracker editing available at all times and show an in-product reconnect prompt when permission expires (Owner: Product Owner) |
| ASM-001 | assumption | The user maintains an extended master resume document containing rich, truthful career bullet points that cover their target roles in India | Tailored resumes may feel thin if the master resume lacks enough detail across target roles | Provide clear setup guidance encouraging comprehensive master resume points and allow easy updates anytime (Owner: Product Owner) |
| ASM-002 | assumption | Each shared copy of Jobgers is used strictly by one individual on their personal desktop without needing multi-user sign-in | If two people tried to share one live copy, their resumes, preferences, and trackers would collide | Package Jobgers explicitly as a single-user personal workspace with clear documentation that each person runs their own separate copy (Owner: Product Owner) |
| RISK-001 | risk | Job boards or company career pages change their layout or restrict frequent lookups | A previously working job source stops returning new listings | Surface per-source "Needs Attention" alerts in-product, preserve results from working sources, and keep discovery strictly manual/on-demand rather than aggressive background polling (Owner: Product Owner) |
| RISK-002 | risk | Tailored resume rephrasing could subtly distort a fact or exaggerate a metric from the master resume | User submits an inaccurate resume and loses trust in Jobgers | Enforce BR-001 (selection-only tailoring), highlight which master points were used, and require user review and manual downloading/applying (Owner: Product Owner) |
| RISK-003 | risk | Ambiguous company emails could be linked to the wrong application when the user applies to multiple roles at the same company | Tracker displays misleading status (e.g., marking an active interview role as Rejected) | Enforce BR-006: never auto-update on low-confidence matches; flag ambiguous emails in-product for one-click user assignment (Owner: Product Owner) |

---

# 12. Open questions

| ID | Question | Why it matters | Blocks (IDs) | Owner | Status (open / answered) | Answer |
|---|---|---|---|---|---|---|
| Q-001 | Should Jobgers automatically fill out and submit application forms on external job sites? | Determines whether form-filling and human-verification handling are in scope | FR-005, FR-007 | human | answered | No. Jobgers fetches job links and generates the tailored resume, cover letter, and skills list after user approval; the user applies manually and marks the role as Applied. |
| Q-002 | Which language, geographic region, and currency should Jobgers target for MVP? | Sets matching scope and salary display expectations | FR-001, FR-003, NFR-005 | human | answered | English only, targeting job openings in India (INR). |

---

# 13. Glossary
| Term | Meaning in this product |
|---|---|
| Extended Master Resume | The user's comprehensive personal career document containing all real roles, projects, education, metrics, and bullet points from which Jobgers selects and reorders content without ever inventing new claims. |
| Daily Feed | The list of 20–30 newly fetched, non-duplicated job openings presented after the user triggers a job search. |
| Public Company Hiring Portal | A company's public job-listing page hosted on a common hiring platform (such as Greenhouse) that Jobgers can monitor alongside LinkedIn and company career pages. |
| Application Pack | The tailored set of materials Jobgers prepares for an approved job: a customized resume, a tailored cover letter, and a recommended list of skills to mention. |
| Application Tracker | The persistent record of every job the user explicitly marked as "Applied", including its tailored materials, current status, notes, and matched email timeline. |
| Ambiguous Email | An incoming company email that appears related to a job application but cannot be matched with high confidence to one specific tracked role (for example, when the user applied to two roles at the same company). |
| Cold Outreach Draft | A short, personalized message prepared by Jobgers for a suggested hiring manager contact that the user reviews, edits, copies, and sends manually outside Jobgers. |

---

# 14. Traceability summary (agent fills in)

| Goal / Metric | Journeys | Requirements |
|---|---|---|
| G-01 / MET-001 | JRN-001, JRN-002 | FR-001, FR-002, FR-003, FR-004, FR-009 |
| G-02 / MET-002, MET-003 | JRN-001, JRN-002, JRN-003, JRN-005 | FR-001, FR-004, FR-005, FR-006, FR-011 |
| G-03 / MET-004 | JRN-001, JRN-003, JRN-004, JRN-005 | FR-007, FR-008, FR-009, FR-011 |
| G-04 / MET-005 | JRN-005 | FR-010 |

---

# 15. Validation checklist (agent must tick every box before setting status to `ready-for-next-stage`)

- [x] Original idea preserved verbatim in §1.1
- [x] Every persona appears in at least one journey
- [x] Every journey has a failure path, and every step references the requirements it needs
- [x] Every FR has priority, persona, journey link, ≥1 acceptance criterion in Given/When/Then, and error behaviour
- [x] Every FR is linked to a goal or metric (no orphan features)
- [x] Every business rule has a worked example
- [x] Quality expectations have measurable numbers, or an open question explaining why not
- [x] Roles/permission matrix covers every FR
- [x] No technology terms appear anywhere (scan for: database, API, server, microservice, framework, cloud…)
- [x] All unknowns are `Q-` or `ASM-` items, none are hidden in prose
- [x] `handoff.counts` matches the document
