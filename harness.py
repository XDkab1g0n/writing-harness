"""Small, read-only Git canon explorer, manuscript workspace, and library CLI."""
import argparse
from collections import Counter
import datetime
import os
from pathlib import Path, PurePosixPath
import random
import re
import shutil
import stat
import statistics
import subprocess
import sys

BASE_DIR = Path(__file__).resolve().parent
HEADING_RE = re.compile(r'^ {0,3}(#{1,6})\s+(.+?)\s*$')
FENCE_RE = re.compile(r'^ {0,3}(?:```|~~~)')
BOOK_LINK_RE = re.compile(r'《[^》]*(?:\.md|/)[^》]*》')
MD_LINK_RE = re.compile(r'\[[^\]]+\]\([^)]+\)')
EXAMPLE_ITEM_RE = re.compile(r'`([^`]+)`[（(]`L(\d+)[–-]L(\d+)`[）)](?:[：:]\s*(.*))?')
STORY_COUNT_RE = re.compile(r'(收錄全部\s*)\d+(\s*篇)')
BAD_TITLE_CHARS = set('/\\:\r\n|)#[]*?<>"')
SPEC_ONLY_START_RE = re.compile(r'^\s*<!--\s*spec-only\s*-->\s*$', re.IGNORECASE)
SPEC_ONLY_END_RE = re.compile(r'^\s*<!--\s*/spec-only\s*-->\s*$', re.IGNORECASE)
TABLE_SEP_RE = re.compile(r'^\|\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)*\|?\s*$')
BULLET_RE = re.compile(r'^\s*[-*]\s+(.*)$')
DIALOGUE_QUOTE_CHARS = set('「『"')
CJK_CHAR_RE = re.compile(r'[\u4e00-\u9fff]')
CJK_RUN_RE = re.compile(r'[\u4e00-\u9fff]{2,}')
INLINE_DOUBLE_BRACKET_RE = re.compile(r'『([^』\n]{1,10})』')
INLINE_SINGLE_BRACKET_RE = re.compile(r'「([^」\n]{1,8})」')
HUD_NUMBER_RE = re.compile(
    r'\d+(?:\.\d+)?%'
    r'|百分之[零一二三四五六七八九十百點]+'
    r'|零點[一二三四五六七八九]+秒'
    r'|\d+\.\d+\s*秒'
    r'|毫秒'
    r'|\d{1,2}:\d{2}'
    r'|(?:凌晨|上午|下午|晚上|晚間)[一二三四五六七八九十兩]+點[零一二三四五六七八九十半]+'
    r'|(?:體重|身高)[^，。！？\n]{0,6}(?:公斤|公分|kg|cm)',
    re.IGNORECASE,
)
INLINE_TAG_LEFT_BLOCK = set(' \t：，。！？；、—（「『(')
INLINE_TAG_RIGHT_BLOCK = set(' \t，。！？；、—）」』)')
NGRAM_EDGE_PARTICLES = frozenset('的了著着過地得與和或把被讓給從向往到於在是有不也就能都還又再更最這那你妳我他她它上中下內外前後左右開出來去')
NGRAM_INNER_PARTICLES = frozenset('的了著着地得')
TELEMETRY_STOPWORDS = frozenset({
    '的是', '一個', '沒有', '自己', '什麼', '已經', '就是', '不是', '他們', '她們',
    '我們', '這裡', '那裡', '時候', '聲音', '目光', '視線', '空氣', '東西', '一下',
    '一點', '起來', '出來', '下去', '過去', '回來', '知道', '覺得', '看著', '說道',
    '因為', '所以', '但是', '不過', '雖然', '如果', '可以', '這個', '那個', '這些',
    '那些', '這樣', '那樣', '一樣', '有些', '所有', '幾乎', '只是', '還是', '而且',
    '然後', '其實', '應該', '突然', '立刻', '開始', '現在', '剛才', '同時', '之間',
    '像是', '好像', '非常', '一直', '一起', '重新', '繼續', '決定', '需要', '正在',
    '不會', '不能', '不要', '不用', '似乎', '原本', '最後', '終於', '居然',
    '甚至', '完全', '直接', '根本', '整個', '一邊', '另一', '上面', '下面', '裡面',
    '外面', '前面', '後面', '旁邊', '身後', '身前', '腳下', '眼前', '耳邊', '手中',
    '手裡', '心裡', '腦中', '瞬間', '片刻', '時間', '地方', '情況', '問題', '方式',
    '樣子', '事情', '世界', '對方', '所有人', '這件事', '那一刻', '這一瞬',
    '那種', '這種', '每一', '一種', '兩個', '三個', '半個', '這麼', '那麼', '怎麼',
    '為什麼', '是不是', '能不能', '發出', '出現', '伸出', '露出', '退後', '抬頭',
    '低頭', '轉身', '停下', '落下', '穿過', '掠過', '掃過', '衝出', '砸向', '位置',
})


def default_root(env_name, name):
    """Resolve root from env var, CWD if present, or harness directory."""
    env = os.getenv(env_name)
    if env:
        return Path(env)
    cwd_path = Path(name)
    return cwd_path if cwd_path.exists() else BASE_DIR / name


def git(repo, *args):
    p = subprocess.run(['git', '--no-pager', '-C', str(repo), *args],
                       capture_output=True)
    if p.returncode:
        raise ValueError(p.stderr.decode('utf-8', 'replace').strip() or 'git failed')
    return p.stdout


def resolve(repo, ref):
    return git(repo, 'rev-parse', '--verify', '--end-of-options', ref + '^{commit}').decode().strip()


def scope_path(value):
    """Normalize relative canon paths (including Windows backslashes and canon/world prefix)."""
    value = value.replace('\\', '/')
    if value == '':
        return 'world'
    p = PurePosixPath(value)
    if p.is_absolute() or '..' in p.parts or ':' in value:
        raise ValueError('expected a relative canon path')
    parts = p.parts[1:] if len(p.parts) >= 2 and p.parts[:2] == ('canon', 'world') else p.parts
    if not parts:
        return 'world'
    p = PurePosixPath(*parts)
    return str(p) if p.parts[0] == 'world' else str(PurePosixPath('world') / p)


def canon_git_prefix(repo):
    """Return relative POSIX prefix of `repo` inside its Git toplevel ('' when repo IS toplevel)."""
    top = Path(git(repo, 'rev-parse', '--show-toplevel').decode('utf-8').strip()).resolve()
    rel = os.path.relpath(Path(repo).resolve(), top).replace('\\', '/')
    return '' if rel in ('', '.') else rel.rstrip('/') + '/'


def paths(repo, commit, scope):
    prefix = canon_git_prefix(repo)
    tree_root = prefix + 'world'
    top = Path(git(repo, 'rev-parse', '--show-toplevel').decode('utf-8').strip()).resolve()
    names = git(top, 'ls-tree', '-r', '-z', '--name-only', commit, '--', tree_root).decode('utf-8').split('\0')
    stripped = [p[len(prefix):] for p in names if p.startswith(prefix)]
    return sorted(p for p in stripped if p.endswith('.md') and (p == scope or p.startswith(scope + '/')))


def batch_read(repo, commit, file_paths):
    """Read multiple canon blobs at a pinned commit in a single git cat-file --batch call."""
    if not file_paths:
        return {}
    prefix = canon_git_prefix(repo)
    payload = ''.join(f'{commit}:{prefix}{path}\n' for path in file_paths).encode('utf-8')
    p = subprocess.run(['git', '--no-pager', '-C', str(repo), 'cat-file', '--batch'],
                       input=payload, capture_output=True)
    if p.returncode:
        raise ValueError(p.stderr.decode('utf-8', 'replace').strip() or 'git cat-file failed')
    raw = p.stdout
    pos = 0
    result = {}
    for path in file_paths:
        nl = raw.find(b'\n', pos)
        if nl < 0:
            raise ValueError(f'unexpected git cat-file output for {path}')
        header = raw[pos:nl].rstrip(b'\r').decode('utf-8', 'replace')
        pos = nl + 1
        parts = header.rsplit(' ', 2)
        if len(parts) != 3 or parts[1] == 'missing':
            raise ValueError(f'missing git object: {commit}:{path}')
        size = int(parts[2])
        blob = raw[pos:pos + size]
        if len(blob) != size:
            raise ValueError(f'truncated git object for {path}')
        pos += size
        if pos < len(raw) and raw[pos:pos + 1] == b'\n':
            pos += 1
        result[path] = blob.decode('utf-8').splitlines()
    return result


def source(repo, commit, path):
    return batch_read(repo, commit, [path])[path]


def navigation(line):
    """Recognize link lists, cross-references, and 《path》 citations, not prose with inline links."""
    if '](' not in line and '《' not in line:
        return False
    rest, count = re.subn(f'{MD_LINK_RE.pattern}|{BOOK_LINK_RE.pattern}', '', line)
    if not count:
        return False
    for part in rest.split('；'):
        label = part.strip(' \t-+*·、。，,與（）()')
        if label and not re.fullmatch(r'[^。！？]{0,24}(?:見|：|:)', label):
            return False
    return True


def parse_headings(lines):
    """Return list of (start_line, end_line, level, title) ignoring fenced code blocks."""
    raw_headings = []
    in_fence = False
    for idx, line in enumerate(lines, 1):
        if FENCE_RE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        m = HEADING_RE.match(line)
        if m:
            raw_headings.append((idx, len(m.group(1)), m.group(2).strip()))
    total = len(lines)
    spans = []
    for i, (start, level, title) in enumerate(raw_headings):
        end = total
        for next_start, next_level, _ in raw_headings[i + 1:]:
            if next_level <= level:
                end = next_start - 1
                break
        spans.append((start, end, level, title))
    return spans


def _excerpt(line, pos):
    start = max(0, pos - 60)
    return ('…' if start else '') + line[start:start + 240] + ('…' if len(line) > start + 240 else '')


def matches(repo, commit, file_paths, query, *, regex=False, match_any=False):
    if regex and match_any:
        raise ValueError('choose --regex or --any, not both')
    texts = batch_read(repo, commit, file_paths)
    rx = None
    terms = []
    q = query.casefold()
    if regex:
        try:
            rx = re.compile(query, re.IGNORECASE)
        except re.error as e:
            raise ValueError(f'invalid regex: {e}') from e
    else:
        terms = q.split()

    for path in file_paths:
        p_fold = path.casefold()
        for n, line in enumerate(texts[path], 1):
            pos = -1
            if rx is not None:
                m = rx.search(line)
                if m:
                    pos = m.start()
                elif n == 1 and rx.search(path):
                    pos = 0
                else:
                    continue
            elif len(terms) <= 1:
                pos = line.casefold().find(q)
                if pos < 0 and not (n == 1 and q in p_fold):
                    continue
                if pos < 0:
                    pos = 0
            else:
                l_fold = line.casefold()
                if match_any:
                    hits = [l_fold.find(t) for t in terms if t in l_fold]
                    if hits:
                        pos = min(hits)
                    elif n == 1 and any(t in p_fold for t in terms):
                        pos = 0
                    else:
                        continue
                else:
                    if all(t in l_fold for t in terms):
                        pos = min(l_fold.find(t) for t in terms)
                    elif n == 1 and all(t in l_fold or t in p_fold for t in terms):
                        hits = [l_fold.find(t) for t in terms if t in l_fold]
                        pos = min(hits) if hits else 0
                    else:
                        continue
            yield path, n, line, _excerpt(line, pos)


def search(a, commit):
    if not a.query.strip():
        raise ValueError('query must not be empty')
    scope = scope_path(a.scope)
    file_paths = paths(a.canon, commit, scope)
    if not file_paths:
        raise ValueError('no Markdown files in scope')
    excludes = [scope_path(ex) for ex in a.exclude]
    if excludes:
        file_paths = [p for p in file_paths if not any(p == ex or p.startswith(ex + '/') for ex in excludes)]
    if not file_paths:
        print('No literal matches; not evidence that canon is unset.')
        return

    hits = matches(a.canon, commit, file_paths, a.query, regex=a.regex, match_any=a.any)
    if a.order == 'path':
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
            priority = 4
        elif re.match(r'^ {0,3}#\s', line):
            priority = 0
        elif re.match(r'^ {0,3}##\s', line):
            priority = 1
        elif re.match(r'^ {0,3}#{3,6}\s', line):
            priority = 2
        else:
            priority = 3
        files.setdefault(path, []).append((priority, n, excerpt))
    if not files:
        print('No literal matches; not evidence that canon is unset.')
        return

    ranked = []
    for path, rows in files.items():
        primary = 0 if path.endswith(('/overview.md', '/profile.md')) else 1
        for turn, (priority, n, excerpt) in enumerate(sorted(rows)):
            ranked.append((turn, priority, primary, path, n, excerpt))
    ranked.sort(key=lambda row: (row[0] > 0 and row[1] == 4, row))
    shown = ranked[:a.limit]
    for _, priority, _, path, n, excerpt in sorted(shown, key=lambda row: row[1] == 4):
        marker = '[nav] ' if priority == 4 else ''
        print(f'{path}:{n}: {marker}{excerpt}')
    if len(shown) < len(ranked):
        covered = len({row[3] for row in shown})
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
            or '..' in title or any(c in BAD_TITLE_CHARS for c in title)):
        raise ValueError('invalid story title')
    return title


def _update_story_count(lines):
    count = sum(1 for l in lines if l.lstrip().startswith('|') and '](' in l and '.md)' in l)
    for i, line in enumerate(lines):
        if STORY_COUNT_RE.search(line):
            lines[i] = STORY_COUNT_RE.sub(rf'\g<1>{count}\g<2>', line, count=1)
            break
    return lines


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
        lines = [
            '# 作品總目（新 → 舊）',
            '',
            '| 日期 | 篇名 | 時期與視角／核心發展 | 讀者評價與備註 |',
            '|---|---|---|---|',
            row,
        ]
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
        lines = _update_story_count(lines)

    new_readme = '\n'.join(lines) + '\n'
    readme.write_bytes(new_readme.encode('utf-8'))
    print(f'archived\t{dst}')
    print(f'catalog\t{readme}')


def note_story(a):
    """Update reader evaluation (and optional period/summary) in stories/README.md without a workspace."""
    if not a.library.is_dir():
        raise ValueError(f'library directory not found: {a.library}; run bootstrap.py first')
    readme = a.library / 'stories' / 'README.md'
    if not readme.is_file():
        raise ValueError(f'catalog not found: {readme}')
    target = a.title.strip()
    if not target:
        raise ValueError('title must not be empty')
    lines = readme.read_text(encoding='utf-8').replace('\r\n', '\n').replace('\r', '\n').splitlines()

    stem = target[:-3] if target.endswith('.md') else target
    matches_idx = []
    for i, line in enumerate(lines):
        if not line.lstrip().startswith('|'):
            continue
        if f']({stem}.md)' in line or f'[〈{target}〉](' in line:
            matches_idx.append(i)
    if not matches_idx:
        raise ValueError(f'story not found in stories/README.md: {target}')
    if len(matches_idx) > 1:
        raise ValueError(f'ambiguous story match in stories/README.md: {target}')

    idx = matches_idx[0]
    raw_cells = [c.strip() for c in re.split(r'(?<!\\)\|', lines[idx].strip())[1:-1]]
    if len(raw_cells) < 4:
        raise ValueError(f'malformed catalog row at line {idx + 1}')

    if a.period is not None or a.summary is not None:
        if '｜' in raw_cells[2]:
            cur_period, cur_summary = raw_cells[2].split('｜', 1)
        else:
            cur_period, cur_summary = '', raw_cells[2]
        period = clean_cell(a.period, 'period', required=True) if a.period is not None else cur_period.strip()
        summary = clean_cell(a.summary, 'summary', required=True) if a.summary is not None else cur_summary.strip()
        raw_cells[2] = f'{period}｜{summary}' if period else summary

    raw_cells[3] = clean_cell(a.note, 'note', required=True)
    lines[idx] = '| ' + ' | '.join(raw_cells[:4]) + ' |'
    readme.write_bytes(('\n'.join(lines) + '\n').encode('utf-8'))
    print(lines[idx])


def parse_examples_index(ex_dir):
    """Parse examples/README.md links and slice entries."""
    ex_readme = ex_dir / 'README.md'
    if not ex_readme.is_file():
        return None, [], []
    ex_lines = ex_readme.read_text(encoding='utf-8', errors='replace').splitlines()
    links = []
    entries = []
    current_file = None
    for idx, line in enumerate(ex_lines, 1):
        for rel_link in re.findall(r'\]\(([^)#]+\.md)(?:#[^)]*)?\)', line):
            links.append((idx, rel_link))
        hdr = re.match(r'^#{1,6}\s+.*\]\(([^)#]+\.md)\)', line)
        if hdr:
            current_file = hdr.group(1)
        m = EXAMPLE_ITEM_RE.search(line)
        if m:
            entries.append((idx, current_file, m.group(1), int(m.group(2)), int(m.group(3)), (m.group(4) or '').strip()))
    return ex_lines, links, entries


def example_cmd(a):
    """List curated example entries or print matching slice(s) by exact indexed line range."""
    ex_dir = a.library / 'examples'
    ex_lines, _, entries = parse_examples_index(ex_dir)
    if ex_lines is None:
        raise ValueError(f'examples index not found: {ex_dir / "README.md"}')
    if not a.query:
        for _, cur_file, title, start, end, desc in entries:
            print(f'{cur_file}\t{title}\tL{start}-L{end}\t{desc}')
        return

    q = a.query.casefold().strip()
    matched = []
    for item in entries:
        _, cur_file, title, start, end, desc = item
        if not cur_file:
            continue
        stem = Path(cur_file).stem
        num = title.split('｜', 1)[0]
        hay = f'{cur_file} {stem}:{num} {title} {desc}'.casefold()
        if q in hay:
            matched.append(item)
    if not matched:
        raise ValueError(f'no example matching: {a.query}')

    for idx, (_, cur_file, title, start, end, _) in enumerate(matched):
        target = (ex_dir / cur_file).resolve()
        if not target.is_file():
            raise ValueError(f'example file missing: {cur_file}')
        t_lines = target.read_text(encoding='utf-8').splitlines()
        if idx:
            print()
        print(f'==> {cur_file} | {title} (L{start}-L{end}) <==')
        for ln in range(start, min(end, len(t_lines)) + 1):
            print(f'{ln}: {t_lines[ln - 1]}')


def parse_h3_cards(directory):
    """Parse ### cards grouped by preceding ## heading across non-README markdown files."""
    if not directory.is_dir():
        raise ValueError(f'directory not found: {directory}')
    files = sorted(p for p in directory.iterdir()
                   if p.is_file() and p.suffix == '.md' and p.name != 'README.md')
    if not files:
        raise ValueError(f'no card files found in: {directory}')
    cards = []
    for p in files:
        lines = p.read_text(encoding='utf-8').splitlines()
        current_h2 = p.stem
        for start, end, level, title in parse_headings(lines):
            if level == 2:
                current_h2 = title
            elif level == 3:
                cards.append((p.name, current_h2, title, start, end, lines[start - 1:end]))
    if not cards:
        raise ValueError(f'no ### cards found in: {directory}')
    return cards


def voice_cmd(a):
    """List or read character voice sheets from library/voices/."""
    voices_dir = a.library / 'voices'
    if not voices_dir.is_dir():
        raise ValueError(f'voices directory not found or empty: {voices_dir}')
    files = sorted(p for p in voices_dir.iterdir()
                   if p.is_file() and p.suffix == '.md' and p.name != 'README.md')
    if not files:
        raise ValueError(f'voices directory not found or empty: {voices_dir}')
    entries = []
    for p in files:
        text = p.read_text(encoding='utf-8')
        lines = text.splitlines()
        entries.append((p, text, lines, _first_title(lines)))
    if not a.query:
        for p, _, lines, title in entries:
            print(f'{p.name}\t{len(lines)}L\t{title}')
        return
    q = a.query.casefold().strip()
    meta_hits = [e for e in entries
                 if q in e[0].stem.casefold() or q in e[0].name.casefold() or q in e[3].casefold()]
    matched = meta_hits or [e for e in entries if q in e[1].casefold()]
    if not matched:
        raise ValueError(f'no voice sheet matching: {a.query}')
    for idx, (p, text, _, _) in enumerate(matched):
        if idx:
            print()
        print(f'==> voices/{p.name} <==')
        print(text.rstrip('\n'))


def contrast_cmd(a):
    """List or display contrastive taste cards from library/contrasts/."""
    cards = parse_h3_cards(a.library / 'contrasts')
    if not a.query:
        for fname, category, title, start, end, _ in cards:
            print(f'{fname}\t{category}\t{title}\tL{start}-L{end}')
        return
    q = a.query.casefold().strip()
    matched = [c for c in cards
               if q in f'{c[0]} {c[1]} {c[2]}\n' .casefold() or q in '\n'.join(c[5]).casefold()]
    if not matched:
        raise ValueError(f'no contrast card matching: {a.query}')
    for idx, (fname, _, title, _, _, body_lines) in enumerate(matched):
        if idx:
            print()
        print(f'==> contrasts/{fname} | {title} <==')
        content = body_lines[1:] if body_lines and body_lines[0].startswith('### ') else body_lines
        while content and not content[0].strip():
            content = content[1:]
        while content and not content[-1].strip():
            content = content[:-1]
        for line in content:
            print(line)


def spark_cmd(a):
    """Draw diverse storylet cards across distinct categories plus an optional echo line."""
    cards = parse_h3_cards(a.library / 'storylets')
    rng = random.Random(a.seed) if a.seed is not None else random.Random()
    by_cat = {}
    for card in cards:
        by_cat.setdefault(card[1], []).append(card)
    categories = list(by_cat.keys())
    rng.shuffle(categories)
    picked = []
    picked_keys = set()
    for cat in categories:
        if len(picked) >= a.count:
            break
        choice = rng.choice(by_cat[cat])
        picked.append(choice)
        picked_keys.add((choice[0], choice[3]))
    if len(picked) < a.count:
        remaining = [c for c in cards if (c[0], c[3]) not in picked_keys]
        rng.shuffle(remaining)
        picked.extend(remaining[:a.count - len(picked)])
    for idx, (_, category, title, _, _, body_lines) in enumerate(picked):
        if idx:
            print()
        print(f'==> [{category}] {title} <==')
        content = body_lines[1:] if body_lines and body_lines[0].startswith('### ') else body_lines
        while content and not content[0].strip():
            content = content[1:]
        while content and not content[-1].strip():
            content = content[:-1]
        for line in content:
            print(line)
    if not a.no_echo:
        echoes_path = a.library / 'echoes.md'
        if echoes_path.is_file():
            bullets = []
            for line in echoes_path.read_text(encoding='utf-8').splitlines():
                m = BULLET_RE.match(line)
                if m and m.group(1).strip():
                    bullets.append(m.group(1).strip())
            if bullets:
                if picked:
                    print()
                print('==> [echo] library/echoes.md <==')
                print(rng.choice(bullets))


def _strip_blockquote_meta(text):
    """Strip leading # title and leading > archive metadata lines from a manuscript."""
    lines = text.replace('\r\n', '\n').replace('\r', '\n').splitlines()
    idx = 0
    while idx < len(lines) and not lines[idx].strip():
        idx += 1
    if idx < len(lines) and HEADING_RE.match(lines[idx]) and lines[idx].lstrip().startswith('# '):
        idx += 1
    while idx < len(lines):
        s = lines[idx].strip()
        if not s or s.startswith('>'):
            idx += 1
            continue
        break
    return '\n'.join(lines[idx:])


def _count_inline_bracket_tags(prose):
    count = 0
    for line in prose.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        is_full_double_dialogue = (
            stripped.startswith('『') and stripped.endswith('』') and stripped.count('『') == 1
        )
        if not is_full_double_dialogue:
            count += len(INLINE_DOUBLE_BRACKET_RE.findall(line))
        for m in INLINE_SINGLE_BRACKET_RE.finditer(line):
            left = line[m.start() - 1] if m.start() > 0 else ' '
            right = line[m.end()] if m.end() < len(line) else ' '
            if left not in INLINE_TAG_LEFT_BLOCK and right not in INLINE_TAG_RIGHT_BLOCK:
                count += 1
    return count


def _count_cjk_ngrams(prose):
    counts = Counter()
    for run in CJK_RUN_RE.findall(prose):
        rlen = len(run)
        for n in (2, 3, 4):
            if rlen < n:
                continue
            for i in range(rlen - n + 1):
                gram = run[i:i + n]
                if gram in TELEMETRY_STOPWORDS:
                    continue
                if gram[0] in NGRAM_EDGE_PARTICLES or gram[-1] in NGRAM_EDGE_PARTICLES:
                    continue
                if any(ch in NGRAM_INNER_PARTICLES for ch in gram):
                    continue
                counts[gram] += 1
    return counts


def _maximal_repeated_ngrams(counts, *, min_count=3, limit=12):
    candidates = [(g, c) for g, c in counts.items() if c >= min_count]
    candidates.sort(key=lambda item: (-len(item[0]), -item[1], item[0]))
    kept = []
    for gram, cnt in candidates:
        subsumed = False
        for kg, kc in kept:
            if gram in kg and cnt <= kc + 1:
                subsumed = True
                break
        if not subsumed:
            kept.append((gram, cnt))
    kept.sort(key=lambda item: (-item[1], -len(item[0]), item[0]))
    return kept[:limit]


def _measure_prose(text):
    prose = _strip_blockquote_meta(text)
    cjk_chars = len(CJK_CHAR_RE.findall(prose))
    inline_tags = _count_inline_bracket_tags(prose)
    hud_numbers = len(HUD_NUMBER_RE.findall(prose))
    denom = max(cjk_chars, 1)
    return {
        'prose': prose,
        'cjk_chars': cjk_chars,
        'inline_tags': inline_tags,
        'tags_per_1k': inline_tags / denom * 1000.0,
        'hud_numbers': hud_numbers,
        'hud_per_1k': hud_numbers / denom * 1000.0,
    }


def _commended_story_files(stories_dir):
    readme = stories_dir / 'README.md'
    if not readme.is_file():
        return set()
    commended = set()
    markers = ('S 級', 'S級', '高度認可', 'A 級', 'A級')
    for line in readme.read_text(encoding='utf-8', errors='replace').splitlines():
        if not line.lstrip().startswith('|'):
            continue
        if any(m in line for m in markers):
            for fname in re.findall(r'\]\(([^)#]+\.md)\)', line):
                commended.add(fname)
    return commended


def telemetry_cmd(a):
    """Print informational style/density telemetry for a workspace manuscript."""
    root = within(a.workspace, slug(a.name))
    if not (root / '.canon-ref').is_file():
        raise ValueError('not an initialized story')
    if Path(a.source).is_absolute() or '..' in Path(a.source).parts or a.source == '.canon-ref':
        raise ValueError('use relative manuscript paths, not metadata')
    src = within(root, a.source)
    if src.suffix != '.md' or not src.is_file():
        raise ValueError('telemetry requires an existing Markdown source file')

    draft_text = src.read_text(encoding='utf-8-sig')
    m = _measure_prose(draft_text)
    ngram_counts = _count_cjk_ngrams(m['prose'])
    repeated = _maximal_repeated_ngrams(ngram_counts, min_count=3, limit=12)

    print(f'Telemetry: {a.name}/{a.source} (informational, non-blocking)')
    print(f'CJK chars: {m["cjk_chars"]}')
    print(f'Inline bracket tags: {m["inline_tags"]} ({m["tags_per_1k"]:.2f}/1k)')
    print(f'HUD/precision numbers: {m["hud_numbers"]} ({m["hud_per_1k"]:.2f}/1k)')

    stories_dir = a.library / 'stories'
    if stories_dir.is_dir():
        story_files = sorted(p for p in stories_dir.iterdir()
                             if p.is_file() and p.suffix == '.md' and p.name != 'README.md')
        if story_files:
            all_tags, all_hud = [], []
            top_tags, top_hud = [], []
            story_proses = []
            commended = _commended_story_files(stories_dir)
            for sf in story_files:
                sm = _measure_prose(sf.read_text(encoding='utf-8', errors='replace'))
                all_tags.append(sm['tags_per_1k'])
                all_hud.append(sm['hud_per_1k'])
                story_proses.append(sm['prose'])
                if sf.name in commended:
                    top_tags.append(sm['tags_per_1k'])
                    top_hud.append(sm['hud_per_1k'])
            print(
                f'Corpus median (n={len(story_files)}): '
                f'tags {statistics.median(all_tags):.2f}/1k | '
                f'hud {statistics.median(all_hud):.2f}/1k'
            )
            if top_tags:
                print(
                    f'Commended median (n={len(top_tags)}): '
                    f'tags {statistics.median(top_tags):.2f}/1k | '
                    f'hud {statistics.median(top_hud):.2f}/1k'
                )
            draft_pool = _maximal_repeated_ngrams(ngram_counts, min_count=2, limit=40)
            total_s = len(story_proses)
            saturated = []
            for gram, d_cnt in draft_pool:
                df = sum(1 for sp in story_proses if gram in sp)
                ratio = df / total_s
                if ratio >= 0.35:
                    saturated.append((gram, d_cnt, df, total_s, ratio))
            saturated.sort(key=lambda x: (-x[4], -x[1], -len(x[0]), x[0]))
            saturated = saturated[:8]
            if saturated:
                print('Cross-story saturated motifs (>=2 in draft, >=35% of corpus):')
                parts = [f'{g} ({dc}x; {df}/{ts})' for g, dc, df, ts, _ in saturated]
                print('  ' + ', '.join(parts))

    if repeated:
        print('Local repeated motifs (>=3 in draft):')
        print('  ' + ', '.join(f'{g} ({c}x)' for g, c in repeated))
    return 0


def check_library(a):
    """Validate encoding, story catalog sync, taste length, and example index/line ranges."""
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
    ex_lines, ex_links, ex_entries = parse_examples_index(ex_dir)
    if ex_lines is not None:
        linked_example_files = set()
        for idx, rel_link in ex_links:
            target = (ex_dir / rel_link).resolve()
            if not target.is_relative_to(lib_root) or not target.is_file():
                errors.append(f'examples/README.md:{idx}: broken link {rel_link}')
            elif target.parent == ex_dir.resolve():
                linked_example_files.add(target.name)

        actual_ex_files = {p.name for p in ex_dir.iterdir()
                           if p.is_file() and p.suffix == '.md' and p.name != 'README.md'}
        for orphan in sorted(actual_ex_files - linked_example_files):
            errors.append(f'examples/{orphan}: unlinked from examples/README.md')

        indexed_by_file = {}
        for idx, current_file, title, start, end, _ in ex_entries:
            if not current_file:
                errors.append(f'examples/README.md:{idx}: missing section file for {title}')
                continue
            target = (ex_dir / current_file).resolve()
            if not target.is_file():
                continue
            indexed_by_file.setdefault(target.name, set()).add(title)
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

        for fname in sorted(linked_example_files):
            t_lines = (ex_dir / fname).read_text(encoding='utf-8', errors='replace').splitlines()
            indexed_titles = indexed_by_file.get(fname, set())
            for lno, ltext in enumerate(t_lines, 1):
                if ltext.startswith('### '):
                    sec_title = ltext[4:].strip()
                    if sec_title not in indexed_titles:
                        errors.append(f'examples/{fname}:{lno}: unindexed section "{sec_title}"')

    echoes = a.library / 'echoes.md'
    if echoes.is_file():
        count = len(echoes.read_text(encoding='utf-8', errors='replace').splitlines())
        if count > 50:
            errors.append(f'echoes.md exceeds 50 lines ({count})')

    voices_dir = a.library / 'voices'
    if voices_dir.is_dir():
        for vp in sorted(p for p in voices_dir.iterdir()
                         if p.is_file() and p.suffix == '.md' and p.name != 'README.md'):
            count = len(vp.read_text(encoding='utf-8', errors='replace').splitlines())
            if count > 80:
                errors.append(f'voices/{vp.name} exceeds 80 lines ({count})')

    for card_dir_name in ('contrasts', 'storylets'):
        card_dir = a.library / card_dir_name
        if card_dir.is_dir():
            for cp in sorted(p for p in card_dir.iterdir()
                             if p.is_file() and p.suffix == '.md' and p.name != 'README.md'):
                c_lines = cp.read_text(encoding='utf-8', errors='replace').splitlines()
                has_h3 = any(level == 3 for _, _, level, _ in parse_headings(c_lines))
                if not has_h3:
                    errors.append(f'{card_dir_name}/{cp.name}: expected at least one ### card')

    if errors:
        for err in errors:
            print(f'error: {err}', file=sys.stderr)
        return 1
    print(f'OK: {len(md_files)} markdown files checked')
    return 0


def repo_status(path, *, fetch=False):
    """Return (head, sync, tree) for a repo directory without mutating worktree."""
    if not path.exists():
        return ('-', 'missing', 'missing')
    probe = subprocess.run(['git', '--no-pager', '-C', str(path), 'rev-parse', '--is-inside-work-tree'],
                           capture_output=True)
    if probe.returncode or probe.stdout.decode('utf-8', 'replace').strip() != 'true':
        return ('-', 'local-only', 'local')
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


def _first_title(lines):
    for l in lines:
        m = HEADING_RE.match(l)
        if m and len(m.group(1)) == 1:
            return m.group(2).strip()
    for l in lines:
        s = l.strip()
        if s:
            return s[:60] + ('…' if len(s) > 60 else '')
    return ''


def canon_tree(a, commit):
    scope = scope_path(a.scope)
    all_files = paths(a.canon, commit, scope)
    entries = set()
    for p in all_files:
        if p == scope:
            entries.add(p)
            continue
        rest = p[len(scope) + 1:].split('/')
        for d in range(1, min(len(rest), a.depth) + 1):
            entries.add(scope + '/' + '/'.join(rest[:d]) + ('/' if d < len(rest) else ''))
    if not entries:
        raise ValueError('no Markdown files in scope')
    shown = sorted(entries)[:a.limit]
    if not a.meta:
        for p in shown:
            print(p)
    else:
        md_shown = [p for p in shown if not p.endswith('/')]
        texts = batch_read(a.canon, commit, md_shown)
        for p in shown:
            if p.endswith('/'):
                cnt = sum(1 for fp in all_files if fp.startswith(p))
                print(f'{p}\t{cnt} files')
            else:
                lines = texts[p]
                print(f'{p}\t{len(lines)}L\t{_first_title(lines)}')
    if len(entries) > a.limit:
        print(f'... {len(entries) - a.limit} more; narrow scope or increase --limit')


def canon_outline(a, commit):
    world_files = set(paths(a.canon, commit, 'world'))
    req_paths = []
    for raw in a.paths:
        p = scope_path(raw)
        if p not in world_files:
            raise ValueError(f'not a canon Markdown file: {raw}')
        req_paths.append(p)
    texts = batch_read(a.canon, commit, req_paths)
    for idx, p in enumerate(req_paths):
        if idx:
            print()
        lines = texts[p]
        print(f'{p} ({len(lines)} lines)')
        spans = parse_headings(lines)
        if not spans:
            print('  (no headings)')
            continue
        for start, end, level, title in spans:
            print(f'  L{start}-L{end}: {"#" * level} {title}')


def _prose_filter_mask(lines):
    """Return boolean list marking lines to keep in --view prose (True=keep, False=omit)."""
    n = len(lines)
    keep = [True] * n

    # 1. Explicit <!-- spec-only --> ... <!-- /spec-only --> blocks
    in_spec_only = False
    for idx, line in enumerate(lines):
        if SPEC_ONLY_START_RE.match(line):
            in_spec_only = True
            keep[idx] = False
            continue
        if in_spec_only:
            keep[idx] = False
            if SPEC_ONLY_END_RE.match(line):
                in_spec_only = False

    # 2. Markdown table blocks
    i = 0
    while i < n - 1:
        if lines[i].lstrip().startswith('|') and TABLE_SEP_RE.match(lines[i + 1].strip()):
            keep[i] = False
            keep[i + 1] = False
            j = i + 2
            while j < n and lines[j].lstrip().startswith('|'):
                keep[j] = False
                j += 1
            i = j
        else:
            i += 1

    # 3. Terse spec-checklist bursts: short intro ending in ：/: + >=4 terse non-dialogue bullets
    i = 0
    while i < n:
        stripped = lines[i].strip()
        if (stripped and not HEADING_RE.match(lines[i]) and not BULLET_RE.match(lines[i])
                and len(stripped) <= 30 and stripped.endswith(('：', ':'))):
            j = i + 1
            blank_idx = None
            if j < n and not lines[j].strip():
                blank_idx = j
                j += 1
            k = j
            all_terse = True
            while k < n:
                bm = BULLET_RE.match(lines[k])
                if not bm:
                    break
                body = bm.group(1).strip()
                if len(body) > 26 or any(ch in DIALOGUE_QUOTE_CHARS for ch in body):
                    all_terse = False
                k += 1
            bullet_count = k - j
            if bullet_count >= 4 and all_terse:
                keep[i] = False
                if blank_idx is not None:
                    keep[blank_idx] = False
                for idx in range(j, k):
                    keep[idx] = False
                i = k
                continue
        i += 1

    return keep


def _print_lines_range(lines, start, end, keep=None):
    if keep is None:
        for i in range(start, end + 1):
            print(f'{i}: {lines[i - 1]}')
        return
    i = start
    while i <= end:
        if keep[i - 1]:
            print(f'{i}: {lines[i - 1]}')
            i += 1
            continue
        run_start = i
        while i <= end and not keep[i - 1]:
            i += 1
        run_end = i - 1
        if any(lines[idx - 1].strip() for idx in range(run_start, run_end + 1)):
            count = run_end - run_start + 1
            print(f'... [L{run_start}-L{run_end}: omitted {count} spec lines in --view prose; use --view spec to inspect]')
        else:
            for idx in range(run_start, run_end + 1):
                print(f'{idx}: {lines[idx - 1]}')


def canon_read(a, commit):
    world_files = set(paths(a.canon, commit, 'world'))
    req_paths = []
    for raw in a.paths:
        p = scope_path(raw)
        if p not in world_files:
            raise ValueError(f'not a canon Markdown file: {raw}')
        req_paths.append(p)
    texts = batch_read(a.canon, commit, req_paths)
    multi = len(req_paths) > 1
    for idx, p in enumerate(req_paths):
        lines = texts[p]
        keep = _prose_filter_mask(lines) if a.view == 'prose' else None
        if multi:
            if idx:
                print()
            print(f'==> {p} <==')
        if a.section:
            q = a.section.casefold()
            spans = parse_headings(lines)
            matched = []
            covered_until = 0
            for start, end, level, title in spans:
                if start <= covered_until:
                    continue
                if q in f'{"#" * level} {title}'.casefold():
                    matched.append((start, end))
                    covered_until = end
            if not matched:
                raise ValueError(f'section not found in {p}: {a.section}')
            for s_idx, (start, end) in enumerate(matched):
                if s_idx:
                    print('---')
                _print_lines_range(lines, start, end, keep)
        else:
            if a.start > len(lines):
                raise ValueError('start exceeds file length')
            limit = 100 if a.lines is None else a.lines
            end = min(len(lines), a.start - 1 + limit)
            if a.lines is None and 0 < len(lines) - end <= 15:
                end = len(lines)
            _print_lines_range(lines, a.start, end, keep)
            if end < len(lines):
                print(f'... {len(lines) - end} more; use --start {end + 1}')


def main(argv=None):
    common_sub = argparse.ArgumentParser(add_help=False)
    common_sub.add_argument('--canon', type=Path, default=argparse.SUPPRESS)
    common_sub.add_argument('--workspace', type=Path, default=argparse.SUPPRESS)
    common_sub.add_argument('--library', type=Path, default=argparse.SUPPRESS)
    common_sub.add_argument('--ref', default=argparse.SUPPRESS)
    common_sub.add_argument('--story', default=argparse.SUPPRESS)

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--canon', default=default_root('WH_CANON', 'canon'), type=Path)
    parser.add_argument('--workspace', default=default_root('WH_WORKSPACE', 'workspace'), type=Path)
    parser.add_argument('--library', default=default_root('WH_LIBRARY', 'library'), type=Path)
    parser.add_argument('--ref', help='Git commit, branch or tag (default HEAD; story pin if selected)')
    parser.add_argument('--story', help='use this workspace story’s pinned canon commit')
    groups = parser.add_subparsers(dest='group', required=True)

    c = groups.add_parser('canon', parents=[common_sub])
    commands = c.add_subparsers(dest='cmd', required=True)
    t = commands.add_parser('tree', parents=[common_sub])
    t.add_argument('scope', nargs='?', default='world')
    t.add_argument('--depth', type=positive, default=2)
    t.add_argument('--limit', type=positive, default=80)
    t.add_argument('--meta', action='store_true', help='show line counts and H1 titles')

    s = commands.add_parser('search', parents=[common_sub])
    s.add_argument('query')
    s.add_argument('--scope', default='world')
    s.add_argument('--exclude', action='append', default=[], help='exclude canon subpath (repeatable)')
    s.add_argument('--limit', type=positive, default=20)
    s.add_argument('--order', choices=('files', 'path'), default='files',
                   help='cover files first, or use original path and line order')
    s.add_argument('--regex', '-E', action='store_true', help='treat query as regular expression')
    s.add_argument('--any', action='store_true', help='match any whitespace-separated term (OR)')

    o = commands.add_parser('outline', parents=[common_sub])
    o.add_argument('paths', nargs='+')

    r = commands.add_parser('read', parents=[common_sub])
    r.add_argument('paths', nargs='+')
    r.add_argument('--start', type=positive, default=1)
    r.add_argument('--lines', type=positive, default=None)
    r.add_argument('--section', help='read section(s) matching heading substring')
    r.add_argument('--view', choices=('spec', 'prose'), default='spec',
                   help='spec: raw canon (default); prose: omit spec tables and terse checklist bursts')

    w = groups.add_parser('workspace', parents=[common_sub])
    actions = w.add_subparsers(dest='cmd', required=True)
    n = actions.add_parser('new', parents=[common_sub]); n.add_argument('name')
    actions.add_parser('list', parents=[common_sub])
    z = actions.add_parser('snapshot', parents=[common_sub])
    z.add_argument('name'); z.add_argument('source'); z.add_argument('destination')
    cl = actions.add_parser('clean', parents=[common_sub]); cl.add_argument('name')
    tm = actions.add_parser('telemetry', parents=[common_sub])
    tm.add_argument('name'); tm.add_argument('source')

    l = groups.add_parser('library', parents=[common_sub])
    l_actions = l.add_subparsers(dest='cmd', required=True)
    ar = l_actions.add_parser('archive', parents=[common_sub])
    ar.add_argument('name'); ar.add_argument('source'); ar.add_argument('title')
    ar.add_argument('--period', required=True); ar.add_argument('--summary', required=True)
    ar.add_argument('--note', default='待讀'); ar.add_argument('--date'); ar.add_argument('--overwrite', action='store_true')
    nt = l_actions.add_parser('note', parents=[common_sub])
    nt.add_argument('title'); nt.add_argument('--note', required=True)
    nt.add_argument('--period'); nt.add_argument('--summary')
    ex = l_actions.add_parser('example', parents=[common_sub])
    ex.add_argument('query', nargs='?', default='')
    vc = l_actions.add_parser('voice', parents=[common_sub])
    vc.add_argument('query', nargs='?', default='')
    ct = l_actions.add_parser('contrast', parents=[common_sub])
    ct.add_argument('query', nargs='?', default='')
    sp = l_actions.add_parser('spark', parents=[common_sub])
    sp.add_argument('--count', type=positive, default=3)
    sp.add_argument('--seed', default=None, help='optional seed for deterministic draw')
    sp.add_argument('--no-echo', action='store_true', help='omit street echo bonus line')
    l_actions.add_parser('check', parents=[common_sub])

    st = groups.add_parser('status', parents=[common_sub])
    st.add_argument('--fetch', action='store_true')

    a = parser.parse_args(argv)
    try:
        if a.group == 'status':
            return status_cmd(a)
        if a.group == 'library':
            if a.cmd == 'archive':
                archive_story(a)
                return 0
            if a.cmd == 'note':
                note_story(a)
                return 0
            if a.cmd == 'example':
                example_cmd(a)
                return 0
            if a.cmd == 'voice':
                voice_cmd(a)
                return 0
            if a.cmd == 'contrast':
                contrast_cmd(a)
                return 0
            if a.cmd == 'spark':
                spark_cmd(a)
                return 0
            return check_library(a)
        if a.group == 'workspace':
            if a.cmd == 'list':
                if a.workspace.exists():
                    for p in sorted(a.workspace.iterdir()):
                        if p.is_dir() and not p.is_symlink() and (p / '.canon-ref').is_file():
                            print(p.name, (p / '.canon-ref').read_text(encoding='utf-8').strip(), sep='\t')
                return 0
            if a.cmd == 'telemetry':
                return telemetry_cmd(a)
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
            canon_tree(a, commit)
        elif a.cmd == 'search':
            search(a, commit)
        elif a.cmd == 'outline':
            canon_outline(a, commit)
        else:
            canon_read(a, commit)
        return 0
    except (OSError, ValueError, UnicodeError) as e:
        print(f'error: {e}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
