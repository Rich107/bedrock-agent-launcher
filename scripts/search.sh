#!/usr/bin/env bash
# Interactive Bedrock agent picker.
#
# Lists cached agents through fzf, seeded with the optional query, and opens the
# selected agent in the browser. Reads the local cache only (no AWS), delegating
# both the listing and the opening to bedrock_agents.py.

set -euo pipefail

QUERY="${1:-}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SCRIPT="$HERE/bedrock_agents.py"

if ! command -v fzf >/dev/null 2>&1; then
    echo "fzf not found — install it (brew install fzf) or use: just search <query>" >&2
    exit 1
fi

# All agents as "name  [id]  region"; let fzf do the filtering.
agents="$(python3 "$SCRIPT" "")"
if [ -z "$agents" ] || [ "$agents" = "No matching Bedrock agents" ]; then
    echo "No cached agents. Run: just refresh" >&2
    exit 0
fi

selection="$(printf '%s\n' "$agents" | fzf \
    --query "$QUERY" \
    --prompt "agent> " \
    --height 60% \
    --reverse \
    --header "↵ open in browser · esc cancel")" || exit 0

[ -z "$selection" ] && exit 0

# Pull the id out of the "…  [id]  …" column and open it.
agent_id="$(printf '%s' "$selection" | sed -E 's/.*\[([^]]+)\].*/\1/')"
python3 "$SCRIPT" --open "$agent_id"
