---
name: milestone
description: Build one milestone of docs/PLAN.md end to end (plan, branch, TDD, PR to dev, CI, review, merge, browser-test list). Use when the user types /milestone M5 or asks to start a milestone.
argument-hint: "M<number> [extra notes]"
disable-model-invocation: true
---

Build milestone **$0** of this project. Extra notes from the user (may be empty): $ARGUMENTS

Follow CLAUDE.md for everything. This skill only fixes the order of work. If anything here conflicts with CLAUDE.md, CLAUDE.md wins; say so.

## 1. Read (do not edit yet)

- CLAUDE.md, the `$0` row of `docs/PLAN.md` (scope + "done when"), `docs/SECURITY.md`, and every file in `.claude/rules/`.
- `apps/core/permissions.py` and `tests/security/test_access_matrix.py`, so new pages follow the existing pattern.
- `git fetch origin -q && git status -sb`. If the working tree is dirty or the user is not on `dev`, stop and ask.
- If `.claude/handoff.md` exists and mentions `$0`, read it and say what was already done.
- If `$0` has no row in `docs/PLAN.md`, stop and ask.

## 2. Plan (plan mode)

- Enter plan mode (or ask the user to press Shift+Tab if you can't).
- Ask your open questions in one message, numbered, each with a **Recommended** default and one line of why. Say "reply 'all recommended' to accept them all." Keep to the questions that change what gets built.
- Then write a short plan: pages/URLs with the role allowed on each, models or migrations, services, tests (access-matrix rows, IDOR tests, audit tests), and how it splits into PRs. Aim for one PR under about 400 changed lines; if it can't fit, propose the smallest split and say why.
- Follow `docs/PLAN.md`. Don't re-scope the milestone or add features it doesn't list. If a planning skill (for example Superpowers brainstorming) suggests a different plan, keep to PLAN.md and mention the idea as a note.
- Wait for the user's go-ahead before writing code.

## 3. Branch

```
git switch dev && git pull --ff-only -q
git switch -c feat/<m-number>-<short-name>     # e.g. feat/m5-courses
```

If the PR adds migrations, check no other open PR does (`gh pr list --state open --json title -q '.[].title'`); put `[migration]` in the title.

## 4. Build with TDD

For each piece: write the failing test, run only that test (`uv run pytest -q -k <name> 2>&1 | tail -5`), write the code, run it again, commit (conventional message). Rules that apply to every new page:

- The view uses the permission helper from `apps/core/permissions.py` (`role_required`, `login_required_view`, `RoleRequiredMixin`, ...). No ad hoc role checks.
- The URL gets a complete row in `tests/security/test_access_matrix.py` in the same PR, and `docs/SECURITY.md`'s table is kept in step.
- Querysets for user data are scoped to the requesting user, with IDOR tests that swap ids.
- Sensitive actions call `log_event`, with a test.

Before pushing, run the CLAUDE.md checks with short output: ruff check + format check, `makemigrations --check --dry-run`, then the full suite (`uv run pytest -q 2>&1 | tail -3`). Commit normally so pre-commit runs. **Never `--no-verify`.** No AI attribution anywhere.

## 5. PR and CI

- Push and open one PR to `dev` (`gh pr create --base dev`). Description: what, why, how tested, access-matrix rows added, any new dependency and why.
- Watch CI: use the `ci-watcher` subagent if it exists (Sonnet), otherwise `gh pr checks <n> --watch --fail-fast` and fix failures yourself. Never skip or weaken a test to get green.

## 6. Review (once)

Follow CLAUDE.md "Review and merge" exactly. In short:

- With the PR branch checked out and CI green, run `/code-review medium <PR number>` and `/security-review`, each **once**, scoped to `git diff origin/dev...HEAD` (tell the security review to use that range; by default it diffs against `main`). Subagents run on Sonnet.
- Post **one** PR comment (`gh pr comment <n> --body-file -`) with every finding, its severity and outcome (fixed in commit X, deferred to M? and why, or not a problem and why).
- Fix each high-severity finding with a regression test, push, wait for green CI.
- Re-review only if a high was fixed: one round, on the fix commits only. Add the result to the same comment thread. If a high is still open after that, **stop and ask the user**. No third round.

## 7. Merge

`gh pr merge <n> --merge` (merge commit, never squash or rebase). Keep `dev`. Then `git switch dev && git pull --ff-only -q`.

## 8. Hand back to the user

Reply in plain, non-technical English:

1. **What was built**, in 2-3 sentences, and the PR link.
2. **Browser test list**: how to start it (`docker compose up --build`, then create the demo accounts as in CLAUDE.md), then numbered steps like "Log in as the student demo account. Open Courses. You should see only your own courses." Include at least one "this should be blocked" check per role. Map the steps to the "done when" line in `docs/PLAN.md`.
3. **Release reminder**: after the browser test passes, `dev` goes to `main` with a merge-commit PR. Offer: "Want me to open the dev → main release PR now?" Don't open it without a yes.
4. **Vault note**: offer to update the user's Obsidian note for this project. The path differs per person (Fabian and Erdiona each have their own vault); if you don't know it in this session, ask. Skip if they have none.
5. Write `.claude/handoff.md` (same format as the `session-handoff` skill if it's installed: goal, state, done, decisions, next steps, gotchas). Make sure it's gitignored.
6. End with: "Run `/clear` before the next milestone."
