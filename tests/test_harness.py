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

    def test_search_invalid_scope_errors(self):
        rc, _, err = self.call('canon', 'search', '布丁', '--scope', 'characters/nonexistent')
        self.assertEqual(rc, 1)
        self.assertIn('no Markdown files in scope', err)

    def test_search_h1_and_overview_priority(self):
        (self.repo / 'world/characters/alpha').mkdir(parents=True, exist_ok=True)
        (self.repo / 'world/characters/alpha/rel.md').write_text('### 雪奈\n他人的雪奈關係\n', encoding='utf-8')
        (self.repo / 'world/characters/sakuya-yukina').mkdir(parents=True, exist_ok=True)
        (self.repo / 'world/characters/sakuya-yukina/overview.md').write_text('## 雪奈\n本尊\n', encoding='utf-8')
        (self.repo / 'world/characters/sakuya-yukina/extra.md').write_text('## 雪奈\n補充\n', encoding='utf-8')
        self.git('add', '.')
        self.git('commit', '-qm', 'priority fixtures')

        rc, out, _ = self.call('canon', 'search', '雪奈')
        self.assertEqual(rc, 0)
        lines = [l for l in out.splitlines() if not l.startswith('...')]
        self.assertIn('personality.md:1: # 雪奈', lines[0])
        self.assertIn('sakuya-yukina/overview.md:1: ## 雪奈', lines[1])
        self.assertIn('sakuya-yukina/extra.md:1: ## 雪奈', lines[2])
        self.assertIn('alpha/rel.md:1: ### 雪奈', lines[3])

    def test_search_multiterm_regex_any_and_exclude(self):
        (self.repo / 'world/history/past.md').parent.mkdir(parents=True, exist_ok=True)
        (self.repo / 'world/history/past.md').write_text('銀色幽靈 假釋 匕首\n', encoding='utf-8')
        self.add_search_files({
            'gear.md': '銀色幽靈的假釋條件\n極光線與銀線\n',
            'other.md': '銀線單獨出現\n匕首現在篇\n',
        })
        rc, out, _ = self.call('canon', 'search', '銀色幽靈 假釋', '--exclude', 'history')
        self.assertEqual(rc, 0)
        self.assertIn('gear.md:1:', out)
        self.assertNotIn('history/past.md', out)

        rc, out_rx, _ = self.call('canon', 'search', '極光線|銀線', '--regex')
        self.assertEqual(rc, 0)
        self.assertIn('gear.md:2:', out_rx)
        self.assertIn('other.md:1:', out_rx)

        rc, out_any, _ = self.call('canon', 'search', '不存在詞 銀線', '--any')
        self.assertEqual(rc, 0)
        self.assertIn('other.md:1:', out_any)

        self.assertEqual(self.call('canon', 'search', 'a b', '--regex', '--any')[0], 1)

    def test_search_nav_parentheses_and_book_links(self):
        self.add_search_files({
            'index.md': '- 裝備：[共用](shared.md) · [銀鬼](sg.md)（[選配](sg-a.md)）\n'
                        '（詳見《../history/parole/》）\n'
                        '她想起當年《../history/parole/》發生的意外。\n',
        })
        out1 = self.call('canon', 'search', '選配')[1]
        self.assertIn('index.md:1: [nav]', out1)
        out2 = self.call('canon', 'search', 'parole')[1]
        self.assertIn('index.md:2: [nav]', out2)
        self.assertIn('index.md:3: 她想起當年', out2)
        self.assertNotIn('index.md:3: [nav]', out2)

    def test_tree_meta_and_outline(self):
        self.add_search_files({'long.md': '# 標題一\n甲\n## 子節\n乙\n丙\n'})
        rc, tree_out, _ = self.call('canon', 'tree', 'characters/yukina', '--meta')
        self.assertEqual(rc, 0)
        self.assertIn('long.md\t5L\t標題一', tree_out)

        rc, out, _ = self.call('canon', 'outline', 'characters/yukina/long.md', 'characters/yukina/personality.md')
        self.assertEqual(rc, 0)
        self.assertIn('long.md (5 lines)', out)
        self.assertIn('L1-L5: # 標題一', out)
        self.assertIn('L3-L5: ## 子節', out)
        self.assertIn('personality.md (3 lines)', out)

    def test_read_section_batch_and_cliff_avoidance(self):
        lines_101 = ['# 主標', 'intro'] + [f'line {i}' for i in range(3, 102)]
        self.add_search_files({
            'cliff.md': '\n'.join(lines_101) + '\n',
            'sec.md': '# A\na1\n## 目標節\ns1\ns2\n### 子標\ns3\n## 下一節\nend\n',
        })
        rc, out_cliff, _ = self.call('canon', 'read', 'characters/yukina/cliff.md')
        self.assertEqual(rc, 0)
        self.assertIn('101: line 101', out_cliff)
        self.assertNotIn('use --start', out_cliff)

        rc, out_sec, _ = self.call('canon', 'read', 'characters/yukina/sec.md', '--section', '目標節')
        self.assertEqual(rc, 0)
        self.assertIn('3: ## 目標節', out_sec)
        self.assertIn('7: s3', out_sec)
        self.assertNotIn('下一節', out_sec)

        rc, out_batch, _ = self.call('canon', 'read', 'characters/yukina/personality.md', 'characters/yukina/sec.md')
        self.assertEqual(rc, 0)
        self.assertIn('==> world/characters/yukina/personality.md <==', out_batch)
        self.assertIn('==> world/characters/yukina/sec.md <==', out_batch)

    def test_windows_paths_and_subcommand_global_flags(self):
        self.assertEqual(self.call('workspace', 'new', 'pin-story')[0], 0)
        rc, out, _ = self.call('canon', 'tree', r'characters\yukina', '--story', 'pin-story')
        self.assertEqual(rc, 0)
        self.assertIn('personality.md', out)
        rc2, out2, _ = self.call('canon', 'read', 'canon/world/characters/yukina/personality.md', '--story', 'pin-story')
        self.assertEqual(rc2, 0)
        self.assertIn('愛吃布丁', out2)

    def test_manuscript_wording_preserved(self):
        self.assertEqual(self.call('workspace', 'new', 'wording')[0], 0)
        draft = self.work / 'wording/draft.md'
        body = '# 測試\n零點三十二分，現場一片狼藉。\n恐怖的威力。\n'
        draft.write_bytes(body.encode('utf-8'))
        self.assertEqual(self.call('workspace', 'snapshot', 'wording', 'draft.md', 'v1.md')[0], 0)
        self.assertEqual((self.work / 'wording/v1.md').read_bytes(), body.encode('utf-8'))
        self.lib.mkdir()
        self.assertEqual(self.call('library', 'archive', 'wording', 'draft.md', '測試',
                                   '--period', '18歲', '--summary', '測試')[0], 0)
        self.assertEqual((self.lib / 'stories/測試.md').read_bytes(), body.encode('utf-8'))
        self.assertEqual(self.call('library', 'check')[0], 0)

    def test_library_example_and_note(self):
        (self.lib / 'stories').mkdir(parents=True)
        (self.lib / 'examples').mkdir(parents=True)
        (self.lib / 'examples/combat.md').write_text(
            '# 戰\n\n### 01｜鐵皮與線\n\n正文\n\n> 評。\n',
            encoding='utf-8', newline='\n',
        )
        (self.lib / 'examples/README.md').write_text(
            '# 導覽\n\n### 戰｜[combat.md](combat.md)\n- `01｜鐵皮與線`（`L3–L7`）：機動示範\n',
            encoding='utf-8', newline='\n',
        )
        rc, list_out, _ = self.call('library', 'example')
        self.assertEqual(rc, 0)
        self.assertIn('combat.md\t01｜鐵皮與線\tL3-L7', list_out)

        rc, slice_out, _ = self.call('library', 'example', '鐵皮')
        self.assertEqual(rc, 0)
        self.assertIn('==> combat.md | 01｜鐵皮與線 (L3-L7) <==', slice_out)
        self.assertIn('5: 正文', slice_out)

        self.assertEqual(self.call('workspace', 'new', 's1')[0], 0)
        (self.work / 's1/draft.md').write_text('# 一\n正文\n', encoding='utf-8')
        self.assertEqual(self.call('library', 'archive', 's1', 'draft.md', '第一篇',
                                   '--period', '18歲', '--summary', '概要')[0], 0)
        self.assertEqual(self.call('workspace', 'clean', 's1')[0], 0)
        rc, note_out, _ = self.call('library', 'note', '第一篇', '--note', '讀者認可')
        self.assertEqual(rc, 0)
        self.assertIn('| 讀者認可 |', note_out)
        self.assertEqual(self.call('library', 'check')[0], 0)

    def test_library_archive_rejects_broken_title_chars_and_updates_count(self):
        (self.lib / 'stories').mkdir(parents=True)
        (self.lib / 'stories/old.md').write_text('# 舊\n', encoding='utf-8', newline='\n')
        (self.lib / 'stories/README.md').write_text(
            '# 作品總目（新 → 舊）\n\n收錄全部 1 篇已完成正文。\n\n'
            '| 日期 | 篇名 | 時期 | 備註 |\n|---|---|---|---|\n'
            '| 2026-12-01 | [〈舊〉](old.md) | 18歲 | 好 |\n',
            encoding='utf-8', newline='\n',
        )
        self.assertEqual(self.call('workspace', 'new', 's1')[0], 0)
        (self.work / 's1/draft.md').write_text('# 新\n正文\n', encoding='utf-8')
        for bad in ('測試(上)', '代號#1'):
            self.assertEqual(self.call('library', 'archive', 's1', 'draft.md', bad,
                                       '--period', '18歲', '--summary', 'x')[0], 1)
        self.assertEqual(self.call('library', 'archive', 's1', 'draft.md', '新篇',
                                   '--period', '18歲', '--summary', 'x')[0], 0)
        readme = (self.lib / 'stories/README.md').read_text(encoding='utf-8')
        self.assertIn('收錄全部 2 篇', readme)
        self.assertEqual(self.call('library', 'check')[0], 0)

    def test_library_check_examples_orphans_and_ascii_parens(self):
        (self.lib / 'examples').mkdir(parents=True)
        (self.lib / 'examples/combat.md').write_text(
            '# 戰\n\n### 01｜段一\n\n文\n\n### 02｜未登\n\n文二\n',
            encoding='utf-8', newline='\n',
        )
        (self.lib / 'examples/orphan.md').write_text('# 孤兒\n', encoding='utf-8', newline='\n')
        (self.lib / 'examples/README.md').write_text(
            '# 導覽\n\n### 戰｜[combat.md](combat.md)\n- `01｜段一`(`L999-L1000`)：壞行號\n',
            encoding='utf-8', newline='\n',
        )
        rc, _, err = self.call('library', 'check')
        self.assertEqual(rc, 1)
        self.assertIn('unlinked from examples/README.md', err)
        self.assertIn('invalid line range', err)
        self.assertIn('unindexed section "02｜未登"', err)

    def test_status_missing_and_local_library(self):
        missing = Path(self.tmp.name) / 'missing-canon'
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = main(['--canon', str(missing), '--workspace', str(self.work),
                       '--library', str(self.lib), 'status'])
        self.assertEqual(rc, 1)
        self.assertIn('canon is not a Git repository', err.getvalue())

        self.lib.mkdir()
        (self.lib / 'taste.md').write_text('# Taste\n', encoding='utf-8')
        canon_wc = Path(self.tmp.name) / 'canon_local_test'
        subprocess.check_call(['git', 'clone', '-q', str(self.repo), str(canon_wc)])
        out2, err2 = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out2), contextlib.redirect_stderr(err2):
            rc2 = main(['--canon', str(canon_wc), '--workspace', str(self.work),
                        '--library', str(self.lib), 'status', '--fetch'])
        self.assertEqual(rc2, 0)
        self.assertIn('library\t-\tlocal-only\tlocal', out2.getvalue())

    def test_canon_read_prose_view(self):
        doc = '\n'.join([
            '# 裝備',
            '這是一段敘述。',
            '<!-- spec-only -->',
            '內部參數表說明。',
            '<!-- /spec-only -->',
            '保留段落。',
            '| 部位 | 覆蓋 |',
            '|---|---|',
            '| 肩部 | 護片 |',
            '提供：',
            '',
            '- 項目一。',
            '- 項目二。',
            '- 項目三。',
            '- 項目四。',
            '- 項目五。',
            '敘述性清單：',
            '- 「這句有對白，應該保留給作者看。」',
            '- 這條敘述超過二十六個字，而且描寫的是具體感官與現場變化，不該被當成規格清單略過。',
            '- 短項。',
            '- 短項二。',
            '結尾行。',
        ]) + '\n'
        self.add_search_files({'gear.md': doc})

        rc_spec, out_spec, _ = self.call('canon', 'read', 'characters/yukina/gear.md')
        self.assertEqual(rc_spec, 0)
        self.assertIn('內部參數表說明。', out_spec)
        self.assertIn('| 肩部 | 護片 |', out_spec)
        self.assertIn('- 項目五。', out_spec)

        rc_prose, out_prose, _ = self.call('canon', 'read', 'characters/yukina/gear.md', '--view', 'prose')
        self.assertEqual(rc_prose, 0)
        self.assertIn('2: 這是一段敘述。', out_prose)
        self.assertIn('6: 保留段落。', out_prose)
        self.assertIn('22: 結尾行。', out_prose)
        self.assertNotIn('內部參數表說明。', out_prose)
        self.assertNotIn('| 肩部 | 護片 |', out_prose)
        self.assertNotIn('- 項目五。', out_prose)
        self.assertIn('omitted 3 spec lines in --view prose', out_prose)
        self.assertIn('omitted 3 spec lines', out_prose)
        self.assertIn('L3-L5: omitted 3 spec lines', out_prose)
        self.assertIn('L7-L16: omitted 10 spec lines', out_prose)
        self.assertIn('18: - 「這句有對白，應該保留給作者看。」', out_prose)
        self.assertIn('19: - 這條敘述超過二十六個字', out_prose)

        rc_sec, out_sec, _ = self.call('canon', 'read', 'characters/yukina/gear.md', '--section', '裝備', '--view', 'prose')
        self.assertEqual(rc_sec, 0)
        self.assertNotIn('內部參數表說明。', out_sec)
        self.assertIn('L7-L16: omitted 10 spec lines', out_sec)

    def test_library_voice_contrast_spark_and_check(self):
        (self.lib / 'voices').mkdir(parents=True)
        (self.lib / 'contrasts').mkdir(parents=True)
        (self.lib / 'storylets').mkdir(parents=True)
        (self.lib / 'voices/README.md').write_text('# Voices\n', encoding='utf-8', newline='\n')
        (self.lib / 'voices/hero.md').write_text('# 主角語體\n- 「別吵。」\n', encoding='utf-8', newline='\n')
        (self.lib / 'contrasts/README.md').write_text('# Contrasts\n', encoding='utf-8', newline='\n')
        (self.lib / 'contrasts/pairs.md').write_text(
            '# 對照\n\n## 聲音\n\n### flat-vs-sharp｜平淡與銳利\nBefore：好。\nAfter：滾。\n',
            encoding='utf-8', newline='\n',
        )
        (self.lib / 'storylets/README.md').write_text('# Storylets\n', encoding='utf-8', newline='\n')
        (self.lib / 'storylets/seeds.md').write_text(
            '# 種子\n\n## 類別甲\n\n### 種子一\n內容一。\n\n## 類別乙\n\n### 種子二\n內容二。\n\n## 類別丙\n\n### 種子三\n內容三。\n',
            encoding='utf-8', newline='\n',
        )
        (self.lib / 'echoes.md').write_text('# 餘波\n- 街口換了鐵皮棚。\n- 老闆多備了熱茶。\n', encoding='utf-8', newline='\n')

        rc, vlist, _ = self.call('library', 'voice')
        self.assertEqual(rc, 0)
        self.assertIn('hero.md\t2L\t主角語體', vlist)
        rc, vget, _ = self.call('library', 'voice', '主角')
        self.assertEqual(rc, 0)
        self.assertIn('==> voices/hero.md <==', vget)
        self.assertIn('別吵。', vget)
        self.assertEqual(self.call('library', 'voice', '不存在')[0], 1)

        rc, clist, _ = self.call('library', 'contrast')
        self.assertEqual(rc, 0)
        self.assertIn('flat-vs-sharp｜平淡與銳利', clist)
        rc, cget, _ = self.call('library', 'contrast', 'sharp')
        self.assertEqual(rc, 0)
        self.assertIn('After：滾。', cget)

        rc, sp1, _ = self.call('library', 'spark', '--count', '2', '--seed', '7')
        rc2, sp2, _ = self.call('library', 'spark', '--count', '2', '--seed', '7')
        self.assertEqual(rc, 0)
        self.assertEqual(rc2, 0)
        self.assertEqual(sp1, sp2)
        self.assertIn('==> [echo] library/echoes.md <==', sp1)
        cats = [l for l in sp1.splitlines() if l.startswith('==> [') and '[echo]' not in l]
        self.assertEqual(len(cats), 2)
        self.assertNotEqual(cats[0].split(']')[0], cats[1].split(']')[0])

        rc, sp_no_echo, _ = self.call('library', 'spark', '--count', '2', '--seed', '7', '--no-echo')
        self.assertEqual(rc, 0)
        self.assertNotIn('[echo]', sp_no_echo)

        self.assertEqual(self.call('library', 'check')[0], 0)

        (self.lib / 'voices/hero.md').write_text('x\n' * 81, encoding='utf-8', newline='\n')
        self.assertEqual(self.call('library', 'check')[0], 1)
        (self.lib / 'voices/hero.md').write_text('# 主角語體\n', encoding='utf-8', newline='\n')

        (self.lib / 'echoes.md').write_text('e\n' * 51, encoding='utf-8', newline='\n')
        self.assertEqual(self.call('library', 'check')[0], 1)
        (self.lib / 'echoes.md').write_text('# 餘波\n- ok\n', encoding='utf-8', newline='\n')

        (self.lib / 'storylets/bad.md').write_text('# 沒卡片\n純文字。\n', encoding='utf-8', newline='\n')
        self.assertEqual(self.call('library', 'check')[0], 1)

    def test_workspace_telemetry(self):
        self.assertEqual(self.call('workspace', 'new', 'tele')[0], 0)
        draft = self.work / 'tele/draft.md'
        body = (
            '# 測試稿\n'
            '> 標頭忽略『假標籤』99.9%\n\n'
            '凌晨一點四十，她握著『甲器』與「乙刀」向前衝刺。\n'
            '『這整行是對白，不算行內標籤』\n'
            '他說：「好」\n'
            '儀表顯示 92.8% 與百分之七，零點三五秒後又過了五毫秒。\n'
            '她露出小虎牙，嘴角揚起小虎牙，又笑著露小虎牙。\n'
        )
        draft_bytes = body.encode('utf-8')
        draft.write_bytes(draft_bytes)

        (self.lib / 'stories').mkdir(parents=True)
        (self.lib / 'stories/a.md').write_text('# A\n她露出小虎牙衝進巷子。\n', encoding='utf-8', newline='\n')
        (self.lib / 'stories/b.md').write_text('# B\n雨夜裡『甲器』閃了一下。\n', encoding='utf-8', newline='\n')
        (self.lib / 'stories/c.md').write_text('# C\n平靜的街道與小虎牙。\n', encoding='utf-8', newline='\n')
        (self.lib / 'stories/README.md').write_text(
            '| 日期 | 篇名 | 時期 | 備註 |\n|---|---|---|---|\n'
            '| 2026-12-01 | [〈A〉](a.md) | 18歲 | S 級 |\n'
            '| 2026-12-02 | [〈B〉](b.md) | 18歲 | 一般 |\n'
            '| 2026-12-03 | [〈C〉](c.md) | 18歲 | 高度認可 |\n',
            encoding='utf-8', newline='\n',
        )

        rc, out, _ = self.call('workspace', 'telemetry', 'tele', 'draft.md')
        self.assertEqual(rc, 0)
        self.assertEqual(draft.read_bytes(), draft_bytes)
        self.assertIn('Inline bracket tags: 2', out)
        self.assertIn('HUD/precision numbers: 5', out)
        self.assertIn('Corpus median (n=3):', out)
        self.assertIn('Commended median (n=2):', out)
        self.assertIn('小虎牙', out)
        self.assertIn('Cross-story saturated motifs', out)

    def test_monorepo_canon_subdir(self):
        mono = Path(self.tmp.name) / 'mono'
        hero = mono / 'canon/world/characters/hero.md'
        hero.parent.mkdir(parents=True)
        hero.write_text('# 主角\n\n敘述文字。\n\n| A | B |\n|---|---|\n| 1 | 2 |\n', encoding='utf-8', newline='\n')
        subprocess.check_call(['git', '-C', str(mono), 'init', '-q'])
        subprocess.check_call(['git', '-C', str(mono), 'config', 'user.email', 'test@example.invalid'])
        subprocess.check_call(['git', '-C', str(mono), 'config', 'user.name', 'Test'])
        subprocess.check_call(['git', '-C', str(mono), 'add', '.'])
        subprocess.check_call(['git', '-C', str(mono), 'commit', '-qm', 'mono'])

        mono_canon = mono / 'canon'
        mono_work = mono / 'workspace'
        mono_lib = mono / 'library'

        def mcall(*args):
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = main(['--canon', str(mono_canon), '--workspace', str(mono_work),
                           '--library', str(mono_lib), *args])
            return rc, out.getvalue(), err.getvalue()

        rc, out, _ = mcall('canon', 'tree', 'characters')
        self.assertEqual(rc, 0)
        self.assertIn('world/characters/hero.md', out)
        self.assertNotIn('canon/world/', out)

        rc, out, _ = mcall('canon', 'search', '敘述文字')
        self.assertEqual(rc, 0)
        self.assertIn('world/characters/hero.md:3: 敘述文字。', out)

        rc, out, _ = mcall('canon', 'outline', 'characters/hero.md')
        self.assertEqual(rc, 0)
        self.assertIn('world/characters/hero.md (7 lines)', out)

        rc, out, _ = mcall('canon', 'read', 'characters/hero.md', '--view', 'prose')
        self.assertEqual(rc, 0)
        self.assertIn('3: 敘述文字。', out)
        self.assertNotIn('| A | B |', out)

        self.assertEqual(mcall('workspace', 'new', 'mono-story')[0], 0)
        rc, out, _ = mcall('--story', 'mono-story', 'canon', 'read', 'characters/hero.md')
        self.assertEqual(rc, 0)
        self.assertIn('1: # 主角', out)
