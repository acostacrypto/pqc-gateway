#!/bin/sh
# Fetch a pinned source commit without falling back to a branch or tag.
set -eu

remote=$1
commit=$2
destination=$3

case "$commit" in
    ''|*[!0123456789abcdef]*)
        printf '%s\n' "Expected a full lowercase Git commit SHA: $commit" >&2
        exit 1
        ;;
esac
if [ "${#commit}" -ne 40 ]; then
    printf '%s\n' "Expected a full lowercase Git commit SHA: $commit" >&2
    exit 1
fi

git init --quiet --object-format=sha1 "$destination"
git -C "$destination" fetch --depth=1 --no-tags -- "$remote" "$commit"
actual=$(git -C "$destination" rev-parse --verify 'FETCH_HEAD^{commit}')
if [ "$actual" != "$commit" ]; then
    printf '%s\n' "Expected Git commit $commit, fetched $actual" >&2
    exit 1
fi
git -C "$destination" -c advice.detachedHead=false checkout --detach "$actual"
