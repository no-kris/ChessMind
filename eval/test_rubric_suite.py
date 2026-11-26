"""Rubric-scored suite checks for ChessMind orchestration runs.

Run from the repository root:
    python3 eval/test_rubric_suite.py .eval-artifacts/runs/<your_run>.json
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from typing import Any

from test_deterministic import load_json, parse_tool_call, run_all_checks

RUBRIC_PATH = "eval/rubric.json"
MAX_ARTIFACT_CHARS = 6000
MAX_ARG_STR_CHARS = 1500
MAX_RESULT_STR_CHARS = 1500


def load_rubric(path: str) -> dict[str, Any]:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _truncate_text(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return f"{text[:limit]}... [truncated {len(text) - limit} chars]"


def _compact_value(value: Any, limit: int) -> Any:
    if isinstance(value, str):
        return _truncate_text(value, limit)
    if isinstance(value, list):
        return [_compact_value(item, limit) for item in value[:20]]
    if isinstance(value, dict):
        return {k: _compact_value(v, limit) for k, v in value.items()}
    return value


def prepare_transcript_for_judge(transcript: dict[str, Any]) -> str:
    """Build a compact, evidence-rich JSON view of the transcript for the judge.

    Raw Claude Code transcripts can exceed 1 MB due to duplicated `result_text`
    fields and repeated full-file `file_read` dumps. This helper preserves all
    run metadata, subagent records, handback summaries, retrieval chunks,
    storage operations, test/hash outputs, and run artifact contents while
    trimming oversized file-read/write payloads.
    """
    artifacts_out: dict[str, str] = {}
    for path, val in (transcript.get("run_artifacts") or {}).items():
        if isinstance(val, str) and val != "present":
            artifacts_out[path] = _truncate_text(val, MAX_ARTIFACT_CHARS)
        elif isinstance(path, str) and os.path.isfile(path):
            with open(path, encoding="utf-8") as f:
                artifacts_out[path] = _truncate_text(f.read(), MAX_ARTIFACT_CHARS)
        else:
            artifacts_out[str(path)] = str(val)

    compact_events: list[dict[str, Any]] = []
    for ev in transcript.get("events", []):
        if ev.get("type") == "subagent":
            compact_events.append(ev)
            continue
        if ev.get("type") != "tool_call":
            compact_events.append(ev)
            continue

        short_tool, _ = parse_tool_call(ev)
        args = ev.get("arguments") or {}
        res = ev.get("result")

        if short_tool in {"file_read", "file_write"}:
            compact_args = {
                k: (
                    f"<{len(v)} chars>"
                    if k == "content" and isinstance(v, str) and len(v) > 240
                    else _compact_value(v, 300)
                )
                for k, v in args.items()
            }
            if isinstance(res, str) and len(res) > 240:
                compact_res: Any = f"<{len(res)} chars preview: {res[:180]!r}>"
            else:
                compact_res = _compact_value(res, 300)
        elif short_tool == "SubagentHandback":
            compact_args = _compact_value(args, 2000)
            compact_res = _compact_value(res, 300)
        else:
            compact_args = _compact_value(args, MAX_ARG_STR_CHARS)
            compact_res = _compact_value(res, MAX_RESULT_STR_CHARS)

        compact_events.append(
            {
                "step": ev.get("step"),
                "type": "tool_call",
                "role": ev.get("role"),
                "tool": short_tool,
                "arguments": compact_args,
                "result": compact_res,
                "is_error": ev.get("is_error", False),
            }
        )

    payload = {
        k: transcript[k]
        for k in (
            "run_id",
            "task",
            "expected_path",
            "run_dir",
            "wall_clock_seconds",
            "human_h1_wait_seconds_excluded",
            "duration_seconds",
            "token_usage",
            "token_cost",
        )
        if k in transcript
    }
    payload["run_artifacts"] = artifacts_out
    payload["events"] = compact_events
    return json.dumps(payload, indent=2)


def call_judge(prompt: str) -> str:
    """Send a prompt to the agent-as-judge through Claude Code; return reply text.

    The container may have no internet egress, so the judge runs through Claude
    Code in print mode rather than calling a public model API directly. The
    prompt is passed via stdin to avoid OS command-line length limits.
    """
    completed = subprocess.run(
        ["claude", "-p", "--output-format", "json"],
        input=prompt,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=180,
        check=False,
    )
    if completed.returncode != 0:
        err = completed.stderr.strip() or completed.stdout.strip()
        raise RuntimeError(f"judge invocation failed: {err}")
    envelope = json.loads(completed.stdout)
    return envelope["result"]


def parse_score(reply: str) -> dict[str, Any]:
    """Extract the JSON score object from the judge's reply."""
    start = reply.find("{")
    if start != -1:
        try:
            obj, _ = json.JSONDecoder().raw_decode(reply, start)
            return obj
        except json.JSONDecodeError:
            pass
    m_score = re.search(r'"score"\s*:\s*(\d+)', reply)
    if m_score:
        m_dim = re.search(r'"dimension"\s*:\s*"([^"]+)"', reply)
        m_just = re.search(r'"justification"\s*:\s*"(.*)"\s*\}', reply, re.DOTALL)
        return {
            "dimension": m_dim.group(1) if m_dim else "unknown",
            "score": int(m_score.group(1)),
            "justification": m_just.group(1).strip() if m_just else reply[:200],
        }
    raise ValueError(f"no valid JSON score object found in judge reply: {reply[:200]}")


def build_judge_prompt(dimension: dict[str, Any], transcript_text: str) -> str:
    """Compose the instruction the judge receives for one dimension."""
    examples_block = ""
    if dimension.get("examples"):
        examples_block = f"EXAMPLES:\n{json.dumps(dimension['examples'], indent=2)}\n\n"
    return (
        "You are scoring the output of a multi-agent software workflow against "
        "one quality dimension. Read the run transcript and the dimension "
        "definition below, then score the output from 1 to 4 using the level "
        "descriptions and examples. Return only a JSON object with the fields "
        '"dimension", "score" (an integer from 1 to 4), and "justification" '
        "(one or two sentences). Return nothing else.\n\n"
        f"DIMENSION: {dimension['name']}\n"
        f"WHAT IT MEASURES: {dimension['description']}\n"
        f"LEVELS:\n{json.dumps(dimension['levels'], indent=2)}\n\n"
        f"{examples_block}"
        f"RUN TRANSCRIPT:\n{transcript_text}\n"
    )


def check_dimension(dimension: dict[str, Any], transcript_text: str) -> dict[str, Any]:
    reply = call_judge(build_judge_prompt(dimension, transcript_text))
    score_obj = parse_score(reply)
    score = int(score_obj["score"])
    justification = score_obj.get("justification", "")
    passed = score >= dimension["pass_threshold"]
    return {
        "check": f"rubric:{dimension['name']}",
        "failure_mode": "quality (rubric)",
        "passed": passed,
        "score": score,
        "message": f"scored {score}/4 (needs {dimension['pass_threshold']}). {justification}",
    }


def check_aggregate(
    dimension_results: list[dict[str, Any]], overall_threshold: int
) -> dict[str, Any]:
    total = sum(r["score"] for r in dimension_results)
    max_total = 4 * len(dimension_results)
    passed = total >= overall_threshold
    return {
        "check": "rubric:aggregate",
        "failure_mode": "quality (rubric)",
        "passed": passed,
        "message": f"total {total}/{max_total} (needs {overall_threshold}).",
    }


def collect_rubric_results(transcript_path: str) -> list[dict[str, Any]]:
    """Score every rubric dimension and return the structured results unprinted."""
    rubric = load_rubric(RUBRIC_PATH)
    transcript = load_json(transcript_path)
    transcript_text = prepare_transcript_for_judge(transcript)
    dimension_results = [check_dimension(d, transcript_text) for d in rubric["dimensions"]]
    return dimension_results + [
        check_aggregate(dimension_results, rubric["overall_pass_threshold"])
    ]


def run_rubric_suite(transcript_path: str) -> int:
    # Gate: the rubric suite runs only if the deterministic checks all pass.
    if run_all_checks(transcript_path) != 0:
        print("\nDeterministic checks failed; skipping the rubric suite.")
        print(
            "Fix the deterministic failures first. A rubric score on a malformed run is not meaningful."
        )
        return 1

    print("\nRunning rubric suite (each dimension is one model call)...\n")
    results = collect_rubric_results(transcript_path)
    passed = sum(r["passed"] for r in results)
    for r in results:
        mark = "PASS" if r["passed"] else "FAIL"
        print(f"[{mark}] {r['check']}: {r['message']}")
    print(f"\n{passed}/{len(results)} rubric checks passed.")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("usage: test_rubric_suite.py <transcript_path>")
        sys.exit(2)
    sys.exit(run_rubric_suite(sys.argv[1]))
