# -*- coding: utf-8 -*-
"""示例能直接跑：`examples/*.py` 每一个都必须 exit 0 并打出 OK。

1.0 门槛 2 是「每个公开 API 有文档和可跑示例」。文档好写，**能跑**才难 ——
示例腐烂得比代码快，所以把它塞进门禁：任何一个示例抛异常、或依赖了不存在的
环境而没走 SKIP 分支，这里就红。

示例自己负责降级：缺靶窗就打印 SKIP 再 exit 0，所以这个测试不需要额外准备环境
（门禁本来就会起两个靶窗）。
"""
import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / 'examples'
LEGACY = ROOT / 'pkg' / 'examples'      # README「30 秒上手」引用的那个 demo


def _all_examples() -> list[Path]:
    return sorted(EXAMPLES.glob('*.py')) + sorted(LEGACY.glob('*.py'))


class ExampleTests(unittest.TestCase):
    def test_examples_dir_exists(self):
        self.assertTrue(EXAMPLES.is_dir(), EXAMPLES)
        scripts = sorted(EXAMPLES.glob('*.py'))
        self.assertGreaterEqual(len(scripts), 8, [p.name for p in scripts])

    def test_every_example_runs(self):
        env = dict(os.environ)
        env['PYTHONPATH'] = str(ROOT)
        env['PYTHONUTF8'] = '1'
        env['PYTHONIOENCODING'] = 'utf-8'
        for script in _all_examples():
            with self.subTest(example=script.name):
                done = subprocess.run([sys.executable, str(script)],
                                      capture_output=True, text=True, encoding='utf-8',
                                      errors='replace', timeout=300, cwd=str(ROOT), env=env)
                self.assertEqual(done.returncode, 0,
                                 f'{script.name} 退出码 {done.returncode}\n'
                                 f'stdout:\n{done.stdout}\nstderr:\n{done.stderr[-2000:]}')
                self.assertIn('OK', done.stdout, f'{script.name} 没打出 OK')
                self.assertNotIn('Traceback', done.stderr, script.name)

    def test_examples_listed_in_readme(self):
        """README 里必须真的把每个示例列出来，别让「有示例」停在目录里。"""
        readme = (ROOT / 'pkg' / 'README.md').read_text(encoding='utf-8')
        for script in _all_examples():
            with self.subTest(example=script.name):
                self.assertIn(script.name, readme, f'README 没提 {script.name}')


if __name__ == '__main__':
    unittest.main()
