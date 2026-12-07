#!/usr/bin/env bash
# Check out one exact private commit with the opened App token (tokens.py
# open makes it Git's credential helper). Usage: clone.sh <org/repo> <sha> <dest> [--full]
# --full keeps the whole history; the default fetches only the commit.
# Git's own output is discarded: it can name private paths.
set -euo pipefail
repo=$1 sha=$2 dest=$3 depth=(--depth 1)
[[ ${4:-} == --full ]] && depth=()
[[ $sha =~ ^[0-9a-f]{40}$ ]] || { echo "::error::not a 40-character commit"; exit 1; }
[[ $repo =~ ^[A-Za-z0-9-]+/[A-Za-z0-9._-]+$ ]] || { echo "::error::bad repository name"; exit 1; }
git init -q "$dest"
git -C "$dest" remote add origin "https://github.com/$repo.git"
if ! git -C "$dest" fetch -q "${depth[@]}" --no-tags origin "$sha" >/dev/null 2>&1; then
  echo "::error::could not fetch the commit from $repo"
  exit 1
fi
git -C "$dest" -c advice.detachedHead=false checkout -q --detach FETCH_HEAD >/dev/null 2>&1
[[ $(git -C "$dest" rev-parse HEAD) == "$sha" ]] || { echo "::error::checked-out revision differs"; exit 1; }
echo "checked out $repo at ${sha:0:12}"
