import contextlib
import io
from pathlib import Path
import subprocess
import tempfile
import unittest
from harness import main


class HarnessTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name) / 'canon'
        self.repo.mkdir()
        self.work = Path(self.tmp.name) / 'work'
        self.lib = Path(self.tmp.name) / 'library'
        self.git('init', '-q')
        self.git('config', 'user.email', 'test@example.invalid')
        self.git('config', 'user.name', 'Test')
        self.file = self.repo / 'world/characters/yukina/personality.md'
        self.file.parent.mkdir(parents=True)
        self.file.write_text('# 雪奈\n愛吃布丁\n冷靜\n', encoding='utf-8')
        self.git('add', '.')
        self.git('commit', '-qm', 'fixture')

    def git(self, *args):
        return subprocess.check_output(['git', '-C', str(self.repo), *args], stderr=subprocess.PIPE)

    def call(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = main(['--canon', str(self.repo), '--workspace', str(self.work),
                       '--library', str(self.lib), *args])
        return rc, out.getvalue(), err.getvalue()

    def test_tree(self):
        rc, out, _ = self.call('canon', 'tree', 'characters', '--depth', '1')
        self.assertEqual(rc, 0)
        self.assertIn('world/characters/yukina/', out)
        self.assertNotIn('personality.md', out)

    def test_search(self):
        rc, out, _ = self.call('canon', 'search', '布丁')
        self.assertEqual(rc, 0)
        self.assertIn('personality.md:2: 愛吃布丁', out)
        self.assertIn('not evidence', self.call('canon', 'search', '不存在')[1])

    def add_search_files(self, files):
        for name, text in files.items():
            (self.file.parent / name).write_text(text, encoding='utf-8')
        self.git('add', '.')
        self.git('commit', '-qm', 'search fixtures')

    def test_search_covers_files_before_repeats(self):
        self.add_search_files({'a.md': '布丁\n' * 25, 'z.md': '布丁\n## 布丁\n'})
        rc, out, _ = self.call('canon', 'search', '布丁', '--limit', '3')
        self.assertEqual(rc, 0)
        self.assertIn('z.md:2: ## 布丁', out.splitlines()[0])
        self.assertIn('a.md:1: 布丁', out)
        self.assertIn('personality.md:2: 愛吃布丁', out)
        self.assertIn('25 more matches; 3/3 files shown', out)
        self.assertIn('--limit 28', out)
        self.assertIn('1/3 files shown', self.call('canon', 'search', '布丁', '--limit', '1')[1])
        full = self.call('canon', 'search', '布丁', '--limit', '28')[1].splitlines()
        self.assertEqual(len(full), 28)
        self.assertEqual(len(set(full)), 28)
        self.assertIn('world/characters/yukina/z.md:1: 布丁', full)

    def test_search_navigation_only_and_mixed(self):
        self.add_search_files({
            'a.md': '另見 [半同居](../home.md#house)。\n- 生活：[布丁](food.md) · [茶](tea.md)\n',
            'b.md': '舊傷見 [疤痕](body.md)；修復見 [恢復](body.md#care)。\n'
                    '雪奈把[布丁](food.md)吃完了。\n',
            'c.md': '見 [布丁](food.md)。\n布丁是甜點。\n',
        })
        out = self.call('canon', 'search', '半同居')[1]
        self.assertIn('a.md:1: [nav] 另見', out)
        self.assertIn('b.md:1: [nav]', self.call('canon', 'search', '修復')[1])
        out = self.call('canon', 'search', '布丁', '--limit', '4')[1].splitlines()
        self.assertIn('b.md:2: 雪奈把', out[0])
        self.assertIn('c.md:2: 布丁是甜點', out[1])
        self.assertIn('a.md:2: [nav]', out[3])
        self.assertIn('1 more match;', out[4])

    def test_repeat_navigation_does_not_displace_content(self):
        self.add_search_files({'a.md': '[布丁](one.md)\n[布丁](two.md)\n',
                               'b.md': '布丁一\n布丁二\n布丁三\n'})
        out = self.call('canon', 'search', '布丁', '--limit', '5')[1]
        self.assertIn('b.md:3: 布丁三', out)
        self.assertIn('a.md:1: [nav]', out)
        self.assertNotIn('a.md:2:', out)

    def test_search_scope_and_pin(self):
        pin = self.git('rev-parse', 'HEAD').decode().strip()
        self.add_search_files({'a.md': '布丁\n'})
        self.assertNotIn('a.md:', self.call('--ref', pin, 'canon', 'search', '布丁')[1])
        for scope in ('characters/yukina/a.md', 'world/characters/yukina/a.md'):
            self.assertEqual(self.call('canon', 'search', '布丁', '--scope', scope)[1],
                             'world/characters/yukina/a.md:1: 布丁\n')
        self.assertEqual(self.call('canon', 'search', '布丁', '--scope', '../world')[0], 1)
        self.assertIn('personality.md:1: # 雪奈', self.call('canon', 'search', 'PERSONALITY')[1])

    def test_search_legacy_order_and_complete_set(self):
        self.add_search_files({'a.md': '[布丁](food.md)\n布丁\n# 布丁\n'})
        args = ('canon', 'search', '布丁')
        old = self.call(*args, '--order', 'path', '--limit', '2')[1]
        self.assertEqual(old, 'world/characters/yukina/a.md:1: [布丁](food.md)\n'
                              'world/characters/yukina/a.md:2: 布丁\n'
                              '... more matches; narrow --scope or increase --limit\n')
        full = self.call(*args, '--order', 'path')[1].splitlines()
        new = self.call(*args)[1].replace(': [nav] ', ': ').splitlines()
        self.assertCountEqual(new, full)

    def test_read(self):
        rc, out, _ = self.call('canon', 'read', 'characters/yukina/personality.md', '--start', '2', '--lines', '1')
        self.assertEqual(rc, 0)
        self.assertIn('2: 愛吃布丁', out)
        self.assertIn('--start 3', out)
        self.assertEqual(self.call('canon', 'read', '../secret')[0], 1)

    def test_pin_and_snapshot(self):
        self.assertEqual(self.call('workspace', 'new', 'story')[0], 0)
        self.assertEqual(self.call('workspace', 'new', 'story')[0], 1)
        self.file.write_text('# 改版\n', encoding='utf-8')
        self.git('commit', '-qam', 'changed')
        self.assertIn('布丁', self.call('--story', 'story', 'canon', 'read', 'characters/yukina/personality.md')[1])
        self.assertNotIn('布丁', self.call('canon', 'read', 'characters/yukina/personality.md')[1])
        draft = self.work / 'story/draft.md'
        draft.write_text('正文', encoding='utf-8')
        self.assertEqual(self.call('workspace', 'snapshot', 'story', 'draft.md', 'v1.md')[0], 0)
        self.assertEqual((draft.parent / 'v1.md').read_text(encoding='utf-8'), '正文')
        self.assertEqual(self.call('workspace', 'snapshot', 'story', 'draft.md', 'v1.md')[0], 1)
        self.assertEqual(self.call('workspace', 'snapshot', 'story', 'draft.md', '../escape.md')[0], 1)
        self.assertIn('story', self.call('workspace', 'list')[1])

    def test_invalid_ref(self):
        self.assertEqual(self.call('--ref', 'no-such-ref', 'canon', 'tree')[0], 1)

    def test_workspace_clean(self):
        self.assertEqual(self.call('workspace', 'new', 'story')[0], 0)
        (self.work / 'story/draft.md').write_text('x', encoding='utf-8')
        self.assertEqual(self.call('workspace', 'clean', 'story')[0], 0)
        self.assertFalse((self.work / 'story').exists())
        self.assertEqual(self.call('workspace', 'clean', 'story')[0], 1)
        self.assertEqual(self.call('workspace', 'clean', '../work')[0], 1)

    def test_library_archive(self):
        self.assertEqual(self.call('workspace', 'new', 'story')[0], 0)
        draft = self.work / 'story/draft.md'
        draft.write_bytes('\ufeff# 第一篇\r\n正文第一行\r\n第二行'.encode('utf-8'))
        self.assertEqual(self.call('library', 'archive', 'story', 'draft.md', '第一篇',
                                   '--period', '18歲', '--summary', 'A|B', '--note', '好讀',
                                   '--date', '2026-12-15')[0], 1)
        self.lib.mkdir()
        rc, out, _ = self.call('library', 'archive', 'story', 'draft.md', '第一篇',
                               '--period', '18歲', '--summary', 'A|B', '--note', '好讀',
                               '--date', '2026-12-15')
        self.assertEqual(rc, 0)
        self.assertIn('archived\t', out)
        saved = (self.lib / 'stories/第一篇.md').read_bytes()
        self.assertFalse(saved.startswith(b'\xef\xbb\xbf'))
        self.assertNotIn(b'\r', saved)
        self.assertTrue(saved.endswith(b'\n'))
        catalog = (self.lib / 'stories/README.md').read_text(encoding='utf-8')
        self.assertIn(r'| 2026-12-15 | [〈第一篇〉](第一篇.md) | 18歲｜A\|B | 好讀 |', catalog)

        self.assertEqual(self.call('library', 'archive', 'story', 'draft.md', '第一篇',
                                   '--period', '18歲', '--summary', 'X')[0], 1)
        self.assertEqual(self.call('library', 'archive', 'story', 'draft.md', '第一篇',
                                   '--period', '18歲', '--summary', '更新', '--note', 'S級',
                                   '--date', '2026-12-15', '--overwrite')[0], 0)
        catalog2 = (self.lib / 'stories/README.md').read_text(encoding='utf-8')
        self.assertEqual(catalog2.count('](第一篇.md)'), 1)
        self.assertIn('| S級 |', catalog2)

        self.assertEqual(self.call('library', 'archive', 'story', 'draft.md', '第二篇',
                                   '--period', '18歲', '--summary', '新作', '--date', '2026-12-16')[0], 0)
        catalog3 = (self.lib / 'stories/README.md').read_text(encoding='utf-8')
        self.assertLess(catalog3.index('第二篇.md'), catalog3.index('第一篇.md'))
        for bad in ('README', 'a.md', 'a/b', 'a|b'):
            self.assertEqual(self.call('library', 'archive', 'story', 'draft.md', bad,
                                       '--period', '18歲', '--summary', 'bad')[0], 1)

    def test_library_check(self):
        (self.lib / 'stories').mkdir(parents=True)
        (self.lib / 'examples').mkdir(parents=True)
        (self.lib / 'taste.md').write_text('# Taste\n- 喜歡節奏\n', encoding='utf-8', newline='\n')
        (self.lib / 'stories/a.md').write_text('# A\n正文\n', encoding='utf-8', newline='\n')
        (self.lib / 'stories/README.md').write_text(
            '| 日期 | 篇名 | 時期 | 備註 |\n|---|---|---|---|\n| 2026-12-15 | [〈A〉](a.md) | 18歲 | 好 |\n',
            encoding='utf-8', newline='\n',
        )
        (self.lib / 'examples/combat.md').write_text(
            '# 戰鬥\n\n### 01｜示範\n\n正文\n\n> **選評**｜好。\n',
            encoding='utf-8', newline='\n',
        )
        (self.lib / 'examples/README.md').write_text(
            '# 導覽\n\n### 戰鬥｜[combat.md](combat.md)\n- `01｜示範`（`L3–L7`）：描述\n',
            encoding='utf-8', newline='\n',
        )
        self.assertEqual(self.call('library', 'check')[0], 0)

        (self.lib / 'stories/b.md').write_text('# B\n', encoding='utf-8', newline='\n')
        self.assertEqual(self.call('library', 'check')[0], 1)
        (self.lib / 'stories/b.md').unlink()

        (self.lib / 'taste.md').write_text('x\n' * 51, encoding='utf-8', newline='\n')
        self.assertEqual(self.call('library', 'check')[0], 1)
        (self.lib / 'taste.md').write_text('# Taste\n', encoding='utf-8', newline='\n')

        (self.lib / 'taste.md').write_bytes(b'# Taste\r\n')
        self.assertEqual(self.call('library', 'check')[0], 1)
        (self.lib / 'taste.md').write_bytes(b'# Taste\n')

        (self.lib / 'examples/README.md').write_text(
            '# 導覽\n\n### 戰鬥｜[combat.md](combat.md)\n- `01｜示範`（`L3–L5`）：少截了\n',
            encoding='utf-8', newline='\n',
        )
        self.assertEqual(self.call('library', 'check')[0], 1)

    def test_status_sync(self):
        canon_wc = Path(self.tmp.name) / 'canon_wc'
        lib_src = Path(self.tmp.name) / 'lib_src'
        lib_wc = Path(self.tmp.name) / 'lib_wc'
        lib_src.mkdir()
        subprocess.check_call(['git', '-C', str(lib_src), 'init', '-q'])
        subprocess.check_call(['git', '-C', str(lib_src), 'config', 'user.email', 't@e.invalid'])
        subprocess.check_call(['git', '-C', str(lib_src), 'config', 'user.name', 'T'])
        (lib_src / 'taste.md').write_text('# Taste\n', encoding='utf-8')
        subprocess.check_call(['git', '-C', str(lib_src), 'add', '.'])
        subprocess.check_call(['git', '-C', str(lib_src), 'commit', '-qm', 'init'])
        subprocess.check_call(['git', 'clone', '-q', str(self.repo), str(canon_wc)])
        subprocess.check_call(['git', 'clone', '-q', str(lib_src), str(lib_wc)])

        def run_status(*extra):
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = main(['--canon', str(canon_wc), '--workspace', str(self.work),
                           '--library', str(lib_wc), 'status', *extra])
            return rc, out.getvalue(), err.getvalue()

        rc, out, _ = run_status('--fetch')
        self.assertEqual(rc, 0)
        self.assertIn('up-to-date\tclean', out)

        (lib_wc / 'untracked.md').write_text('x', encoding='utf-8')
        self.assertEqual(run_status()[0], 0)
        self.assertEqual(run_status('--fetch')[0], 1)
        (lib_wc / 'untracked.md').unlink()

        (lib_wc / 'taste.md').write_text('# Edited\n', encoding='utf-8')
        subprocess.check_call(['git', '-C', str(lib_wc), 'config', 'user.email', 't@e.invalid'])
        subprocess.check_call(['git', '-C', str(lib_wc), 'config', 'user.name', 'T'])
        subprocess.check_call(['git', '-C', str(lib_wc), 'commit', '-qam', 'local'])
        rc, out, _ = run_status('--fetch')
        self.assertEqual(rc, 1)
        self.assertIn('ahead 1', out)

        self.file.write_text('# 上游更新\n', encoding='utf-8')
        self.git('commit', '-qam', 'upstream')
        rc, out, _ = run_status('--fetch')
        self.assertEqual(rc, 1)
        self.assertIn('behind 1', out)
