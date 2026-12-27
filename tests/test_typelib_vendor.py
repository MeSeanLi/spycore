# -*- coding: utf-8 -*-
"""随包类型库：文件真在包里、能独立加载、绑定不需要现场生成。

这份生成物是 30 万字节的量产代码，我不手改、也 lint 不到（``_team/check_all.ps1``
与 CI 都明确排除）。排除 lint 的代价必须用**真加载**补回来 —— 就是本文件：

1. 三个文件在包里且不是空壳；
2. 在不碰 comtypes 缓存的前提下，单独加载能拿到 ``CUIAutomation`` / ``IUIAutomation``；
3. ``Runtime.bind`` 全程不需要 ``GetModule``（把 ``GetModule`` 打成必抛也照样能绑上）。

第 3 条是真机活：它证明的是「装到没有 comtypes 缓存、Temp 不可写的机器上，
import spycore 之后第一次用 UIA 不会去现场编译类型库」。
"""
import subprocess
import sys
import textwrap
import unittest
from pathlib import Path

from spycore.uiapp import typelib

ROOT = Path(__file__).resolve().parents[1]

MIN_BYTES = 10_000          # 空壳 stub 也想过门？至少 10 KB 起步


def _run(code: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, '-c', textwrap.dedent(code)],
                          capture_output=True, text=True, encoding='utf-8',
                          errors='replace', timeout=180,
                          cwd=str(ROOT))


class VendoredFilesTests(unittest.TestCase):
    def test_three_files_present_and_not_stubs(self):
        files = typelib.vendored_files()
        self.assertEqual(len(files), 3)
        for path in files:
            with self.subTest(file=path.name):
                self.assertTrue(path.is_file(), path)
                self.assertGreater(path.stat().st_size, MIN_BYTES)

    def test_package_data_declared(self):
        """没进 package-data 的话，源码树跑得通、装完就找不到文件。"""
        pyproject = (ROOT / 'pyproject.toml').read_text(encoding='utf-8')
        self.assertIn('uiapp/_typelib', pyproject)


class VendoredLoadTests(unittest.TestCase):
    def test_loads_standalone_with_interfaces(self):
        got = _run("""
            import sys
            from spycore.uiapp import typelib
            assert typelib.install_vendored(), '包内类型库加载失败'
            assert typelib.loaded_from_package(), '加载到的不是包内那份'
            mod = sys.modules[typelib.FACADE]
            assert hasattr(mod, 'CUIAutomation'), dir(mod)[:20]
            assert hasattr(mod, 'IUIAutomation'), dir(mod)[:20]
            print('ok')
        """)
        self.assertEqual(got.returncode, 0, got.stderr[-3000:])
        self.assertIn('ok', got.stdout)

    def test_ensure_reports_a_path(self):
        got = _run("""
            from spycore.uiapp import typelib
            print(typelib.ensure())
        """)
        self.assertEqual(got.returncode, 0, got.stderr[-2000:])
        self.assertIn(got.stdout.strip(), ('cached', 'vendored'))

    def test_ensure_does_not_generate_on_first_use(self):
        """干净进程里 ensure 必须走包内那份，且**秒回**。

        这条守的是一个真踩过的坑：comtypes.gen 装了 meta path finder，
        `import comtypes.gen.UIAutomationClient` 去探「在不在」会直接触发现场生成。
        干净 venv 里那次实测：冒烟卡在 events.prewarm 上，180 s 超时，卡的就是这一下。
        """
        got = _run("""
            import time
            from spycore.uiapp import typelib
            started = time.perf_counter()
            path = typelib.ensure()
            spent = time.perf_counter() - started
            print(f'{path} {spent:.3f}')
        """)
        self.assertEqual(got.returncode, 0, got.stderr[-3000:])
        path, spent = got.stdout.split()
        self.assertEqual(path, 'vendored')
        self.assertLess(float(spent), 5.0, 'ensure 慢成这样说明又在现场生成类型库了')

    @unittest.skipUnless(sys.platform == 'win32', 'UIA 只在 Windows 上')
    def test_bind_does_not_need_getmodule(self):
        """把 GetModule 打成必抛：仍然能拿到桌面根和它的 ControlType。"""
        got = _run("""
            import comtypes.client as cc
            def _boom(*a, **k):
                raise RuntimeError('GetModule 不该被调用（类型库应当随包带）')
            cc.GetModule = _boom
            from spycore.uiapp import quick
            with quick.com_apartment():
                el = quick.root_element()
                print('ctrl=', el.control_type_name)
        """)
        self.assertEqual(got.returncode, 0, got.stderr[-3000:])
        self.assertIn('ctrl= Pane', got.stdout)


if __name__ == '__main__':
    unittest.main()
