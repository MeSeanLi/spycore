# -*- coding: utf-8 -*-
# 单向导出：D:\ControlCatcher（产品仓库，唯一事实源） → D:\spycore（对外发布仓库）
# 只导出包本体与包外可独立运行的东西；产品代码 gcs / dist / manual / _team 一律不进。
# 跑法： powershell -ExecutionPolicy Bypass -File D:\spycore\_sync_from_source.ps1

$ErrorActionPreference = 'Stop'
$src = 'D:\ControlCatcher'
$dst = 'D:\spycore'

# 只带「不 import gcs」的用例：在发布仓库里 PYTHONPATH=D:\spycore 单独跑得通（126 passed）
$tests = @(
    'test_action_convenience.py', 'test_com_worker.py', 'test_pattern_table.py',
    'test_uiapp_core.py', 'test_uiapp_input.py', 'test_uiapp_subtree_cache.py',
    'test_wait_primitives.py', 'test_window_helpers.py', '__init__.py'
)

robocopy "$src\spycore" "$dst\spycore" /MIR /NFL /NDL /NJH /NJS /XD __pycache__ | Out-Null
Copy-Item "$src\pyproject.toml" "$dst\pyproject.toml" -Force
Copy-Item "$src\pkg\README.md" "$dst\README.md" -Force
New-Item -ItemType Directory -Force -Path "$dst\pkg" | Out-Null
Copy-Item "$src\pkg\README.md" "$dst\pkg\README.md" -Force
Copy-Item "$src\pkg\examples\demo.py" "$dst\examples\demo.py" -Force
Copy-Item "$src\bench\bench_ab.py" "$dst\bench\bench_ab.py" -Force
Copy-Item "$src\bench\api_ab.py" "$dst\bench\api_ab.py" -Force
Copy-Item "$src\bench\api_ab_sameproc.py" "$dst\bench\api_ab_sameproc.py" -Force
Copy-Item "$src\bench\api_tour.py" "$dst\bench\api_tour.py" -Force
Copy-Item "$src\bench\live_cache_check.py" "$dst\bench\live_cache_check.py" -Force
Copy-Item "$src\bench\action_target.ps1" "$dst\bench\action_target.ps1" -Force
Copy-Item "$src\bench\action_latency.py" "$dst\bench\action_latency.py" -Force

Get-ChildItem "$dst\tests\*.py" -ErrorAction SilentlyContinue | Remove-Item -Force
foreach ($t in $tests) {
    if (Test-Path "$src\tests\$t") { Copy-Item "$src\tests\$t" "$dst\tests\$t" -Force }
}

# 一致性自检：两边 spycore 的 .py 逐个 SHA256 必须相同
$mine = Get-ChildItem "$dst\spycore" -Recurse -Filter *.py | ForEach-Object {
    $rel = $_.FullName.Substring("$dst\spycore".Length)
    $a = (Get-FileHash $_.FullName -Algorithm SHA256).Hash
    $b = (Get-FileHash "$src\spycore$rel" -Algorithm SHA256 -ErrorAction SilentlyContinue).Hash
    if ($a -ne $b) { "DIFF $rel" }
}
if ($mine) { $mine } else { 'sync ok：spycore 全部 .py 与源码树一致' }

# 冒烟：发布仓库自身可独立跑
$env:PYTHONPATH = $dst
Push-Location $dst
& 'D:\ControlCatcher\.venv\Scripts\python.exe' -m pytest tests -q --no-header -p no:cacheprovider
Pop-Location


