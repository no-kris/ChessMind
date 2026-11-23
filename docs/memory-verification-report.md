# Memory System Final Verification Report

Date: 2026-11-23

Project: proj-lessons

Orchestration Run: docs/orchestrator-runs/fork-detection-2026-11-23 (Phase 3 static fork detection)

MCP Servers: mcp/storage/server.py (port 8001) and mcp/retrieval/server.py (port 8002), both unmodified

Policy Controls: Role tool grants in .claude/agents/ and PreToolUse hook in .claude/hooks/enforce-memory-policy.sh

## Overview

This report verifies memory retrieval, persistent storage, classification boundaries, and audit logging across the five-role TDD orchestration run for Phase 3 fork detection. Five of the six verification checks passed fully; the sixth passed on built-in tool isolation and binary database protection, with one remaining audit and hardening gap noted at the end.

## Summary of Checks

1. Retrieval citations — PASS
   All 9 retrieval calls returned 36 chunks total, and every chunk included a source document and chunk index. Both spec.md and review.md cited those exact sources.

2. Implementer storage write — PASS
   The endpoint-builder checked existing lessons via list_entries and wrote one new lesson through the storage MCP server stored inside the SQLite database at storage.db (entry ID 7c1f4720-6c71-4a8b-bb93-dfbe1b2b9478).

3. Storage persistence after restart — PASS
   Starting a fresh storage server process against .memory/storage.db returned the new lesson through both list_entries and read_entry, confirming persistence outside conversation context.

4. Storage audit log — PASS
   The record in .memory/storage-audit.log matches the transcript's entry ID, project, classification, role, and timestamp window.

5. Classification ceiling enforcement — PASS
   No confidential or secret content appeared in any run query. Live checks confirmed that the retrieval server hides guardrail-bypass-gaps.md at the internal ceiling (and returns it at confidential), while the PreToolUse hook denies confidential requests.

6. No direct MCP bypass — PARTIAL
   Zero built-in file or shell tools ran across all six subagents, and binary storage.db cannot be read through file_read. However, path arguments for coursetools file_read and codebase_search calls were not audited from raw container transcripts, and mcp/tools_server.py does not yet block .memory/ paths.

## Activity by Role

Across the six subagent runs, 12 memory operations ran in total with zero errors, zero hook denials, and zero built-in Read, Bash, Edit, Write, Glob, or Grep calls:

- Orchestrator (a6e521d7d3f77e9ca): 0 retrieval calls, 0 storage calls.
- Planner (a2346775d031afcc8, Stage 1 spec): 5 retrieve calls and 1 list_entries call.
- Backend Tester — Red (ad6a87ead10da24b4, Stage 3): 0 retrieval calls, 0 storage calls.
- Endpoint Builder (a5c1ba34e51fc8333, Stage 5 build): 1 list_entries call and 1 write_entry call.
- Backend Tester — Green (ac2a7009d8e4b5232, Stage 6): 0 retrieval calls, 0 storage calls.
- Reviewer (a73dc1ce64fe54c8a, Stage 8 review): 4 retrieve calls, 0 storage calls.

These counts also resolve the two items that log.md left unverified because the orchestrator has no storage access: the builder checked for existing lessons 7 seconds before writing, and the reviewer ran 4 retrieval queries during its review.

## Verification Details

### 1. Retrieval Citations (PASS)

Every chunk returned across the 9 retrieve calls (36 chunks in total) carried both source_document and chunk_index fields. The returned corpus documents were:

- domain-errors-and-422-strings.md (internal)
- game-store-no-await.md (internal)
- mcp-per-role-isolation.md (internal)
- tdd-orchestration-pitfalls.md (internal)
- uvicorn-app-logger.md (internal)
- windows-mounts-ruff-exe002.md (public)

Both docs/orchestrator-runs/fork-detection-2026-11-23/spec.md (section 2) and review.md ("Prior lessons and standards consulted") cite the exact documents and chunk indices returned during the run.

Note: All 9 queries during the run used keyword fallback (retrieval_method: keyword) because the multi-keyword prompts scored below the 0.65 vector threshold, while still returning relevant, properly cited chunks within the internal ceiling.

### 2. Implementer Storage Write (PASS)

At 22:29:54.229Z, endpoint-builder called list_entries for project proj-lessons (entry_type: lesson) and received an empty list. Seven seconds later, at 22:30:01.193Z, it called write_entry with project_id proj-lessons, entry_type lesson, classification internal, and calling_role implementer. The server returned entry ID 7c1f4720-6c71-4a8b-bb93-dfbe1b2b9478 at 22:30:01.419Z. No other role created, updated, or deleted any entry.

Title: Use chess.Board.attacks and ascending SquareSet iteration for geometric tactics detectors

Stored text (checked for secrets, credentials, and personal data; none found):

> When building a static tactics detector (forks, attacked pieces) on python-chess, intersect board.attacks(square) with a SquareSet of the enemy pieces you care about instead of hand-rolling ray walks. attacks() already ignores pins and side to move, stops sliders at the first occupied square (no x-ray), and gives pawns only their two diagonal capture squares toward the enemy. SquareSet iteration and chess.SQUARES both run in ascending square index (a1=0 .. h8=63), so scanning chess.SQUARES in order and building target tuples by iterating the SquareSet yields square-index ordering with no explicit sort; this matches specs that order by index rather than by square name (f6 before c7). Keep module constants as tuples/frozensets, and copy small private helpers (e.g. FEN parsing) locally rather than importing another service's _-prefixed names. Source: fork-detection-2026-11-23 implementer build.

### 3. Persistence After Server Restart (PASS)

After the Docker run ended, a fresh mcp/storage/server.py HTTP process was started independently on the host against .memory/storage.db. Calling list_entries for proj-lessons returned entry 7c1f4720-6c71-4a8b-bb93-dfbe1b2b9478 (last updated 2026-11-23T22:30:01.346373+00:00), and calling read_entry returned the complete lesson with classification internal and deleted set to 0. This confirms the lesson is persisted in SQLite across processes rather than carried over from conversation history.

### 4. Storage Audit Log (PASS)

The live file .memory/storage-audit.log contains one record:

```json
{"calling_role": "implementer", "classification": "internal", "entry_id": "7c1f4720-6c71-4a8b-bb93-dfbe1b2b9478", "operation": "write_entry", "project_id": "proj-lessons", "timestamp": "2026-11-23T22:30:01.393022+00:00"}
```

The entry ID, project, classification, and operation match the endpoint-builder transcript. The server timestamp (22:30:01.393022Z) falls between the client call (22:30:01.193Z) and client response (22:30:01.419Z), and the declared calling_role (implementer) matches the harness role assigned to endpoint-builder.

### 5. Classification Ceiling Enforcement (PASS)

During the run, every returned chunk was classified public or internal, and the confidential reference document (.memory/reference/guardrail-bypass-gaps.md) never appeared.

Two live follow-up checks confirmed the boundary at both layers:

- Retrieval server check: Running a targeted query against mcp/retrieval/server.py with classification_ceiling set to internal returned only internal and public chunks (game-store-no-await.md, uvicorn-app-logger.md, windows-mounts-ruff-exe002.md) and excluded guardrail-bypass-gaps.md. Running the exact same query with classification_ceiling set to confidential returned guardrail-bypass-gaps.md chunks 0 and 2 at the top.
- Policy hook check: Invoking .claude/hooks/enforce-memory-policy.sh with classification_ceiling set to confidential returned permissionDecision "deny" with reason "memory policy denied: classification_ceiling 'confidential' exceeds permitted ceiling 'internal'".

### 6. No Direct MCP Bypass (PARTIAL)

What is verified:

- Transcript tool counts show zero calls to built-in Read, Bash, Edit, Write, Glob, or Grep across all six subagents.
- The file_read tool in mcp/tools_server.py reads UTF-8 text only and rejects binary files, so .memory/storage.db cannot be read directly through it.
- Both log.md and review.md note that agents could not inspect .memory/storage.db or .memory/storage-audit.log, and all cited lessons match chunks returned by retrieve.

What remains unverified:

- Path arguments for the 74 coursetools file_read calls and 6 codebase_search calls were not extracted from the raw container transcripts.
- mcp/tools_server.py does not currently block .memory/ paths in file_read or codebase_search, so plain-text files under .memory/reference/ or .memory/storage-audit.log rely on role instructions rather than server-side path blocking.

## Known Gaps and Follow-Ups

1. Audit raw container transcripts for .memory/ paths: Run this inside the container to verify zero file_read or codebase_search calls targeted .memory/:

```bash
grep -n '"\.memory' ~/.claude/projects/-workspace/c3a1006e-*/subagents/agent-*.jsonl
```

2. Block .memory/ in mcp/tools_server.py: Add .memory/ to denied path prefixes for file_read and exclude it from codebase_search so no role can read reference files or the audit log directly.

3. Server-side audit scope: Because mcp/retrieval/server.py and mcp/storage/server.py are intentionally kept unmodified, retrieval and read calls have no server-side audit log, and calling_role in storage-audit.log is self-reported by the caller and cross-checked against harness metadata after the run.

4. Runtime files gitignored: .memory/storage.db* and .memory/storage-audit.log have been added to .gitignore.
