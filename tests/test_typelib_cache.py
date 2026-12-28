# -*- coding: utf-8 -*-
"""类型库编译缓存的四条硬保证（0.5.0）。

`typelib` 不走进口标准 ``import``，而是自己读源码、打补丁、``compile()`` 三份
生成物（30 万字符），所以**标准 ``__pycache__`` 从来没用上**——每个新进程都要
重编一次，这是启动延迟落后的最大一块（实测 0.5.0 之前 warmup 100~146 ms）。

缓存本身好写，难的是「错用比没有更糟」：拿老版本编译结果去跑新源码会静默错，
写坏一半的缓存文件更不能让库起不来。所以这里钉死四条：

1. **命中就真不编译**：把 ``builtins.compile`` 打成必抛，第二次仍能拿到模块；
2. **缓存坏了照样起**：整个文件写成垃圾，要能回退重编并在下次重新写好；
3. **源码变了就失效**：改一下生成物的 mtime，缓存必须不命中（不拿旧结果）；
4. **写完能读回**：``_cache_load`` 返回的是 code object，不是半截 bytes。

用 ``LOCALAPPDATA`` 指到临时目录跑子进程，绝不碰本机真缓存。
"""
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _run(code: str, localappdata: Path, timeout: int = 240) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env['LOCALAPPDATA'] = str(localappdata)
    env['PYTHONPATH'] = str(ROOT)
    env['PYTHONUTF8'] = '1'
    env['PYTHONIOENCODING'] = 'utf-8'
    return subprocess.run([sys.executable, '-c', textwrap.dedent(code)],
                          capture_output=True, text=True, encoding='utf-8',
                          errors='replace', timeout=timeout, cwd=str(ROOT), env=env)


class CacheTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.local = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _pyc(self, short: str) -> Path:
        root = self.local / 'spycore_typelib' / f'py{sys.version_info[0]}{sys.version_info[1]}'
        return root / f'{short}.pyc'

    def test_first_run_writes_cache(self):
        """第一次 ensure 要落三份缓存，且都是可读回的 code object。"""
        out = _run('''
            from spycore.uiapp import typelib
            import types
            print("state", typelib.ensure())
            for name, fname in typelib.MODULES:
                declared = typelib._declared_version(typelib._DIR / fname)
                code = typelib._cache_load(name, typelib._DIR / fname, declared)
                print("hit", fname, isinstance(code, types.CodeType))
        ''', self.local)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn('state', out.stdout)
        hits = [line for line in out.stdout.splitlines() if line.startswith('hit')]
        self.assertEqual(len(hits), 3, out.stdout)
        for line in hits:
            self.assertTrue(line.endswith('True'), line)
        for short in ('_00020430_0000_0000_C000_000000000046_0_2_0',
                      '_944DE083_8FB8_45CF_BCB7_C477ACB2F897_0_1_0',
                      'UIAutomationClient'):
            with self.subTest(short=short):
                path = self._pyc(short)
                self.assertTrue(path.is_file(), path)
                self.assertGreater(path.stat().st_size, 1000)

    def test_hit_does_not_recompile(self):
        """第二次 ensure 必须走缓存：把 compile 打成必抛也照样成功。"""
        first = _run('''
            from spycore.uiapp import typelib
            print(typelib.ensure())
        ''', self.local)
        self.assertEqual(first.returncode, 0, first.stderr)
        second = _run('''
            from spycore.uiapp import typelib
            def _boom(*a, **k):
                raise AssertionError("缓存没命中，又去现场编译了")
            typelib.compile = _boom          # 只打本模块的缝，不动 builtins
            try:
                state = typelib.ensure()
            finally:
                del typelib.compile
            print("state", state)
        ''', self.local)
        self.assertEqual(second.returncode, 0, second.stderr)

    def test_corrupt_cache_falls_back(self):
        """缓存整文件写成垃圾也不能让库起不来。"""
        first = _run('''
            from spycore.uiapp import typelib
            print(typelib.ensure())
        ''', self.local)
        self.assertEqual(first.returncode, 0, first.stderr)
        target = self._pyc('UIAutomationClient')
        self.assertTrue(target.is_file(), target)
        target.write_bytes(b'not a cache at all')
        second = _run('''
            from spycore.uiapp import typelib
            ok = typelib.ensure() in ('vendored', 'cached', 'generated')
            print("ok", ok)
        ''', self.local)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertIn('ok True', second.stdout)
        # 回退之后要重新写好，下次才不用再编一次
        self.assertGreater(target.stat().st_size, 1000)

    def test_source_change_invalidates(self):
        """源码 mtime 变了，旧缓存必须不命中（否则拿旧编译结果跑新源码）。"""
        first = _run('''
            from spycore.uiapp import typelib
            print(typelib.ensure())
        ''', self.local)
        self.assertEqual(first.returncode, 0, first.stderr)
        name, fname = [m for m in __import__('spycore.uiapp.typelib', fromlist=['MODULES']).MODULES
                       if m[1] == 'UIAutomationClient.py'][0]
        src = ROOT / 'spycore' / 'uiapp' / '_typelib' / fname
        self.assertTrue(src.is_file(), src)
        stat = src.stat()
        # 只改 mtime（不碰内容）：缓存 key 里就带 mtime_ns
        os.utime(src, ns=(stat.st_atime_ns, stat.st_mtime_ns + 10_000_000))
        try:
            out = _run('''
                import json
                from spycore.uiapp import typelib, _typelib
                p = typelib._DIR / 'UIAutomationClient.py'
                declared = typelib._declared_version(p)
                print("hit", typelib._cache_load('comtypes.gen.UIAutomationClient', p, declared) is not None)
                raw = typelib._cache_path('comtypes.gen.UIAutomationClient').read_bytes()
                off = len(typelib._CACHE_MAGIC)
                head_len = int.from_bytes(raw[off:off + 4], 'little')
                head = json.loads(raw[off + 4:off + 4 + head_len].decode('utf-8'))
                print("stored_mtime", head["mtime"], "now_mtime", p.stat().st_mtime_ns)
            ''', self.local)
        finally:
            os.utime(src, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn('hit False', out.stdout)

    def test_cache_path_is_python_version_scoped(self):
        """缓存目录带 py 版本号：换解释器不能读到别人的字节码。"""
        out = _run('''
            import sys
            from spycore.uiapp import typelib
            print(typelib._cache_root().name, f"py{sys.version_info[0]}{sys.version_info[1]}")
        ''', self.local)
        self.assertEqual(out.returncode, 0, out.stderr)
        parts = out.stdout.split()
        self.assertEqual(parts[0], parts[1], out.stdout)


if __name__ == '__main__':
    unittest.main()
