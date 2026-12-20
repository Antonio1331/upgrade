---
name: git-workflow
description: Follow the repository's branch, review, commit, and push workflow for development tasks.
---

# Git workflow

- Before a new task, inspect status and existing changes, then fetch `origin/main` and create a task-specific branch from the latest main. Never work directly on `main`.
- Preserve unrelated user changes. Stage only files belonging to the task; never overwrite or delete unrelated work.
- Run relevant checks and tests before committing. Review the staged diff.
- Use Conventional Commit messages. Push the completed branch to GitHub; never force push or merge into `main` automatically.
- If Git metadata or network access is blocked, report the specific limitation and leave changes reviewable without risking unrelated state.
