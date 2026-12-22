#!/usr/bin/env python3
"""Audit an upstream TizenTube npm release before it may reach the TVs.

  check_release.py <npm version, e.g. 1.15.3, or "latest"> <report.md>

Exit 0: nothing flagged.  Exit 1: something flagged (see report).  Exit 2: could not check.
The last line printed is "COMMIT <sha>": the upstream commit the release was built from.

The npm module is published from upstream's main branch (GitHub release tags v2.x belong to the
standalone apps), so the commit is the newest one at the npm publish time, or failing that the
commit that set package.json to this version.

Checks, against what the TVs run today (the `stable` branch of this fork):
  1. an upstream commit with this package.json version exists before the npm publish
  2. our reproducible build of that commit equals the npm-published files (CRLF-normalised)
  3. npm publisher/maintainers are unchanged
  4. package.json entry points (main, serviceFile, websiteURL, packageType) are unchanged
  5. no new hostnames in the built files
  6. no increase in risky APIs (eval, new Function, cookies, beacons, WebSocket, child_process...)
  7. built size did not jump by more than 25%
"""
import json, re, subprocess, sys, tarfile, tempfile, urllib.request
from pathlib import Path

UPSTREAM = 'https://github.com/reisxd/TizenTube'
NPM = 'https://registry.npmjs.org/@foxreis%2ftizentube'
ROOT = Path(__file__).resolve().parent.parent
EXPECTED_PUBLISHERS = {'foxreis'}
RISKY = {
    'eval': r'\beval\(', 'new Function': r'new Function\(', 'document.cookie': r'document\.cookie',
    'sendBeacon': r'sendBeacon\(', 'WebSocket': r'new WebSocket\(', 'child_process': r'child_process',
    'XMLHttpRequest': r'new XMLHttpRequest', 'importScripts': r'importScripts\(',
}
ENTRY_FIELDS = ('main', 'serviceFile', 'websiteURL', 'packageType')
BUILT = ('dist/userScript.js', 'dist/service.js')


def sh(*cmd, cwd=None):
    return subprocess.run(cmd, cwd=cwd, check=True, capture_output=True, text=True).stdout


def fetch(url):
    with urllib.request.urlopen(url, timeout=60) as r:
        return r.read()


def hosts(text):
    return set(re.findall(r'https?://([a-zA-Z0-9.-]+)', text))


def risky(text):
    return {k: len(re.findall(p, text)) for k, p in RISKY.items()}


def pkg_version(src, sha):
    return json.loads(sh('git', 'show', f'{sha}:package.json', cwd=src)).get('version')


def find_commit(src, version, published):
    tip = sh('git', 'rev-list', '-1', f'--before={published}', 'HEAD', cwd=src).strip()
    if tip and pkg_version(src, tip) == version:
        return tip
    for sha in sh('git', 'rev-list', f'--before={published}', 'HEAD', '--', 'package.json', cwd=src).split():
        if pkg_version(src, sha) == version:
            return sha
    raise SystemExit(f'no upstream commit before {published} has package.json version {version}')


def build(src):
    for d, cmd in (('mods', ['npm', 'run', '-s', 'build']),
                   ('service', ['npx', 'rollup', '-c', 'rollup.config.js', '--silent'])):
        sh('npm', 'ci', '--ignore-scripts', '--no-audit', '--no-fund', '--loglevel=error', cwd=src / d)
        sh(*cmd, cwd=src / d)


def main(version, report_path):
    flags, notes = [], []
    meta = json.loads(fetch(NPM))
    if version == 'latest':
        version = meta['dist-tags']['latest']
    if version not in meta['versions']:
        raise SystemExit(f'npm has no version {version}')
    npm_ver, published = meta['versions'][version], meta['time'][version]

    publisher = npm_ver.get('_npmUser', {}).get('name')
    maintainers = {m['name'] for m in meta.get('maintainers', [])}
    if publisher not in EXPECTED_PUBLISHERS or maintainers != EXPECTED_PUBLISHERS:
        flags.append(f'npm publisher/maintainers changed: publisher={publisher}, maintainers={sorted(maintainers)}')
    notes.append(f'npm {version} published {published} by {publisher}')

    sh('git', 'fetch', '-q', 'origin', 'stable', cwd=ROOT)
    with tempfile.TemporaryDirectory() as d:
        work = Path(d)
        src = work / 'src'
        sh('git', 'clone', '-q', UPSTREAM, str(src))
        sha = find_commit(src, version, published)
        sh('git', 'checkout', '-q', sha, cwd=src)
        notes.append(f'upstream commit {sha[:10]}: {sh("git", "log", "-1", "--format=%s", cwd=src).strip()}')
        build(src)

        tgz = work / 'npm.tgz'
        tgz.write_bytes(fetch(npm_ver['dist']['tarball']))
        tarfile.open(tgz).extractall(work / 'npm', filter='data')
        for f in BUILT:
            # upstream builds on Windows: CRLF in sources ends up as real CRLF or as "\r\n"
            # escapes inside bundled string literals (the embedded CSS), so normalise both sides
            norm = lambda b: b.replace(b'\r\n', b'\n').replace(b'\\r\\n', b'\\n')
            ours, theirs = norm((src / f).read_bytes()), norm((work / 'npm/package' / f).read_bytes())
            if ours != theirs:
                flags.append(f'{f}: our build of {sha[:10]} differs from the npm-published file')
            else:
                notes.append(f'{f}: reproducible build matches npm')

        upstream_pkg = json.loads((src / 'package.json').read_text())
        current_pkg = json.loads(sh('git', 'show', 'origin/stable:package.json', cwd=ROOT))
        for k in ENTRY_FIELDS:
            if upstream_pkg.get(k) != current_pkg.get(k):
                flags.append(f'package.json {k} changed: {current_pkg.get(k)!r} -> {upstream_pkg.get(k)!r}')

        for f in BUILT:
            new, old = (src / f).read_text(), sh('git', 'show', f'origin/stable:{f}', cwd=ROOT)
            added = sorted(hosts(new) - hosts(old))
            if added:
                flags.append(f'{f}: new hostnames {added}')
            rn, ro = risky(new), risky(old)
            for k in RISKY:
                if rn[k] > ro[k]:
                    flags.append(f'{f}: {k} used {rn[k]}x (was {ro[k]}x)')
            growth = (len(new) - len(old)) / max(len(old), 1)
            notes.append(f'{f}: size {len(old)} -> {len(new)} bytes ({growth:+.1%})')
            if growth > 0.25:
                flags.append(f'{f}: size grew {growth:.0%}')

        changelog = sh('git', 'log', '--oneline', '-20', sha, cwd=src)

    status = 'FLAGGED' if flags else 'CLEAN'
    lines = [f'# TizenTube {version} audit: {status}', '']
    if flags:
        lines += ['## Flags (a human must review before merging)', *[f'- ⚠ {f}' for f in flags], '']
    lines += ['## Checks', *[f'- {n}' for n in notes], '', '## Upstream commits', '```', changelog.strip(), '```']
    Path(report_path).write_text('\n'.join(lines) + '\n')
    print(f'{status}: {len(flags)} flag(s); report at {report_path}')
    print(f'COMMIT {sha}')
    return 1 if flags else 0


if __name__ == '__main__':
    try:
        sys.exit(main(*sys.argv[1:3]))
    except subprocess.CalledProcessError as e:
        print(f'could not check: {e.cmd}: {e.stderr}', file=sys.stderr)
        sys.exit(2)
