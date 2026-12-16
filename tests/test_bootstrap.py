import contextlib
import io
from pathlib import Path
import subprocess
import tempfile
import unittest

from bootstrap import main


class BootstrapTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.canon = self.root / 'canon'
        self.library = self.root / 'library'
        self.work = self.root / 'workspace'
        self.canon_src = self.fixture('canon-source', {'world/profile.md': '角色'})
        self.library_src = self.fixture('library-source', {
            'README.md': '# Library',
            'taste.md': '# Taste\n',
            'stories/README.md': '| 日期 | 篇名 | 時期 | 備註 |\n|---|---|---|---|\n| 2026-12-15 | [〈佳作〉](story.md) | 18歲 | 好 |\n',
            'stories/story.md': '佳作\n',
            'examples/README.md': '# Examples\n',
            'examples/scene.md': '範文\n'})

    def fixture(self, name, files):
        path = self.root / name
        path.mkdir()
        def git(*args):
            subprocess.check_output(['git', '-C', str(path), *args], stderr=subprocess.PIPE)
        git('init', '-q')
        git('config', 'user.email', 'test@example.invalid')
        git('config', 'user.name', 'Test')
        for name, data in files.items():
            f = path / name
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(data, encoding='utf-8')
        git('add', '.')
        git('commit', '-qm', 'fixture')
        return path.as_uri()

    def call(self, *args):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return main(['--canon', str(self.canon), '--workspace', str(self.work),
                         '--library', str(self.library), *args])

    def test_optional_library_and_idempotence(self):
        self.assertEqual(self.call('--canon-url', self.canon_src), 0)
        self.assertTrue(self.work.is_dir())
        self.assertFalse(self.library.exists())
        f = self.canon / 'world/profile.md'
        f.write_text('local edit', encoding='utf-8')
        self.assertEqual(self.call(), 0)
        self.assertEqual(f.read_text(encoding='utf-8'), 'local edit')

    def test_library_full_clone_and_idempotence(self):
        self.assertEqual(self.call('--canon-url', self.canon_src, '--library-url', self.library_src), 0)
        for p in ['README.md', 'taste.md', 'stories/README.md', 'stories/story.md',
                  'examples/README.md', 'examples/scene.md']:
            self.assertTrue((self.library / p).is_file(), p)
        self.assertFalse((self.library / '.git/info/sparse-checkout').exists())
        taste = self.library / 'taste.md'
        taste.write_text('new reader feedback\n', encoding='utf-8')
        self.assertEqual(self.call('--library-url', self.library_src), 0)
        self.assertEqual(taste.read_text(encoding='utf-8'), 'new reader feedback\n')

    def test_bootstrap_fetch_sync_check(self):
        self.assertEqual(self.call('--canon-url', self.canon_src, '--library-url', self.library_src, '--fetch'), 0)
        (self.library / 'taste.md').write_text('dirty\n', encoding='utf-8')
        self.assertEqual(self.call('--fetch'), 1)
        subprocess.check_call(['git', '-C', str(self.library), 'checkout', '--', 'taste.md'])
        self.assertEqual(self.call('--fetch'), 0)
        src_path = Path(self.canon_src.removeprefix('file:///'))
        if not src_path.exists():
            src_path = self.root / 'canon-source'
        (src_path / 'world/new.md').write_text('update', encoding='utf-8')
        subprocess.check_call(['git', '-C', str(src_path), 'add', '.'])
        subprocess.check_call(['git', '-C', str(src_path), 'commit', '-qm', 'upstream'])
        self.assertEqual(self.call('--fetch'), 1)

    def test_invalid_canon_does_not_leave_clone(self):
        self.assertEqual(self.call('--canon-url', self.fixture('invalid-source', {'README.md': 'no canon'})), 1)
        self.assertFalse(self.canon.exists())
        self.assertFalse(self.work.exists())

    def test_existing_local_library(self):
        self.library.mkdir()
        (self.library / 'taste.md').write_text('品味', encoding='utf-8')
        self.assertEqual(self.call('--canon-url', self.canon_src), 0)
        self.assertEqual((self.library / 'taste.md').read_text(encoding='utf-8'), '品味')

    def test_missing_canon_and_overlapping_roots(self):
        self.assertEqual(self.call(), 1)
        self.assertEqual(self.call('--canon-url', self.canon_src, '--library', str(self.canon / 'library')), 1)
        self.assertFalse(self.canon.exists())

    def test_local_library_with_fetch(self):
        self.library.mkdir()
        (self.library / 'taste.md').write_text('品味', encoding='utf-8')
        self.assertEqual(self.call('--canon-url', self.canon_src, '--fetch'), 0)
