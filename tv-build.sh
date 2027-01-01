#!/bin/sh
# Builds the TV module from this checkout for a jsDelivr ref (a tag or the protected `stable`
# branch) and commits the result. TVs load it as:
#   Samsung (You2Tube/TizenBrew):  gh/Dhinesh0906/TizenTube@<ref>   (package.json -> dist/*)
#   Chromecast (TizenTube Cobalt): gh/Dhinesh0906/TizenTube@<ref>/cobalt.js
# Usage: ./tv-build.sh stable        (then open a pull request into `stable`)
#        ./tv-build.sh tv-1.15.3 tag (also creates that tag)
set -e
REF="${1:?usage: tv-build.sh <ref, e.g. stable or tv-1.15.3> [tag]}"
cd "$(dirname "$0")"

# Casting from a phone launches the module by name; point it at the same ref the TV loads
# (perl -pi works the same on macOS and Linux, unlike sed -i)
perl -pi -e "s#moduleName: '[^']*'#moduleName: 'Dhinesh0906/TizenTube\@$REF'#; s#moduleType: '[^']*'#moduleType: 'gh'#" service/service.js

(cd mods && npm ci --ignore-scripts --no-audit --no-fund --loglevel=error && npm run -s build)
(cd service && npm ci --ignore-scripts --no-audit --no-fund --loglevel=error && npx rollup -c rollup.config.js --silent)
cp dist/userScript.js cobalt.js

git add -f dist cobalt.js service/service.js tv-build.sh
git commit -q -m "TV build for @$REF"
[ "$2" = tag ] && git tag "$REF"
echo "Built for @$REF"
