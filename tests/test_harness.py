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
            rc = main(['--canon', str(self.repo), '--workspace', str(self.work), *args])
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
        self.assertEqual((draft.parent / 'v1.md').read_text(), '正文')
        self.assertEqual(self.call('workspace', 'snapshot', 'story', 'draft.md', 'v1.md')[0], 1)
        self.assertEqual(self.call('workspace', 'snapshot', 'story', 'draft.md', '../escape.md')[0], 1)
        self.assertIn('story', self.call('workspace', 'list')[1])

    def test_invalid_ref(self):
        self.assertEqual(self.call('--ref', 'no-such-ref', 'canon', 'tree')[0], 1)
