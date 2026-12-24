#!/usr/bin/env bash
# Run every strategy in $1 against the prices in $2, one locked container each; results go to $3.
# No network, read-only files, no privileges, no environment, limits on memory, processes, time and output.
set -euo pipefail
code=$(realpath "$1"); inputs=$(realpath "$2"); mkdir -p "$3"; results=$(realpath "$3")
image=${LOCKBOX_IMAGE:-lepto-lockbox}; minutes=${LOCKBOX_MINUTES:-15}
cp "$inputs/manifest.json" "$results/manifest.json"
shopt -s nullglob
for f in "$code"/*.py; do
  name=$(basename "$f" .py)
  if [ -L "$f" ] || ! [[ "$name" =~ ^[a-z0-9_]{3,121}$ ]]; then echo "skipped a file with an unexpected name"; continue; fi
  # Refuse unsafe code before running it (reads the text only)
  if ! python -m leptokurtic.cli check-strategy "$f" >/dev/null; then echo "$name: fails the safety check, not run"; continue; fi
  cid="lockbox-$name"
  echo "$name: running"
  # Anything it prints is thrown away: untrusted text must not reach the build log (GitHub obeys '::' lines there)
  if timeout --kill-after=20 "${minutes}m" docker run --rm --log-driver none --name "${cid:0:60}" \
      --network none --read-only --tmpfs /tmp:rw,noexec,nosuid,size=64m \
      --cap-drop ALL --security-opt no-new-privileges --user 65534:65534 \
      --memory 3g --memory-swap 3g --cpus 2 --pids-limit 128 \
      --mount "type=bind,src=$f,dst=/job/strategy.py,readonly" \
      --mount "type=bind,src=$inputs,dst=/inputs,readonly" \
      "$image" 2>/dev/null | head -c 250000 > "$results/$name.json"
  then echo "$name: finished"
  else echo "$name: crashed or ran out of time"; docker kill "${cid:0:60}" >/dev/null 2>&1 || true; fi
done
