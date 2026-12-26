"""`spycore.__version__` 的来源优先级（0.2.21）。

真实事故（2026-12-26）：干净 venv 里装的是 0.2.20 轮子，但从源码目录起进程时，
`__version__` 报 **0.2.18** —— cwd 里残留的 `spycore.egg-info`（上一次构建写的）
以「当前目录」的形式混进 `sys.path`，被 `importlib.metadata` 当成一个发行版先找到。

所以规则写死：**有 `*.dist-info` 就听 dist-info，只有 egg-info 才退回去。**
"""
import importlib.metadata as md

import pytest

import spycore


class FakeDist:
    def __init__(self, version, path):
        self.version = version
        self._path = path


@pytest.fixture(autouse=True)
def clear_cache():
    spycore.__dict__.pop('__version__', None)
    yield
    spycore.__dict__.pop('__version__', None)


def patch(monkeypatch, dists):
    calls = []

    def fake_distributions(**kwargs):
        calls.append(kwargs)
        return iter(dists)

    monkeypatch.setattr(md, 'distributions', fake_distributions)
    return calls


def test_prefers_dist_info_over_egg_info(monkeypatch):
    patch(monkeypatch, [FakeDist('0.2.18', 'spycore.egg-info'),
                        FakeDist('0.2.20', r'D:\x\site-packages\spycore-0.2.20.dist-info')])
    assert spycore.__version__ == '0.2.20'


def test_falls_back_to_egg_info_when_alone(monkeypatch):
    patch(monkeypatch, [FakeDist('0.3.0.dev0', 'spycore.egg-info')])
    assert spycore.__version__ == '0.3.0.dev0'


def test_source_tree_without_metadata(monkeypatch):
    patch(monkeypatch, [])
    assert spycore.__version__ == '0.0.0+source'


def test_computed_once(monkeypatch):
    calls = patch(monkeypatch, [FakeDist('1.0.0', 'spycore-1.0.0.dist-info')])
    assert spycore.__version__ == '1.0.0'
    assert spycore.__version__ == '1.0.0'
    assert len(calls) == 1               # 第二次走 globals，不再查元数据


def test_dunder_dir_still_lists_version():
    assert '__version__' in dir(spycore)
    assert '__version__' in spycore.__all__
