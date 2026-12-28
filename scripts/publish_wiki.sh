#!/bin/sh
# Copy the committed wiki/ to the GitHub wiki. wiki/ is the source: edits in the browser are overwritten.
# The GitHub wiki must exist (save one page in the browser first).
set -eu
repo=davidevecchi/terrario
root=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
branch=$(git -C "$root" branch --show-current)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
auth='credential.helper=!gh auth git-credential'
git -c "$auth" clone -q "https://github.com/$repo.wiki.git" "$tmp"
git -C "$tmp" rm -rq .
git -C "$root" archive HEAD:wiki | tar -x -C "$tmp"
# Wiki page links have no ".md"; links out of wiki/ must point to the code on GitHub.
sed -E -i "s#\]\(\.\./SAREnv/#](https://github.com/davidevecchi/SAREnv/blob/terrario/#g; s#\]\(\.\./#](https://github.com/$repo/blob/$branch/#g; s@\]\(([A-Za-z0-9_-]+)\.md([)#])@](\1\2@g" "$tmp"/*.md
sed -i '1{/^# /d}' "$tmp"/*.md  # GitHub shows the page name as the title
git -C "$tmp" add -A
git -C "$tmp" diff --cached --quiet && { echo "wiki is up to date"; exit 0; }
git -C "$tmp" commit -qm "sync from $repo@$(git -C "$root" rev-parse --short HEAD)"
git -c "$auth" -C "$tmp" push -q
echo "https://github.com/$repo/wiki"
