#!/usr/bin/env bash
# PreToolUse hook (mcp__retrieval__* / mcp__storage__*):
# Enforces the internal classification ceiling, proj-lessons project scope,
# and calling_role attribution through system configuration rather than prompts.

input=$(cat)
tool=$(jq -r '.tool_name // ""' <<<"$input")
project_id=$(jq -r '.tool_input.project_id // ""' <<<"$input")

deny() {
  jq -n --arg r "$1" '{hookSpecificOutput: {hookEventName: "PreToolUse",
    permissionDecision: "deny",
    permissionDecisionReason: ("memory policy denied: " + $r)}}'
  exit 0
}

case "$tool" in
  mcp__retrieval__*|mcp__storage__*) ;;
  *) exit 0 ;;
esac

if [ "$project_id" != "proj-lessons" ]; then
  deny "project_id must be 'proj-lessons' (got '$project_id')"
fi

if [ "$tool" = "mcp__retrieval__retrieve" ]; then
  ceiling=$(jq -r '.tool_input.classification_ceiling // "internal"' <<<"$input")
  case "$ceiling" in
    public|internal) ;;
    *) deny "classification_ceiling '$ceiling' exceeds permitted ceiling 'internal'" ;;
  esac
fi

if [ "$tool" = "mcp__storage__write_entry" ]; then
  classification=$(jq -r '.tool_input.classification // ""' <<<"$input")
  case "$classification" in
    public|internal) ;;
    *) deny "write classification '$classification' exceeds permitted ceiling 'internal'" ;;
  esac
  calling_role=$(jq -r '.tool_input.calling_role // ""' <<<"$input")
  if [ -z "$calling_role" ] || [ "$calling_role" = "unknown" ]; then
    deny "calling_role must be explicitly set (not empty or 'unknown')"
  fi
fi

exit 0
