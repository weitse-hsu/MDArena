#!/usr/bin/env bash
# Make root-squashed agent session files readable by their owner-on-paper.
#
# On an NFS export with `root_squash`, files the Harbor container wrote as root
# are owned by `nobody` with mode 0600. `sudo chown` cannot fix this from the
# client: the client's root is squashed to `nobody` too, and `nobody` has no
# CAP_CHOWN on the server. Only the NFS server's root could chown them.
#
# But a container is squashed to that same `nobody` -- which *is* the file
# owner -- so it can chmod them. That is the one identity available here that
# can, and it needs no sudo, only membership of the `docker` group.
set -euo pipefail

if [ $# -eq 0 ]; then
    echo "usage: $0 <jobs-root> [<jobs-root> ...]" >&2
    exit 2
fi

for root in "$@"; do
    abs=$(readlink -f "$root")
    [ -d "$abs" ] || { echo "not a directory: $root" >&2; exit 1; }
    echo "==> $abs"
    # `chmod -R a+rX` per session store, not one big parenthesised find
    # expression: busybox's find accepts the grouped `-o` form and then applies
    # nothing, silently. Recursing from each matched directory is what actually
    # works, and `X` sets +x on directories only, so files stay non-executable.
    docker run --rm -v "$abs":/jobs alpine \
        find /jobs -type d -name sessions -exec chmod -R a+rX {} +
done
echo "done"
