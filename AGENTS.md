# J.A.R.V.I.S. — Git Workflow for Kilo Code Agent

This document defines the persistent Git workflow for Kilo Code sessions working on this repository. Follow these steps for every coding task.

## Prerequisites

- Git is installed and initialized in this repository.
- GitHub CLI (`gh`) is installed and authenticated (`gh auth login`).
- The repository `JARVIS` exists on GitHub under your account, set to **private**.
- Remote `origin` points to `https://github.com/<your-username>/JARVIS.git`.

## Workflow per Task

Follow this order for every task. Do not skip steps.

### 1. Check Current State Before Starting

At the start of every session, run:

```bash
git status
git branch --show-current
git remote -v
git log --oneline -5
```

- Confirm you are on `main`.
- Confirm the working tree is clean (no unexpected uncommitted changes).
- Confirm `origin` points to the correct repository.
- If there are uncommitted changes from a prior session, determine whether they belong to the current task or should be stashed/committed separately first.

### 2. Create a Feature Branch

For each distinct feature or bug fix, create a new branch from `main`:

```bash
git checkout main
git pull origin main
git checkout -b <feature-branch-name>
```

Use descriptive branch names, e.g. `feat/sidebar-close-fix`, `fix/activation-latency`, `feat/device-manager`.

Never commit directly to `main` for feature work. `main` should always reflect a tested, working state.

### 3. Implement Changes

Make your code changes. Follow the existing project conventions:
- Python: follow the existing style in `src/jarvis_frontend/`.
- JavaScript/HTML/CSS: follow the existing patterns in `src/jarvis_frontend/ui/`.
- Do not modify `JARVIS_SYSTEM_DEFINITION.md` unless explicitly required.
- Do not touch unrelated files.

### 4. Run Tests and Checks

Before committing, run the relevant test suite:

```bash
python -m pytest tests/ -q
```

If tests fail, fix them before committing. If a test failure is pre-existing and unrelated to your change, document it in your session report but do not let it block you silently.

### 5. Review the Diff

Before staging, review what changed:

```bash
git diff
git diff --cached --check   # checks for whitespace issues
```

Review each changed file to confirm:
- Only intended files are changed.
- No secrets, tokens, or keys are being added.
- No `.env`, `data/activation_token.json`, `data/settings.json`, or `logs/` files are included.

### 6. Stage and Commit

Stage only the intended files:

```bash
git add <specific-files>
```

Or stage all intended changes:

```bash
git add .
```

Commit with a clear message:

```bash
git commit -m "feat: <descriptive commit message>"
```

Example: `feat: add device management API endpoints`

### 7. Push the Feature Branch

```bash
git push -u origin <feature-branch-name>
```

### 8. Report Status

After each task, report:
- Branch name
- Commit hash
- Test results (pass/fail count)
- Push status (success/failed)
- Whether the branch is ready for merge to `main`

### 9. Merge to main (when ready)

When a feature branch is complete and tests pass:

```bash
git checkout main
git pull origin main
git merge --no-ff <feature-branch-name>
git push origin main
```

Do not force-push. Do not rewrite history on `main`.

### 10. Recovery and Rollback

If a commit introduces a regression:

- **Do not** use `git reset --hard` or `git commit --force`.
- Use `git revert <commit>` to create a new commit that undoes the changes.
- Or create a new branch from the last known-good commit and re-implement.

Keep prior commits available for rollback. Never delete history.

## Safety Rules

- **Never commit secrets:** `.env`, `data/activation_token.json`, `*.pem`, `*.key` must never be staged. The `.gitignore` already excludes these; verify before every commit.
- **Never force-push to `main`.**
- **Never delete the remote repository or its history.**
- **Preserve uncommitted user work.** If the user has uncommitted changes, stash them or commit them on a temporary branch before switching contexts.

## What This Workflow Does NOT Guarantee

This workflow relies on the GitHub CLI (`gh`) being installed and authenticated. If `gh` is not available, repository creation and PR operations must be performed manually through the GitHub web interface.
