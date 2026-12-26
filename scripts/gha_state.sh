#!/usr/bin/env bash
# Syncs ONLY allow-listed non-secret runtime state files to an orphan `state` branch.
# Usage:
#   bash scripts/gha_state.sh pull
#   bash scripts/gha_state.sh push [commit message]

set -euo pipefail

MODE="${1:-}"
COMMIT_MSG="${2:-chore: update automation state}"
STATE_BRANCH="state"
STATE_DIR="/tmp/gha-state-repo"
REPO_ROOT="$(pwd)"

STATE_FILES=(
  "weekly_plan.json"
  "youtube_shorts_history.json"
  "winning_patterns.json"
  "trend_cache.json"
  "data/correction_memory/corrections.db"
)

if [[ -z "${GITHUB_TOKEN:-}" || -z "${GITHUB_REPOSITORY:-}" ]]; then
  echo "ERROR: GITHUB_TOKEN and GITHUB_REPOSITORY must be set." >&2
  exit 1
fi

REMOTE_URL="https://x-access-token:${GITHUB_TOKEN}@github.com/${GITHUB_REPOSITORY}.git"

git config --global --add safe.directory "$REPO_ROOT"

cleanup() {
  rm -rf "$STATE_DIR"
}
trap cleanup EXIT

clone_state_if_exists() {
  rm -rf "$STATE_DIR"
  if git ls-remote --exit-code --heads "$REMOTE_URL" "$STATE_BRANCH" >/dev/null 2>&1; then
    git clone --branch "$STATE_BRANCH" --single-branch --depth 1 "$REMOTE_URL" "$STATE_DIR" >/dev/null 2>&1
    return 0
  fi
  return 1
}

case "$MODE" in
  pull)
    if clone_state_if_exists; then
      for rel in "${STATE_FILES[@]}"; do
        if [[ -f "$STATE_DIR/$rel" ]]; then
          mkdir -p "$(dirname "$REPO_ROOT/$rel")"
          cp -f "$STATE_DIR/$rel" "$REPO_ROOT/$rel"
          echo "Restored state: $rel"
        fi
      done
    else
      echo "No remote '$STATE_BRANCH' branch yet — starting with empty state."
    fi
    ;;

  push)
    if ! clone_state_if_exists; then
      mkdir -p "$STATE_DIR"
      git -C "$STATE_DIR" init -b "$STATE_BRANCH" >/dev/null
      git -C "$STATE_DIR" remote add origin "$REMOTE_URL"
    fi

    git -C "$STATE_DIR" config user.name "github-actions[bot]"
    git -C "$STATE_DIR" config user.email "41898282+github-actions[bot]@users.noreply.github.com"

    copied=0
    for rel in "${STATE_FILES[@]}"; do
      if [[ -f "$REPO_ROOT/$rel" ]]; then
        mkdir -p "$(dirname "$STATE_DIR/$rel")"
        cp -f "$REPO_ROOT/$rel" "$STATE_DIR/$rel"
        git -C "$STATE_DIR" add -- "$rel"
        copied=$((copied + 1))
      fi
    done

    if [[ "$copied" -eq 0 ]]; then
      echo "No state files present to persist."
      exit 0
    fi

    if git -C "$STATE_DIR" diff --cached --quiet; then
      echo "State unchanged — skipping push."
      exit 0
    fi

    git -C "$STATE_DIR" commit -m "$COMMIT_MSG" >/dev/null
    for attempt in 1 2; do
      if git -C "$STATE_DIR" push origin "HEAD:${STATE_BRANCH}" >/dev/null 2>&1; then
        echo "State persisted to branch '$STATE_BRANCH' ($copied files checked)."
        exit 0
      fi
      echo "State push conflict (attempt $attempt) — pulling rebase and retrying..."
      git -C "$STATE_DIR" pull --rebase origin "$STATE_BRANCH" >/dev/null 2>&1 || true
    done
    echo "WARNING: Failed to push state after retries." >&2
    exit 1
    ;;

  *)
    echo "Usage: $0 {pull|push} [commit message]" >&2
    exit 1
    ;;
esac
