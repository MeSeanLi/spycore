# -*- coding: utf-8 -*-
"""公开 API 面冻结（0.3.0 起，1.0 第一条门槛）。

三条断言：

1. **快照一致**：现算的公开面必须和 `pkg/api_surface.txt` 逐字节一致。
   不一致说明公开面变了——要么是你无意中改了对外表面（危险），要么是有意改的，
   那就跑一次 `python _team/api_surface.py` 把快照一起提交，让改动出现在 diff 里。
2. **每个公开名字都有说明**：没有 docstring 首行的一律算缺文档。
3. **每个公开模块都有显式 `__all__`**：表面必须是写下来的，不能靠 `dir()` 猜。
"""
import unittest

from tests.api_surface_util import MODULES, SNAPSHOT, collect, surface_count


class ApiSurfaceTest(unittest.TestCase):
    def test_snapshot_matches_code(self):
        import io
        snapshot, missing = collect()
        self.assertEqual(missing, [], f'这些公开名字缺说明/缺 __all__：{missing}')
        with io.open(SNAPSHOT, encoding='utf-8') as fh:
            on_disk = fh.read()
        if on_disk == snapshot:
            return
        import difflib
        diff = '\n'.join(difflib.unified_diff(
            on_disk.splitlines(), snapshot.splitlines(),
            fromfile='pkg/api_surface.txt', tofile='现算', lineterm=''))
        self.fail('公开面和快照不一致。若是有意改面，请跑 '
                  '`python _team/api_surface.py` 更新快照并一起提交：\n' + diff)

    def test_every_public_module_has_all(self):
        import importlib
        naked = []
        for mod_name in MODULES:
            mod = importlib.import_module(mod_name)
            if getattr(mod, '__all__', None) is None:
                naked.append(mod_name)
        self.assertEqual(naked, [], f'这些公开模块没有显式 __all__：{naked}')

    def test_surface_is_not_empty(self):
        snapshot, _ = collect()
        self.assertGreater(surface_count(snapshot), 100,
                           '公开面少于 100 个名字，八成是取数逻辑坏了')


if __name__ == '__main__':
    unittest.main()
