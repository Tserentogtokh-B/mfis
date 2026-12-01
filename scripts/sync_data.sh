#!/usr/bin/env bash
# Copy the data the web app needs (~7 GB, ~2-4 GB compressed) from this computer to the server (docs/deploy.md).
# Usage (Git Bash on Windows): scripts/sync_data.sh ubuntu@<server-ip> [~/project2]
set -euo pipefail
host="${1:?usage: scripts/sync_data.sh user@host [remote_dir]}"
dest="${2:-~/project2}"
cd "$(dirname "$0")/.."
# Earth Engine chunk caches and model sample caches are only needed for pipeline runs.
tar -czf - \
  --exclude='data/reference/gee_cache' \
  --exclude='data/reference/m01/samples_*' \
  --exclude='data/reference/m06/batch_*' \
  data | ssh "$host" "mkdir -p $dest && tar -xzf - -C $dest"
echo "data copied to $host:$dest/data"
