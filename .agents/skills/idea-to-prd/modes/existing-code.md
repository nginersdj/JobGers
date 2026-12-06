# Mode: Existing product or codebase

The user wants to shape a feature on something already built. The PRD must fit what the product does today, written so a non-technical reader can follow it.

## Step 1: Get the current-state picture (without flooding your own context)

Check in this order:

1. **A PRD or product doc is attached or named in the message** (or sits at an obvious path the user pointed to): read it. That is the current-state source; don't scan the code.
2. **No such doc**: delegate reading the code to a separate agent (Agent tool, an exploration-style agent if available). Keeping the file dumps out of this conversation is the point. Give the agent the feature area and ask for a plain-language report, not code:

   > Explore this codebase to understand what the product does today around: <feature area from the user>. Return a non-technical report, under ~600 words: (1) what users can currently do in this area, step by step; (2) the main screens/flows/entities involved, described by name and behavior; (3) existing rules or limits users would notice (permissions, plans, quotas, validations); (4) anything tightly coupled to this area, so changing it would ripple elsewhere (list the product-facing consequence, not file names); (5) anything half-built, flagged, or inconsistent; (6) things you could not determine. Do not paste code. Do not guess; say "unclear" when unsure.

   If no agent tool is available, do a focused read yourself (entry points and the feature's area only), and keep notes short.

Use the report as ground truth for current behavior. Where it says "unclear", ask the user instead of assuming.

## Step 2: Discuss the feature

Reflect the idea back in 2-3 sentences, now grounded in the current state ("Today users can X; you want Y"). Then ask a short batch (3-5) of questions that the code couldn't answer: who the feature is for, the problem it solves, what success looks like, what must not break, any constraints. If you found something surprising in Step 1 (a half-built version already exists, a limit that blocks the idea), raise it now; it often reshapes the conversation. Play the shaped idea back and confirm before researching.

## Step 3: Research and options

Follow `references/research-guide.md`. Search for how 3-5 similar products offer this feature, ideally ones with a similar user base to this product. Then present 2-4 options in chat, each noting how well it fits the current product (builds on what exists vs. a new concept), with a recommendation. Let the user react before the full document.

## Step 4: Write the PRD

Use `references/prd-template.md`, including the "Current state" section drawn from Step 1, and a "What this touches" note in Risks that translates code coupling into product impact and relative size (small / medium / large change), never implementation detail.

## Watch-outs

- Never leak code vocabulary into the PRD. Translate: "the checkout flow" not a module name; "changes are saved per user" not a table.
- Don't treat the current design as sacred or as a verdict on feasibility. Say what's easy vs. hard to change, and let the user decide.
- Respect what exists: highlight where an option reuses current behavior and where it breaks user habits.