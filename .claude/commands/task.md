---
description: Implement a VibeCreate task from docs/tasks (e.g. /task TASK-0002)
argument-hint: TASK-NNNN
---

Implement task $ARGUMENTS.

1. Read `CLAUDE.md` and the task file matching `docs/tasks/$ARGUMENTS*.md` completely,
   plus every document the task lists under "Read first". If no task file matches, stop
   and say so.
2. Work on a branch named `task/<number>-<short-name>`, where `<number>` is the task's
   four-digit number and `<short-name>` comes from the task file name
   (for example `docs/tasks/TASK-0002-model-kernel.md` -> `task/0002-model-kernel`).
3. Implement the task following CLAUDE.md: inspect existing code first, make the smallest
   change that meets the acceptance criteria, and add or update tests for every behaviour
   you change. Commit in logical steps with Conventional Commits.
4. Run `just check`. Everything must pass; never skip or weaken a test to get there.
5. Write `docs/reports/<TASK-NNNN>-report.md` from `docs/reports/TEMPLATE.md`, and commit it.

If the task seems to need a new technology, dependency, package, or a change to core
entity types, stop and say so instead of doing it.
