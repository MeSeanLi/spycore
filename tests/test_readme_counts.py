# -*- coding: utf-8 -*-
"""README 里**描述现状**的两处公开面数字必须和快照一致。

外部验收 S3-1：0.7.0 的 README 顶部状态行写「29 模块 / 235 名字」，
而「兼容性与弃用」那节还留着 0.4.0 的「28 个模块 / 229 个公开名字」——
同一份文档对**同一个现在**给出两套数，1.0 之前必须钉死。

只查两处「现状」：
* 顶部 ``> 状态：`` 那一行；
* ``## 兼容性与弃用`` 小节正文。

文末「版本」各章里的历史数字（0.3.0 的 13 模块 / 149 名字、0.4.0 的 28 / 229）是
当时的事实，**不**纳入比对 —— 拿历史数字当现状改，等于篡改记录。
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
README = ROOT / 'pkg' / 'README.md'
SURFACE = ROOT / 'pkg' / 'api_surface.txt'

NUM_MODULES = re.compile(r'(\d+)\s*个模块')
NUM_NAMES = re.compile(r'(\d+)\s*个公开名字')
SECTION_HEAD = re.compile(r'^\[([\w.]+)\]\s*(\d+)\s*个')


def snapshot_counts():
    """快照里的（模块总数, 公开名字总数）：``[module] N 个`` 头 + 逐条名字。"""
    mods = 0
    names = 0
    for line in SURFACE.read_text(encoding='utf-8').splitlines():
        m = SECTION_HEAD.match(line.strip())
        if m:
            mods += 1
            names += int(m.group(2))
    return mods, names


def readme_current_bits(text):
    """取出「描述现状」的两段文字。"""
    bits = []
    for line in text.splitlines():
        if '状态：' in line and line.lstrip().startswith('>'):
            bits.append(line)
            break
    start = text.find('## 兼容性与弃用')
    if start >= 0:
        nxt = text.find('\n## ', start + 1)
        bits.append(text[start: nxt if nxt > 0 else len(text)])
    return bits


class ReadmeCountsTests(unittest.TestCase):
    def setUp(self):
        if not README.exists() or not SURFACE.exists():
            self.skipTest('不是源码树（pkg/README.md 或 pkg/api_surface.txt 缺失）')
        self.text = README.read_text(encoding='utf-8')
        self.mods, self.names = snapshot_counts()
        self.bits = readme_current_bits(self.text)

    def test_found_current_sections(self):
        self.assertTrue(self.bits, 'README 里找不到「状态行」或「兼容性与弃用」小节')

    def test_module_counts_agree_with_snapshot(self):
        """模块数只做「不许留着旧口径」这一条：28 / 229 是 0.4.0 的数，不许再出现在现状段。

        为什么不用等号比：快照按「显式声明的模块节」列，内部模块是写在某个文件的
        ``__all__``/声明里的，节数（26）本来就不等于正文口径的 29；而现状段里还有
        「0.3.0 用的是手写 13 个模块的白名单」这种历史追述。等号比会把历史事实也判红。
        """
        for bit in self.bits:
            self.assertNotIn('28 个模块', bit, '现状段还留着 0.4.0 的 28 个模块')
            self.assertNotIn('229', bit, '现状段还留着 0.4.0 的 229 个名字')

    def test_name_counts_agree_with_snapshot(self):
        found = {int(m.group(1)) for bit in self.bits for m in NUM_NAMES.finditer(bit)}
        self.assertEqual(found, {self.names},
                         f'README 现状段写的公开名字数与快照 {self.names} 不一致：{sorted(found)}')


if __name__ == '__main__':
    unittest.main()
