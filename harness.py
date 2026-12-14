"""Small, read-only Git canon explorer and manuscript workspace CLI."""
import argparse
import datetime
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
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


def _chmod_retry(func, path, _exc):
    os.chmod(path, stat.S_IWRITE)
    func(path)


def remove_tree(path):
    """Delete a directory tree, clearing Windows read-only bits if needed."""
    kw = {'onexc': _chmod_retry} if sys.version_info >= (3, 12) else {'onerror': _chmod_retry}
    shutil.rmtree(path, **kw)


def clean_cell(value, label, *, required=True):
    text = value.strip()
    if '\r' in text or '\n' in text:
        raise ValueError(f'{label} must be single-line')
    if required and not text:
        raise ValueError(f'{label} must not be empty')
    return text.replace('|', r'\|')


def validate_title(value):
    title = value.strip()
    if (not title or title == 'README' or title.endswith('.md')
            or '..' in title or any(c in title for c in '/\\:\r\n|')):
        raise ValueError('invalid story title')
    return title


def archive_story(a):
    """Normalize a finished draft into library/stories/ and prepend stories/README.md."""
    if not a.library.is_dir():
        raise ValueError(f'library directory not found: {a.library}; run bootstrap.py first')
    root = within(a.workspace, slug(a.name))
    if not (root / '.canon-ref').is_file():
        raise ValueError('not an initialized story')
    if Path(a.source).is_absolute() or '..' in Path(a.source).parts or a.source == '.canon-ref':
        raise ValueError('use relative manuscript paths, not metadata')
    src = within(root, a.source)
    if src.suffix != '.md' or not src.is_file():
        raise ValueError('archive requires an existing Markdown source file')

    title = validate_title(a.title)
    date_str = a.date or datetime.date.today().isoformat()
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', date_str):
        raise ValueError('date must use YYYY-MM-DD')
    datetime.date.fromisoformat(date_str)
    period = clean_cell(a.period, 'period', required=True)
    summary = clean_cell(a.summary, 'summary', required=True)
    note = clean_cell(a.note, 'note', required=False) or '待讀'

    stories_dir = a.library / 'stories'
    dst = within(stories_dir, f'{title}.md')
    readme = stories_dir / 'README.md'
    link_token = f']({title}.md)'

    existing_readme = None
    if readme.is_file():
        existing_readme = readme.read_text(encoding='utf-8').replace('\r\n', '\n').replace('\r', '\n')
    if not a.overwrite:
        if dst.exists():
            raise ValueError(f'story already archived: {dst.name}')
        if existing_readme is not None and link_token in existing_readme:
            raise ValueError(f'story already listed in stories/README.md: {title}')

    text = src.read_text(encoding='utf-8-sig').replace('\r\n', '\n').replace('\r', '\n')
    if not text.endswith('\n'):
        text += '\n'

    stories_dir.mkdir(parents=True, exist_ok=True)
    with dst.open('wb' if a.overwrite else 'xb') as f:
        f.write(text.encode('utf-8'))

    row = f'| {date_str} | [〈{title}〉]({title}.md) | {period}｜{summary} | {note} |'
    if existing_readme is None:
        new_readme = '\n'.join([
            '# 作品總目（新 → 舊）',
            '',
            '| 日期 | 篇名 | 時期與視角／核心發展 | 讀者評價與備註 |',
            '|---|---|---|---|',
            row,
        ]) + '\n'
    else:
        lines = existing_readme.splitlines()
        replaced = False
        if a.overwrite:
            for i, line in enumerate(lines):
                if line.lstrip().startswith('|') and link_token in line:
                    lines[i] = row
                    replaced = True
                    break
        if not replaced:
            sep = next((i for i, line in enumerate(lines) if re.match(r'^\|\s*-+', line)), None)
            if sep is None:
                raise ValueError('stories/README.md is missing a Markdown table separator')
            lines.insert(sep + 1, row)
        new_readme = '\n'.join(lines) + '\n'

    readme.write_bytes(new_readme.encode('utf-8'))
    print(f'archived\t{dst}')
    print(f'catalog\t{readme}')


def check_library(a):
    """Validate encoding, story catalog sync, taste length, and example line ranges."""
    if not a.library.is_dir():
        raise ValueError(f'library directory not found: {a.library}')
    lib_root = a.library.resolve()
    errors = []
    md_files = sorted(p for p in a.library.rglob('*.md') if '.git' not in p.parts)

    for md in md_files:
        rel = md.relative_to(a.library).as_posix()
        raw = md.read_bytes()
        if raw.startswith(b'\xef\xbb\xbf'):
            errors.append(f'{rel}: UTF-8 BOM is not allowed')
        if b'\r' in raw:
            errors.append(f'{rel}: CR/CRLF line endings are not allowed')
        try:
            raw.decode('utf-8')
        except UnicodeDecodeError:
            errors.append(f'{rel}: invalid UTF-8')

    stories_dir = a.library / 'stories'
    if stories_dir.is_dir():
        actual = sorted(p.name for p in stories_dir.iterdir()
                        if p.is_file() and p.suffix == '.md' and p.name != 'README.md')
        s_readme = stories_dir / 'README.md'
        if not s_readme.is_file():
            errors.append('stories/README.md is missing')
        else:
            links = re.findall(r'\]\(([^)#]+\.md)\)', s_readme.read_text(encoding='utf-8', errors='replace'))
            seen = set()
            dups = sorted({x for x in links if x in seen or seen.add(x)})
            if dups:
                errors.append(f'stories/README.md has duplicate links: {", ".join(dups)}')
            missing = sorted(set(actual) - set(links))
            extra = sorted(set(links) - set(actual))
            if missing:
                errors.append(f'stories/README.md missing entries: {", ".join(missing)}')
            if extra:
                errors.append(f'stories/README.md broken links: {", ".join(extra)}')

    taste = a.library / 'taste.md'
    if taste.is_file():
        count = len(taste.read_text(encoding='utf-8', errors='replace').splitlines())
        if count > 50:
            errors.append(f'taste.md exceeds 50 lines ({count})')

    ex_dir = a.library / 'examples'
    ex_readme = ex_dir / 'README.md'
    if ex_readme.is_file():
        ex_lines = ex_readme.read_text(encoding='utf-8', errors='replace').splitlines()
        current_file = None
        for idx, line in enumerate(ex_lines, 1):
            for rel_link in re.findall(r'\]\(([^)#]+\.md)(?:#[^)]*)?\)', line):
                target = (ex_dir / rel_link).resolve()
                if not target.is_relative_to(lib_root) or not target.is_file():
                    errors.append(f'examples/README.md:{idx}: broken link {rel_link}')
            hdr = re.match(r'^#{1,6}\s+.*\]\(([^)#]+\.md)\)', line)
            if hdr:
                current_file = hdr.group(1)
            m = re.search(r'`([^`]+)`（`L(\d+)[–-]L(\d+)`）', line)
            if m:
                title, start, end = m.group(1), int(m.group(2)), int(m.group(3))
                if not current_file:
                    errors.append(f'examples/README.md:{idx}: missing section file for {title}')
                    continue
                target = (ex_dir / current_file).resolve()
                if not target.is_file():
                    continue
                t_lines = target.read_text(encoding='utf-8', errors='replace').splitlines()
                if start < 1 or end < start or end > len(t_lines):
                    errors.append(f'examples/README.md:{idx}: invalid line range L{start}-L{end} for {current_file}')
                    continue
                if t_lines[start - 1] != f'### {title}':
                    errors.append(f'examples/README.md:{idx}: {current_file}:{start} does not match "### {title}"')
                if not t_lines[end - 1].strip():
                    errors.append(f'examples/README.md:{idx}: {current_file}:{end} is blank')
                next_line = next((l for l in t_lines[end:] if l.strip() and l.strip() != '---'), None)
                if next_line is not None and not next_line.startswith('### '):
                    errors.append(f'examples/README.md:{idx}: {current_file}:{end} does not reach end of section')

    if errors:
        for err in errors:
            print(f'error: {err}', file=sys.stderr)
        return 1
    print(f'OK: {len(md_files)} markdown files checked')
    return 0


def repo_status(path, *, fetch=False):
    """Return (head, sync, tree) for a repo directory without mutating worktree."""
    if not path.exists():
        return ('missing', '-', 'missing')
    probe = subprocess.run(['git', '--no-pager', '-C', str(path), 'rev-parse', '--is-inside-work-tree'],
                           capture_output=True)
    if probe.returncode or probe.stdout.decode('utf-8', 'replace').strip() != 'true':
        return ('local-only', '-', 'local')
    head = git(path, 'rev-parse', '--short', 'HEAD').decode().strip()
    tree = 'dirty' if git(path, 'status', '--porcelain').strip() else 'clean'
    up = subprocess.run(['git', '--no-pager', '-C', str(path), 'rev-parse', '--abbrev-ref',
                         '--symbolic-full-name', '@{u}'], capture_output=True)
    if up.returncode:
        sym = subprocess.run(['git', '--no-pager', '-C', str(path), 'symbolic-ref', '-q', 'HEAD'],
                             capture_output=True)
        return (head, 'no-upstream' if sym.returncode == 0 else 'detached', tree)
    if fetch:
        fr = subprocess.run(['git', '--no-pager', '-C', str(path), 'fetch', '--quiet'], capture_output=True)
        if fr.returncode:
            return (head, 'fetch-failed', tree)
    ahead, behind = map(int, git(path, 'rev-list', '--left-right', '--count', 'HEAD...@{u}').decode().split())
    if ahead == 0 and behind == 0:
        sync = 'up-to-date'
    elif ahead > 0 and behind == 0:
        sync = f'ahead {ahead}'
    elif ahead == 0:
        sync = f'behind {behind}'
    else:
        sync = f'diverged +{ahead}/-{behind}'
    return (head, sync, tree)


def status_cmd(a):
    canon_head, canon_sync, canon_tree = repo_status(a.canon, fetch=a.fetch)
    if canon_sync in ('missing', 'local-only'):
        raise ValueError(f'canon is not a Git repository: {a.canon}')
    print('canon', canon_head, canon_sync, canon_tree, sep='\t')
    lib_ok = True
    if a.library.exists():
        lib_head, lib_sync, lib_tree = repo_status(a.library, fetch=a.fetch)
        print('library', lib_head, lib_sync, lib_tree, sep='\t')
        if lib_sync != 'local-only':
            lib_ok = (lib_sync == 'up-to-date' and lib_tree == 'clean')
    else:
        print('library', '-', 'not-configured', '-', sep='\t')
    stories = 0
    if a.workspace.is_dir():
        stories = sum(1 for p in a.workspace.iterdir()
                      if p.is_dir() and not p.is_symlink() and (p / '.canon-ref').is_file())
    print('workspace', f'{stories} stories', sep='\t')
    if a.fetch and (canon_sync != 'up-to-date' or canon_tree != 'clean' or not lib_ok):
        print('error: repository is not clean and synced with upstream', file=sys.stderr)
        return 1
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--canon', default=os.getenv('WH_CANON', 'canon'), type=Path)
    parser.add_argument('--workspace', default=os.getenv('WH_WORKSPACE', 'workspace'), type=Path)
    parser.add_argument('--library', default=os.getenv('WH_LIBRARY', 'library'), type=Path)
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
    cl = actions.add_parser('clean'); cl.add_argument('name')
    l = groups.add_parser('library'); l_actions = l.add_subparsers(dest='cmd', required=True)
    ar = l_actions.add_parser('archive'); ar.add_argument('name'); ar.add_argument('source'); ar.add_argument('title')
    ar.add_argument('--period', required=True); ar.add_argument('--summary', required=True)
    ar.add_argument('--note', default='待讀'); ar.add_argument('--date'); ar.add_argument('--overwrite', action='store_true')
    l_actions.add_parser('check')
    st = groups.add_parser('status'); st.add_argument('--fetch', action='store_true')
    a = parser.parse_args(argv)
    try:
        if a.group == 'status':
            return status_cmd(a)
        if a.group == 'library':
            if a.cmd == 'archive':
                archive_story(a)
                return 0
            return check_library(a)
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
            elif a.cmd == 'clean':
                if not (root / '.canon-ref').is_file():
                    raise ValueError('not an initialized story')
                remove_tree(root)
                print(f'removed\t{root}')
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
