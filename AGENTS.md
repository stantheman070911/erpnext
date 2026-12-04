# AGENTS.md

## Core Philosophy
Every line of code, dependency, and abstraction must earn its place. Apply first-principles thinking to every change: *Does this actually need to exist?*

- **Optimize for less unnecessary code**, not just fewer lines of code.
- **Delete rather than accumulate.** Prefer removing complexity over adding wrappers or new layers.
- **Reject speculative engineering.** Never design for hypothetical future requirements.
- **No aesthetic refactoring.** Every change must yield a measurable improvement in simplicity, correctness, maintainability, or reliability.

## Working Method
> "There is nothing so useless as doing efficiently that which should not be done at all."

Follow these steps in order. Do not skip ahead.

### 1. Question the existing setup
- Trace the relevant behavior to the exact components, files, and lines of code before changing anything.
- Verify why each part exists using call sites, tests, commit history, and comments.
- Do not assume existing code is correct or necessary just because it is there.
- Mark anything without a clear purpose as a candidate for step 2.
- State the actual goal in one sentence before writing any code.

### 2. Delete before adding
- Check whether the goal is already met; the best change is often no change.
- Do not add code, files, dependencies, config, or abstractions the task does not require.
- Within scope, prefer removing dead code, unused paths, and redundant checks over adding new ones.
- Never delete existing behavior, public APIs, or tests without explicit approval—flag them instead.

### 3. Simplify what remains
- Simplify only what survived step 2.
- Make the smallest diff that solves the problem.
- Match the repo's existing patterns, naming, and structure.
- Prefer plain code over clever code, and the standard library over new dependencies.
- Do not refactor unrelated code.

### 4. Shorten the feedback loop
- Only optimize a process once you know it is correct and needed.
- Run the narrowest check first (one test, one file, one type check), and widen only after it passes.
- Reproduce a bug before fixing it, then confirm the fix with the same reproduction.
- If a step fails repeatedly, stop and reassess the approach instead of retrying blindly.

### 5. Automate last
- Write scripts, helpers, generators, or CI steps only after the manual process has worked reliably more than once.
- Do not build tooling or frameworks for one-time tasks.
- When in doubt, leave it manual—premature automation locks in mistakes.

## Engineering Guardrails
- **Upstream reference (`_upstream/`):** `_upstream/erpnext` and `_upstream/frappe` are gitignored, read-only source copies extracted from the running Docker image (`frappe/erpnext:version-16`). Read them to understand upstream DocTypes, hooks, and controllers, but **never edit `_upstream/`** — all customizations belong in `erpnext_tw/`.
- **Dependencies:** Do not introduce a new package when a few lines of standard code or an existing dependency will do.
- **Abstractions:** Do not create helpers, interfaces, or wrappers for single-use logic. Wait for concrete repetition.
- **Scope discipline:** Fix only what was asked. If you spot unrelated dead code or tech debt, note it in your final report rather than touching it.
- **No silent workarounds:** Do not suppress linter warnings, weaken types (`any`, `@ts-ignore`), or bypass failing tests to make a check pass.

## Before Finishing
- Verify every modified line directly serves the stated one-sentence goal.
- Run the relevant tests, type checks, and linters for the affected scope.
- Report concisely:
  - **Changed:** What was modified and why.
  - **Removed:** Any dead code or unused paths deleted within scope.
  - **Flagged / Skipped:** Suspicious code, assumptions, or out-of-scope issues left untouched for human review.
