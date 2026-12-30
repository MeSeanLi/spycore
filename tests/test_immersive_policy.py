"""沉浸矩形策略对象：缓存命中 / TTL / 命中点守门 / 降级回放。

纯几何判据（band 区间、撒谎阈值、并集、离群剔除）由
``test_hint_placement`` 回放探针实测数据；这里只钉策略对象的**编排与时序**。
"""
import unittest
from types import SimpleNamespace

from spycore.live_access import ImmersiveRegionPolicy

SCREEN_PX = 1920 * 1040
LIAR = (0, 0, 1920, 1040)          # 开始菜单 CoreWindow 撒谎报整屏
MENU = (48, 400, 648, 1040)        # 可见菜单本体
SEARCH = (48, 400, 832, 1080)      # 隐藏搜索面板（叠在菜单上的隐形层）
KEY = ('hwnd', 42)


def _ctl(rect, cls='', children=()):
    """与 :class:`spycore.uiapp.element.Element` 同形的桩：``rect`` 已归一。"""
    return SimpleNamespace(class_name=cls, rect=tuple(rect),
                           children=lambda cached=False: list(children))


def _root(children=(), rect=LIAR, cls='Windows.UI.Core.CoreWindow'):
    """带下钻计数的沉浸 root；children 是 (rect, cls) 列表。"""
    kid_objs = [_ctl(r, c) for r, c in children]
    calls = [0]

    def get_children(cached=False):          # noqa: ARG001 - 与 Element 同签名
        calls[0] += 1
        return list(kid_objs)

    root = SimpleNamespace(class_name=cls, rect=tuple(rect),
                           children=get_children)
    return root, calls


class ImmersivePolicyTest(unittest.TestCase):

    def test_non_immersive_root_returns_none(self):
        root, calls = _root(cls='')
        policy = ImmersiveRegionPolicy()
        self.assertIsNone(policy.region_for(root, 0, KEY, 300, 600, SCREEN_PX))
        self.assertEqual(calls[0], 0)

    def test_zero_screen_area_returns_none(self):
        root, calls = _root()
        policy = ImmersiveRegionPolicy()
        self.assertIsNone(policy.region_for(root, 0, KEY, 300, 600, 0))
        self.assertEqual(calls[0], 0)

    def test_honest_rect_short_circuits_without_drill(self):
        honest = (100, 100, 400, 300)
        root, calls = _root(rect=honest)
        policy = ImmersiveRegionPolicy()
        got = policy.region_for(root, 0, KEY, 200, 200, SCREEN_PX)
        self.assertEqual(got, honest)
        self.assertEqual(calls[0], 0)      # 诚实矩形：AC 实测路径零下钻

    def test_lying_rect_refined_and_cached(self):
        root, calls = _root(children=[(MENU, ''), (SEARCH, '')])
        policy = ImmersiveRegionPolicy()
        first = policy.region_for(root, 0, KEY, 300, 600, SCREEN_PX)
        self.assertEqual(first, MENU)      # 隐形搜索面板被离群剔除
        drilled = calls[0]
        self.assertGreater(drilled, 0)
        again = policy.region_for(root, 0, KEY, 400, 700, SCREEN_PX)
        self.assertEqual(again, MENU)
        self.assertEqual(calls[0], drilled)   # 命中点在缓存矩形内 → 零下钻

    def test_cache_point_outside_refines_again(self):
        root, calls = _root(children=[(MENU, ''), (SEARCH, '')])
        policy = ImmersiveRegionPolicy()
        self.assertEqual(policy.region_for(root, 0, KEY, 300, 600, SCREEN_PX), MENU)
        drilled = calls[0]
        # (900,600) 在被剔的隐形延伸区里，缓存矩形不含此点 → 守门失效，重钻
        self.assertEqual(policy.region_for(root, 0, KEY, 900, 600, SCREEN_PX), MENU)
        self.assertGreater(calls[0], drilled)

    def test_ttl_expiry_refines_again(self):
        root, calls = _root(children=[(MENU, ''), (SEARCH, '')])
        now = [100.0]
        policy = ImmersiveRegionPolicy(ttl=5.0, clock=lambda: now[0])
        self.assertEqual(policy.region_for(root, 0, KEY, 300, 600, SCREEN_PX), MENU)
        drilled = calls[0]
        now[0] += 6.0                     # 超过 TTL
        self.assertEqual(policy.region_for(root, 0, KEY, 300, 600, SCREEN_PX), MENU)
        self.assertGreater(calls[0], drilled)

    def test_refine_failure_falls_back_to_lying_rect(self):
        root, calls = _root(children=[])
        policy = ImmersiveRegionPolicy()
        self.assertEqual(policy.region_for(root, 0, KEY, 300, 600, SCREEN_PX), LIAR)
        self.assertGreater(calls[0], 0)
        self.assertEqual(policy._cache, {})   # 精化失败不落缓存

    def test_no_root_key_never_caches(self):
        root, calls = _root(children=[(MENU, ''), (SEARCH, '')])
        policy = ImmersiveRegionPolicy()
        self.assertEqual(policy.region_for(root, 0, (), 300, 600, SCREEN_PX), MENU)
        first = calls[0]
        self.assertEqual(policy.region_for(root, 0, (), 300, 600, SCREEN_PX), MENU)
        self.assertGreater(calls[0], first)
        self.assertEqual(policy._cache, {})

    # ── R3 跨屏回归（V131）─────────────────────────────────────────────
    def test_empty_rid_sentinel_never_caches(self):
        """B-5：('rid',()) 是 _rid 失败哨兵，不是身份，不可写缓存。"""
        root, calls = _root(children=[(MENU, ''), (SEARCH, '')])
        policy = ImmersiveRegionPolicy()
        key = ('rid', ())
        self.assertEqual(policy.region_for(root, 0, key, 300, 600, SCREEN_PX), MENU)
        self.assertEqual(policy._cache, {})

    def test_lying_rect_position_change_forces_refine(self):
        """案 D 核心：同 hwnd、TTL 内撒谎 rect 换位 → 旧精化作废重钻。"""
        left = (0, 0, 1920, 1040)
        right = (1920, 0, 3840, 1040)     # 同面积，只换位置
        root_a, calls_a = _root(children=[(MENU, '')], rect=left)
        root_b, calls_b = _root(children=[(MENU, '')], rect=right)
        policy = ImmersiveRegionPolicy()
        self.assertEqual(policy.region_for(root_a, 0, KEY, 300, 600, SCREEN_PX), MENU)
        self.assertGreater(calls_a[0], 0)
        drilled = calls_b[0]
        self.assertEqual(policy.region_for(root_b, 0, KEY, 300, 600, SCREEN_PX), MENU)
        self.assertGreater(calls_b[0], drilled)   # rect 指纹变 → 必须重钻

    def test_same_area_orientation_change_forces_refine(self):
        """豆包 S4：面积相同、宽高互换，只有 rect 指纹能区分。"""
        basis = 1920 * 1080
        landscape = (0, 0, 1920, 1080)
        portrait = (0, 0, 1080, 1920)     # 与 landscape 面积全同
        root_a, calls_a = _root(children=[(MENU, '')], rect=landscape)
        root_b, calls_b = _root(children=[(MENU, '')], rect=portrait)
        policy = ImmersiveRegionPolicy()
        self.assertEqual(policy.region_for(root_a, 0, KEY, 300, 600, basis), MENU)
        drilled = calls_b[0]
        self.assertEqual(policy.region_for(root_b, 0, KEY, 300, 600, basis), MENU)
        self.assertGreater(calls_b[0], drilled)

    def test_monitor_basis_rescues_dual_screen_liar(self):
        """豆包 S2：判据基准按 root 所属显示器，双屏下撒谎不再被漏判。"""
        virtual = 3840 * 1080              # 双屏虚拟屏总面积
        monitor = 1920 * 1080              # 单块显示器面积
        right_screen = (1920, 0, 3840, 1080)
        panel = (1968, 400, 2568, 1040)

        # 旧口径（虚拟屏基准）：单屏矩形占 50% < 0.55 → 判诚实、零下钻
        root_old, calls_old = _root(children=[(panel, '')], rect=right_screen)
        old = ImmersiveRegionPolicy(monitor_area_fn=lambda hwnd: 0)
        self.assertEqual(old.region_for(root_old, 1, KEY, 2100, 600, virtual),
                         right_screen)
        self.assertEqual(calls_old[0], 0)

        # 新口径（显示器基准）：占 100% > 0.55 → 判撒谎、下钻到真实面板
        root_new, calls_new = _root(children=[(panel, '')], rect=right_screen)
        new = ImmersiveRegionPolicy(monitor_area_fn=lambda hwnd: monitor)
        self.assertEqual(new.region_for(root_new, 1, KEY, 2100, 600, virtual),
                         panel)
        self.assertGreater(calls_new[0], 0)

    def test_b3_process_generation_change_forces_refine(self):
        """B-3：同 hwnd + 同撒谎 rect + TTL 内，进程代次变了 → 必重钻。

        RDP 重连/热插拔/explorer 重启会让 hwnd 数值落到另一个进程；
        rect 与 RuntimeId 都不变，只有 (pid, creation) 能区分代次。
        """
        gen = [100]                        # 当前进程代次
        root_a, calls_a = _root(children=[(MENU, '')])
        root_b, calls_b = _root(children=[(MENU, '')])
        policy = ImmersiveRegionPolicy(identity_fn=lambda hwnd: gen[0])

        # 第一次：代次 100 建立缓存
        self.assertEqual(policy.region_for(root_a, 42, KEY, 300, 600, SCREEN_PX),
                         MENU)
        self.assertGreater(calls_a[0], 0)
        cached = policy._cache[KEY]
        self.assertEqual(cached[3], 100)

        # 同代次命中：零下钻
        n_same = calls_b[0]
        self.assertEqual(policy.region_for(root_b, 42, KEY, 400, 700, SCREEN_PX),
                         MENU)
        self.assertEqual(calls_b[0], n_same)

        # 进程代次变化（hwnd 复用）：旧精化作废，必须重钻
        gen[0] = 200
        self.assertEqual(policy.region_for(root_b, 42, KEY, 400, 700, SCREEN_PX),
                         MENU)
        self.assertGreater(calls_b[0], n_same)
        self.assertEqual(policy._cache[KEY][3], 200)

    def test_b3_identity_none_keeps_cache_usable(self):
        """代次查询失败（identity=None）时保守回退，缓存仍可用不误伤。"""
        root, calls = _root(children=[(MENU, ''), (SEARCH, '')])
        policy = ImmersiveRegionPolicy(identity_fn=lambda hwnd: None)
        self.assertEqual(policy.region_for(root, 0, KEY, 300, 600, SCREEN_PX), MENU)
        drilled = calls[0]
        self.assertEqual(policy.region_for(root, 0, KEY, 400, 700, SCREEN_PX), MENU)
        self.assertEqual(calls[0], drilled)   # 两次都是 None → 命中，零额外下钻


if __name__ == '__main__':
    unittest.main()
