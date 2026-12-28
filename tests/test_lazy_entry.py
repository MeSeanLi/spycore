# -*- coding: utf-8 -*-
"""顶层与绑定的「按需加载」护栏（0.5.0）。

0.5.0 动了两处启动路径，两处都属于「省时间但不许改承诺」的类型，所以各自配
断言：

1. ``spycore/__init__.py`` 的再导出改成 PEP 562 懒取 —— ``import spycore`` 不许
   再拖起 ``com_runtime`` / ``live_access``；但 ``__all__``、``from spycore import
   ComWorker``、``dir(spycore)`` 必须一字不差。
2. ``Runtime.bind`` 走 ``comtypes.CoCreateInstance`` 快路 —— 正常（vendored /
   cached 类型库）绑定时**不许**再把 ``comtypes.client``（+48 ms 的
   codegenerator）导进来；万一快路失败必须还能退回 ``CreateObject``。
"""
import subprocess
import sys
import textwrap
import unittest
from pathlib import Path

import spycore

ROOT = Path(__file__).resolve().parents[1]


def _run(code: str, timeout: int = 180) -> subprocess.CompletedProcess:
    env_code = textwrap.dedent(code)
    import os
    env = dict(os.environ)
    env['PYTHONPATH'] = str(ROOT)
    env['PYTHONUTF8'] = '1'
    env['PYTHONIOENCODING'] = 'utf-8'
    return subprocess.run([sys.executable, '-c', env_code],
                          capture_output=True, text=True, encoding='utf-8',
                          errors='replace', timeout=timeout, cwd=str(ROOT), env=env)


class LazyTopLevelTests(unittest.TestCase):
    def test_import_does_not_pull_com_runtime(self):
        out = _run('''
            import sys
            import spycore
            print("com_runtime", "spycore.com_runtime" in sys.modules)
            print("live_access", "spycore.live_access" in sys.modules)
            print("uiapp", "spycore.uiapp" in sys.modules)
        ''')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn('com_runtime False', out.stdout)
        self.assertIn('live_access False', out.stdout)
        self.assertIn('uiapp False', out.stdout)

    def test_names_still_reachable_and_cached(self):
        out = _run('''
            import sys
            import spycore
            guard_before = "spycore.com_runtime" in sys.modules
            obj = spycore.ComWorker
            after_first = "spycore.com_runtime" in sys.modules
            again = spycore.ComWorker is obj
            from spycore import live_worker, COINIT_STA, taskbar_seed
            print("before", guard_before)
            print("after", after_first)
            print("same", again)
            print("names", live_worker.__name__, COINIT_STA, callable(taskbar_seed))
        ''')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn('before False', out.stdout)
        self.assertIn('after True', out.stdout)
        self.assertIn('same True', out.stdout)
        self.assertIn('names live_worker 2 True', out.stdout)

    def test_dir_and_all_unchanged(self):
        names = set(spycore.__all__)
        self.assertLessEqual(names, set(dir(spycore)))
        for name in names:
            if name == '__version__':
                continue
            with self.subTest(name=name):
                self.assertTrue(hasattr(spycore, name), name)

    def test_missing_attribute_still_raises(self):
        with self.assertRaises(AttributeError):
            spycore.no_such_name_here  # noqa: B018


class BindFastPathTests(unittest.TestCase):
    def test_bind_skips_comtypes_client(self):
        """真机绑定一次：不许导入 comtypes.client。"""
        out = _run('''
            import sys
            from spycore.uiapp import quick
            ok = quick.warmup()
            print("warmup", ok)
            print("client", "comtypes.client" in sys.modules)
        ''')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn('warmup True', out.stdout)
        self.assertIn('client False', out.stdout)

    def test_fast_path_falls_back(self):
        """快路被打成必抛时，bind 仍要成功（退回 comtypes.client.CreateObject）。"""
        out = _run('''
            import comtypes
            from spycore.uiapp import runtime
            _orig = comtypes.CoCreateInstance
            calls = {"n": 0}
            def _flaky(*a, **k):
                calls["n"] += 1
                if calls["n"] == 1:           # 只让快路这一次失败
                    raise OSError("快路故意失败")
                return _orig(*a, **k)
            comtypes.CoCreateInstance = _flaky
            rt = runtime.Runtime()
            rt.bind()
            print("bound", rt.uia is not None)
            print("client", "comtypes.client" in __import__("sys").modules)
        ''')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn('bound True', out.stdout)
        self.assertIn('client True', out.stdout)


if __name__ == '__main__':
    unittest.main()
