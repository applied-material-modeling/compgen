#!/usr/bin/env bash

# tmux cheat sheet:
#   List sessions:                 tmux ls
#   Attach to a session:           tmux attach -t fracture-case1
#   Detach without stopping it:    Ctrl-b, then d
#   Kill without attaching:        tmux kill-session -t fracture-case1

set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
# Launch the requested sweep only. Case 0 is a separate baseline and must not
# be included when starting cases 1 through 10.
config_files=()
for case_number in {1..10}; do
    config_file="$SCRIPT_DIR/configs/config_case${case_number}.json"
    if [[ ! -f "$config_file" ]]; then
        echo "Configuration file not found: $config_file" >&2
        exit 1
    fi
    config_files+=("$config_file")
done

for config_file in "${config_files[@]}"; do
    filename="$(basename "$config_file")"
    case_name="${filename#config_}"
    case_name="${case_name%.json}"
    session_name="fracture-${case_name}"

    if tmux has-session -t "$session_name" 2>/dev/null; then
        echo "Skipping $case_name: tmux session $session_name already exists."
        continue
    fi

    tmux new-session -d -s "$session_name" \
        "exec '$SCRIPT_DIR/run_fracture_predefined_local.sh' '$case_name'"
    echo "Started $case_name in tmux session $session_name"
done