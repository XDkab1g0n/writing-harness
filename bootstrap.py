"""Prepare a local writing environment before starting the creative agent."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile


LIBRARY_PATHS = ('/taste.md', '/method/taste_memory.md', '/method/idea_log.md',
                 '/stories/', '/examples/')


def git(*args):
    return subprocess.check_output(['git', *map(str, args)],
                                   stderr=subprocess.PIPE, text=True, encoding='utf-8').strip()


def checkout(url, target, *, library=False):
    """Clone once, without replacing existing data or exposing partial clones."""
    if target.exists():
        if not target.is_dir():
            raise ValueError(f'not a directory: {target}')
        return
    if not url:
        raise ValueError(f'{target} is missing; supply its repository URL')
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        clone = Path(tmp) / 'checkout'
        options = ['--depth', '1', '--no-checkout'] if library else []
        git('clone', *options, '--', url, clone)
        if library:
            git('-C', clone, 'sparse-checkout', 'set', '--no-cone', *LIBRARY_PATHS)
            git('-C', clone, 'checkout', 'HEAD')
        else:
            validate_canon(clone)
        clone.rename(target)


def validate_canon(path):
    if Path(git('-C', path, 'rev-parse', '--show-toplevel')).resolve() != path.resolve():
        raise ValueError(f'not a canon repository root: {path}')
    if git('-C', path, 'cat-file', '-t', 'HEAD:world') != 'tree':
        raise ValueError(f'canon HEAD needs a world/ directory: {path}')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--canon', type=Path, default=os.getenv('WH_CANON', 'canon'))
    parser.add_argument('--workspace', type=Path, default=os.getenv('WH_WORKSPACE', 'workspace'))
    parser.add_argument('--library', type=Path, default=os.getenv('WH_LIBRARY', 'library'))
    parser.add_argument('--canon-url')
    parser.add_argument('--library-url', help='optional project taste and story repository')
    a = parser.parse_args(argv)
    try:
        roots = [p.resolve() for p in (a.canon, a.workspace, a.library)]
        if any(x == y or x.is_relative_to(y) or y.is_relative_to(x)
               for i, x in enumerate(roots) for y in roots[i+1:]):
            raise ValueError('canon, workspace and library must be separate directories')
        checkout(a.canon_url, a.canon)
        validate_canon(a.canon)
        if a.library_url or a.library.exists():
            checkout(a.library_url, a.library, library=True)
        a.workspace.mkdir(parents=True, exist_ok=True)
        print('canon:', a.canon.resolve(), git('-C', a.canon, 'rev-parse', 'HEAD'))
        print('workspace:', a.workspace.resolve())
        print('library:', a.library.resolve() if a.library.exists() else 'not configured (optional)')
        return 0
    except (OSError, ValueError, subprocess.CalledProcessError) as e:
        print('error:', getattr(e, 'stderr', None) or str(e), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
