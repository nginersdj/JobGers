---
name: idea-to-prd
description: Turn a rough product idea or feature thought into a structured, non-technical PRD through back-and-forth discussion, backed by web research on how 3-5 similar products solve it, with options, tradeoffs and a recommendation. Use whenever the user says they have an idea, wants to flesh out or "make concrete" a feature or product, asks for a PRD, product brief, spec or requirements doc, wants to think through a big feature before building, or asks how similar apps handle something, whether it is a brand-new product or a feature on an existing codebase. Trigger even if they never say "PRD".
---

# Idea to PRD

Help the user turn a fuzzy idea into a concrete, non-technical PRD they can act on. The value is in the thinking: sharpening the idea with them, showing how others have solved it, and laying out real options with honest tradeoffs. The document is just where that lands.

## Pick the mode, then load only that file

The two modes are kept in separate files so context stays small. Read one, not both.

- **From scratch** (new product, or no existing code is involved): read `modes/scratch.md`.
- **Existing product or codebase** (a feature on something already built, or the user mentions their app, repo, or an attached PRD): read `modes/existing-code.md`.

If unclear, ask one question: "Is this for something you've already built, or a fresh start?"

## Shared principles

- **Non-technical throughout.** The reader is a founder, PM, or stakeholder. Describe behavior in terms of what users see and do. No code, file names, frameworks, or architecture terms in the PRD. When the code imposes a constraint, state its product consequence ("this touches many screens, so it's a larger change than it looks").
- **Conversation before document.** Ask a short batch of questions (3-5, the ones whose answers would most change the PRD), play the idea back in a few sentences to confirm understanding, and only then research and draft. A wrong assumption baked into a PRD costs more than a minute of questions. Don't interrogate: if the user answers "not sure", propose a sensible default and move on.
- **Research is evidence, not decoration.** Before writing options, read `references/research-guide.md` and look at 3-5 comparable products. Options should be shaped by what you found.
- **Recommend, with reasons.** Give a clear recommendation among the options and say what would change your mind. The user asked for opinions; neutrality wastes their time. Make tradeoffs concrete (who benefits, who loses, cost of being wrong).
- **Be honest about uncertainty.** Mark assumptions and open questions rather than papering over them. Never invent competitor details; if a source didn't say it, don't claim it.

## Output

Read `references/prd-template.md` for the structure, then write the PRD as a markdown file in the current working directory with a descriptive kebab-case name (e.g. `prd-offline-mode.md`, `prd-pet-sitter-marketplace.md`). Before saving, show the user a short summary of the recommended direction and ask if anything is off; revise after feedback. When done, tell them the file path in one line plus the 2-3 decisions that most need their input.