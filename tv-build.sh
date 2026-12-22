#!/bin/sh
# Builds the TV module from this checkout and tags it, so TizenBrew can load it pinned as
# gh/Dhinesh0906/TizenTube@<tag> instead of the upstream npm package.
# Usage: ./tv-build.sh tv-1.15.2   (then: git push origin tv <tag>)
set -e
TAG="${1:?usage: tv-build.sh <tag, e.g. tv-1.15.2>}"
cd "$(dirname "$0")"

# Casting from a phone launches the module by name; point it at this pinned build
sed -i '' -E "s#moduleName: '[^']*'#moduleName: 'Dhinesh0906/TizenTube@$TAG'#; s#moduleType: '[^']*'#moduleType: 'gh'#" service/service.js

(cd mods && npm ci --ignore-scripts --no-audit --no-fund --loglevel=error && npm run -s build)
(cd service && npm ci --ignore-scripts --no-audit --no-fund --loglevel=error && npx rollup -c rollup.config.js --silent)

git add -f dist service/service.js tv-build.sh
git commit -q -m "TV build $TAG"
git tag "$TAG"
echo "Built and tagged $TAG; push with: git push origin tv $TAG"
