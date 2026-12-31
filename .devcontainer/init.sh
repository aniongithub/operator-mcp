#!/usr/bin/env bash
set -euo pipefail

readonly script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
readonly output_file="${script_dir}/docker-compose.worktree.yml"

mkdir -p .operator-adb
chmod 700 .operator-adb

if [[ ! -f .git ]]; then
    cp "${script_dir}/docker-compose.worktree.yml.in" "${output_file}"
    exit 0
fi

git_common_dir="$(git rev-parse --path-format=absolute --git-common-dir)"
escaped_git_common_dir="${git_common_dir//\'/\'\'}"

cat >"${output_file}" <<EOF
services:
  app:
    volumes:
      - type: bind
        source: '${escaped_git_common_dir}'
        target: '${escaped_git_common_dir}'
        consistency: cached
EOF
