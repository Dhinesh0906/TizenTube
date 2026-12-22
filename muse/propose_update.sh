#!/bin/sh
# Turns an audited upstream TizenTube npm release into a pull request against the protected
# `stable` branch. Never pushes to `stable` itself: the owner approves and merges the PR.
#   muse/propose_update.sh <npm version, e.g. 1.15.3, or "latest">
set -e
VERSION="${1:-latest}"
cd "$(dirname "$0")/.."
REPORT="$(mktemp "${TMPDIR:-/tmp}/tizentube-audit.XXXXXX")"

git fetch -q origin stable tv
status=0; OUT=$(python3 muse/check_release.py "$VERSION" "$REPORT") || status=$?
echo "$OUT"
[ "$status" -eq 2 ] && { echo "audit could not run; not proposing"; exit 2; }
COMMIT=$(echo "$OUT" | awk '/^COMMIT /{print $2}')
VERSION=$(sed -n 's/^# TizenTube \([^ ]*\) audit.*/\1/p' "$REPORT")
BRANCH="update/$VERSION"

if [ "$(git show origin/stable:package.json | python3 -c 'import json,sys;print(json.load(sys.stdin)["version"])')" = "$VERSION" ]; then
  echo "stable already has $VERSION"; exit 0
fi
if git ls-remote --exit-code origin "refs/heads/$BRANCH" >/dev/null 2>&1; then
  echo "$BRANCH already proposed"; exit 0
fi

git fetch -q https://github.com/reisxd/TizenTube.git "$COMMIT"
git checkout -q -B "$BRANCH" origin/stable
git merge -q --no-edit -X theirs "$COMMIT"   # our only source change is re-applied by tv-build.sh
git show origin/tv:tv-build.sh > tv-build.sh   # build with the reviewed script from `tv`
./tv-build.sh stable
git push -q origin "$BRANCH"

if [ "$status" -eq 0 ]; then
  gh pr create --base stable --head "$BRANCH" --title "TizenTube $VERSION (audit clean)" --body-file "$REPORT"
else
  gh pr create --draft --base stable --head "$BRANCH" --title "⚠ TizenTube $VERSION (audit FLAGGED, review needed)" --body-file "$REPORT"
fi
