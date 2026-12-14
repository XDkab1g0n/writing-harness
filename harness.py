"""Small, read-only Git canon explorer and manuscript workspace CLI."""
import argparse
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys


def git(repo, *args):
    p = subprocess.run(['git', '--no-pager', '-C', str(repo), *args],
                       capture_output=True)
    if p.returncode:
        raise ValueError(p.stderr.decode('utf-8', 'replace').strip() or 'git failed')
    return p.stdout


def resolve(repo, ref):
    return git(repo, 'rev-parse', '--verify', '--end-of-options', ref + '^{commit}').decode().strip()


def scope_path(value):
    if value == '':
        return 'world'
    p = PurePosixPath(value)
    if p.is_absolute() or '..' in p.parts or '\\' in value or ':' in value:
        raise ValueError('expected a relative canon path')
    return str(p) if p.parts and p.parts[0] == 'world' else str(PurePosixPath('world') / p)


def paths(repo, commit, scope):
    names = git(repo, 'ls-tree', '-r', '-z', '--name-only', commit, '--', 'world').decode('utf-8').split('\0')
    return sorted(p for p in names if p.endswith('.md') and (p == scope or p.startswith(scope + '/')))


def source(repo, commit, path):
    return git(repo, 'show', commit + ':' + path).decode('utf-8').splitlines()


def navigation(line):
    """Recognize link lists and short cross-references, not prose with inline links."""
    if '](' not in line:
        return False
    rest, count = re.subn(r'\[[^\]]+\]\([^)]+\)', '', line)
    if not count:
        return False
    # Includes topic labels, 「另見」 and paired 「…見…；…見…」 references.
    for part in rest.split('；'):
        label = part.strip(' \t-+*·、。，,與')
        if label and not re.fullmatch(r'[^。！？]{0,24}(?:見|：|:)', label):
            return False
    return True


def matches(repo, commit, scope, query):
    for path in paths(repo, commit, scope):
        for n, line in enumerate(source(repo, commit, path), 1):
            pos = line.casefold().find(query)
            if pos < 0 and not (n == 1 and query in path.casefold()):
                continue
            start = max(0, pos - 60)
            excerpt = ('…' if start else '') + line[start:start+240] + ('…' if len(line)>start+240 else '')
            yield path, n, line, excerpt


def search(a, commit):
    query = a.query.casefold()
    if not query.strip():
        raise ValueError('query must not be empty')
    hits = matches(a.canon, commit, scope_path(a.scope), query)
    if a.order == 'path':  # Original streaming order and output.
        count = 0
        for path, n, _, excerpt in hits:
            if count == a.limit:
                print('... more matches; narrow --scope or increase --limit')
                return
            print(f'{path}:{n}: {excerpt}')
            count += 1
        if not count:
            print('No literal matches; not evidence that canon is unset.')
        return

    files = {}
    for path, n, line, excerpt in hits:
        if navigation(line):
            priority = 2
        elif re.match(r'^ {0,3}#{1,6}\s', line):
            priority = 0
        else:
            priority = 1
        files.setdefault(path, []).append((priority, n, excerpt))
    if not files:
        print('No literal matches; not evidence that canon is unset.')
        return

    # One representative per file, including link-only files, before repeat hits.
    ranked = []
    for path, rows in files.items():
        for turn, (priority, n, excerpt) in enumerate(sorted(rows)):
            ranked.append((turn, priority, path, n, excerpt))
    # Repeated links must not crowd out further text from another file.
    ranked.sort(key=lambda row: (row[0] > 0 and row[1] == 2, row))
    shown = ranked[:a.limit]
    for _, priority, path, n, excerpt in sorted(shown, key=lambda row: row[1] == 2):
        marker = '[nav] ' if priority == 2 else ''
        print(f'{path}:{n}: {marker}{excerpt}')
    if len(shown) < len(ranked):
        covered = len({row[2] for row in shown})
        remaining = len(ranked) - len(shown)
        noun = 'match' if remaining == 1 else 'matches'
        print(f'... {remaining} more {noun}; {covered}/{len(files)} files shown; '
              f'narrow --scope or use --limit {len(ranked)}')


def positive(value):
    n = int(value)
    if n < 1:
        raise argparse.ArgumentTypeError('must be positive')
    return n


def slug(value):
    if not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', value):
        raise ValueError('use an English kebab-case story slug')
    return value


def within(root, name):
    root = root.resolve()
    p = (root / name).resolve()
    if not p.is_relative_to(root) or p == root:
        raise ValueError('path must stay inside workspace')
    return p


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--canon', default=os.getenv('WH_CANON', 'canon'), type=Path)
    parser.add_argument('--workspace', default=os.getenv('WH_WORKSPACE', 'workspace'), type=Path)
    parser.add_argument('--ref', help='Git commit, branch or tag (default HEAD; story pin if selected)')
    parser.add_argument('--story', help='use this workspace story’s pinned canon commit')
    groups = parser.add_subparsers(dest='group', required=True)
    c = groups.add_parser('canon')
    commands = c.add_subparsers(dest='cmd', required=True)
    t = commands.add_parser('tree'); t.add_argument('scope', nargs='?', default='world')
    t.add_argument('--depth', type=positive, default=2); t.add_argument('--limit', type=positive, default=80)
    s = commands.add_parser('search'); s.add_argument('query'); s.add_argument('--scope', default='world')
    s.add_argument('--limit', type=positive, default=20)
    s.add_argument('--order', choices=('files', 'path'), default='files',
                   help='cover files first, or use original path and line order')
    r = commands.add_parser('read'); r.add_argument('path'); r.add_argument('--start', type=positive, default=1)
    r.add_argument('--lines', type=positive, default=100)
    w = groups.add_parser('workspace'); actions = w.add_subparsers(dest='cmd', required=True)
    n = actions.add_parser('new'); n.add_argument('name')
    actions.add_parser('list')
    z = actions.add_parser('snapshot'); z.add_argument('name'); z.add_argument('source'); z.add_argument('destination')
    a = parser.parse_args(argv)
    try:
        if a.group == 'workspace':
            if a.cmd == 'list':
                if a.workspace.exists():
                    for p in sorted(a.workspace.iterdir()):
                        if p.is_dir() and not p.is_symlink() and (p / '.canon-ref').is_file():
                            print(p.name, (p / '.canon-ref').read_text(encoding='utf-8').strip(), sep='\t')
                return 0
            root = within(a.workspace, slug(a.name))
            if a.cmd == 'new':
                commit = resolve(a.canon, a.ref or 'HEAD')
                root.mkdir(parents=True, exist_ok=False)
                (root / '.canon-ref').write_text(commit + '\n', encoding='utf-8')
                print(root, commit, sep='\t')
            else:
                if not (root / '.canon-ref').is_file():
                    raise ValueError('not an initialized story')
                if any(Path(v).is_absolute() or '..' in Path(v).parts or v == '.canon-ref' for v in (a.source, a.destination)):
                    raise ValueError('use relative manuscript paths, not metadata')
                src, dst = within(root, a.source), within(root, a.destination)
                if src.suffix != '.md' or dst.suffix != '.md':
                    raise ValueError('snapshots require Markdown files')
                data = src.read_bytes()
                dst.parent.mkdir(parents=True, exist_ok=True)
                with dst.open('xb') as f:
                    f.write(data)
                print(dst)
            return 0
        ref = a.ref
        if a.story:
            if ref:
                raise ValueError('choose --story or --ref, not both')
            ref = (within(a.workspace, slug(a.story)) / '.canon-ref').read_text(encoding='utf-8').strip()
        commit = resolve(a.canon, ref or 'HEAD')
        print('canon@' + commit, file=sys.stderr)
        if a.cmd == 'tree':
            scope = scope_path(a.scope)
            entries = set()
            for p in paths(a.canon, commit, scope):
                if p == scope:
                    entries.add(p); continue
                rest = p[len(scope)+1:].split('/')
                for d in range(1, min(len(rest), a.depth)+1):
                    entries.add(scope + '/' + '/'.join(rest[:d]) + ('/' if d < len(rest) else ''))
            if not entries:
                raise ValueError('no Markdown files in scope')
            for p in sorted(entries)[:a.limit]:
                print(p)
            if len(entries) > a.limit:
                print(f'... {len(entries)-a.limit} more; narrow scope or increase --limit')
        elif a.cmd == 'search':
            search(a, commit)
        else:
            p = scope_path(a.path)
            if p not in paths(a.canon, commit, p):
                raise ValueError('not a canon Markdown file')
            lines = source(a.canon, commit, p)
            if a.start > len(lines):
                raise ValueError('start exceeds file length')
            end = min(len(lines), a.start - 1 + a.lines)
            for i in range(a.start, end+1):
                print(f'{i}: {lines[i-1]}')
            if end < len(lines):
                print(f'... {len(lines)-end} more; use --start {end+1}')
        return 0
    except (OSError, ValueError, UnicodeError) as e:
        print(f'error: {e}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
