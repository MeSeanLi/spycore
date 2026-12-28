# -*- coding: utf-8 -*-
"""公开 API 面冻结（0.3.0 起，1.0 第一条门槛；0.3.1 改为全包扫描）。

四条断言：

1. **快照一致**：现算的公开面必须和 `pkg/api_surface.txt` 逐字节一致。
   不一致说明公开面变了——要么是你无意中改了对外表面（危险），要么是有意改的，
   那就跑一次 `python _team/api_surface.py` 把快照一起提交，让改动出现在 diff 里。
2. **每个公开名字都有说明**：可调用对象没有 docstring 首行的一律算缺文档。
3. **包里每个模块都有显式 `__all__`**：模块范围靠**发现**，不靠白名单——
   0.3.0 用手写清单，`locator` / `atomic` / `verdict` / `uiapi.*` 这些产品真在用的
   模块因此一直在快照之外，等于门禁自带盲区。现在新加一个模块只会被要求表态。
4. **全包扫描确实覆盖到了**：模块数与公开名字数有下界，防止取数逻辑坏成「扫了个空」。
"""
import unittest

from tests.api_surface_util import (
    SNAPSHOT, collect, discover_modules, module_count, public_modules, surface_count,
)


class ApiSurfaceTest(unittest.TestCase):
    def test_snapshot_matches_code(self):
        import io
        snapshot, missing = collect()
        self.assertEqual(missing, [], f'这些公开名字缺说明/缺 __all__：{missing}')
        with io.open(SNAPSHOT, encoding='utf-8') as fh:
            on_disk = fh.read()
        if on_disk == snapshot:
            return
        # `__version__` 的**取值**不算公开面：源码树里是 '0.0.0+source'（包没装），
        # 在装过包的 venv 里跑同一份 sdist 源码会变成 '0.8.1'（importlib.metadata
        # 读的是环境里的 distribution）。名字集合没变，独立验收在 sdist 树里跑门禁
        # 时就卡在这一行（报告 S3-2）。所以比对时两边都剔掉这一行，只要求各恰好
        # 一行（名字还在、说明还在，值不锁）。
        def strip_version(text):
            lines = text.splitlines()
            kept = [ln for ln in lines if '__version__\tvalue\t' not in ln]
            return kept, len(lines) - len(kept)
        disk_lines, disk_ver = strip_version(on_disk)
        now_lines, now_ver = strip_version(snapshot)
        self.assertEqual(disk_ver, 1, '快照里应当恰好有一行 __version__')
        self.assertEqual(now_ver, 1, '现算结果里应当恰好有一行 __version__')
        if disk_lines == now_lines:
            return
        import difflib
        diff = '\n'.join(difflib.unified_diff(
            disk_lines, now_lines,
            fromfile='pkg/api_surface.txt', tofile='现算', lineterm=''))
        self.fail('公开面和快照不一致。若是有意改面，请跑 '
                  '`python _team/api_surface.py` 更新快照并一起提交：\n' + diff)

    def test_every_discovered_module_has_all(self):
        import importlib
        naked = []
        for mod_name in discover_modules():
            mod = importlib.import_module(mod_name)
            if getattr(mod, '__all__', None) is None:
                naked.append(mod_name)
        self.assertEqual(naked, [], f'这些模块没有显式 __all__（空的也要显式写 ()）：{naked}')

    def test_surface_is_not_empty(self):
        snapshot, _ = collect()
        self.assertGreater(surface_count(snapshot), 200,
                           '公开名字少于 200 个，八成是取数逻辑坏了')
        self.assertGreater(module_count(snapshot), 25,
                           '扫到的模块少于 26 个，八成是全包发现坏了')

    def test_internal_modules_are_declared(self):
        """内部模块必须显式空 `__all__`，且真的不贡献任何公开名字。"""
        snapshot, _ = collect()
        internal = [line[1:line.index(']')] for line in snapshot.splitlines()
                    if line.startswith('[') and '内部模块' in line]
        self.assertEqual(sorted(internal),
                         ['spycore.uiapp.metrics', 'spycore.uiapp.typelib',
                          'spycore.uiapp.worker'],
                         '内部模块清单变了：加一个内部模块要显式写 __all__ = ()，'
                         '并更新这条断言')
        public = set(public_modules(snapshot))
        self.assertFalse(public & set(internal), '内部模块不能同时算公开模块')


if __name__ == '__main__':
    unittest.main()
