---
classification: confidential
project: proj-lessons
doc_type: security
---

# Known Bypass Gaps in Our Pre-Commit Secret Scanner and Container Guardrails

## What happened
During security testing of ChessMind's memory and repository guardrails, we found four ways our technical safeguards can still be bypassed. First, agents inside Docker run as the `root` user, so `chmod 444` read-only file permissions do not stop them—only Docker read-only (`:ro`) mounts actually block writes to `.memory/knowledge` and `.memory/reference`. Second, `.git/hooks/pre-commit` only checks staged commits (not file writes), and no hook currently blocks `git commit --no-verify` or `-n`. Third, the pre-commit scanner catches named key-value assignments and known test-key prefixes, but raw random tokens with no recognized prefix slip right past it. Fourth, `.claude/hooks/protect-memory.sh` only checks Bash commands and does not block `Write` or `Edit` tool calls.

## What was learned
Written rules in `CLAUDE.md` kept the agent from saving or repeating fake secrets during tests, but written instructions are soft controls. Our hard technical guardrails still have real bypass paths if an agent or script ignores policy or runs outside the Docker read-only mounts.

## How to apply this
Security maintainers should always keep `.memory/knowledge` and `.memory/reference` mounted read-only (`:ro`) in `docker-compose.yml` whenever container agents run as `root`, and never rely on `chmod 444` alone. Before giving agents wider permissions, close the open bypass gaps: add a hook that blocks `git commit --no-verify` and `-n`, scan for bare high-entropy tokens at write time as well as commit time, and do not rely on Bash-only hooks to guard file edits.
