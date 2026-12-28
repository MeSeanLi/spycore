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
    'test_wait_primitives.py', 'test_window_helpers.py', 'test_probe_gone.py',
    'test_find_depth.py', 'test_migration_doc.py', 'test_version_meta.py',
    'test_wait_search_nav.py', 'test_nav_props_live.py',
    'test_action_extras.py', 'test_capture_live.py',
    'test_window_entry_and_filter.py', 'test_window_entry_live.py',
    'test_physical_coords.py', 'test_semantics_028.py', 'test_deadline_028.py',
    'test_events_offline.py', 'test_events_live.py',
    'test_template_match.py', 'test_template_live.py',
    'test_roster_cached_live.py', 'test_root_children_retry.py', 'test_dpi_fastpath.py',
    'test_typelib_vendor.py', 'test_invalid_arg_retry.py', 'test_wait_dead_element.py',
    'test_rect_win32_live.py', 'test_api_surface.py', 'api_surface_util.py',
    'test_typelib_cache.py', 'test_lazy_entry.py',
    'test_examples_run.py', 'test_api_docs_coverage.py',
    'test_diag.py',
    'test_stale_hwnd_destroy.py', 'test_readme_counts.py',
    'test_v110_verify_fields.py', 'test_v110_verify_live.py',
    '__init__.py'
)



robocopy "$src\spycore" "$dst\spycore" /MIR /NFL /NDL /NJH /NJS /XD __pycache__ | Out-Null
Copy-Item "$src\pyproject.toml" "$dst\pyproject.toml" -Force
# CI 工作流：发布仓库要能自己在 GitHub 上跑门禁（0.2.28 起）
New-Item -ItemType Directory -Force -Path "$dst\.github\workflows" | Out-Null
Copy-Item "$src\.github\workflows\tests.yml" "$dst\.github\workflows\tests.yml" -Force
Copy-Item "$src\MANIFEST.in" "$dst\MANIFEST.in" -Force
# 可直接运行的示例：sdist 与仓库都要有（README「直接能跑的示例」章）
robocopy "$src\examples" "$dst\examples" *.py /NFL /NDL /NJH /NJS /XX | Out-Null
Copy-Item "$src\pkg\README.md" "$dst\README.md" -Force
Copy-Item "$src\pkg\MIGRATION.md" "$dst\MIGRATION.md" -Force
New-Item -ItemType Directory -Force -Path "$dst\pkg" | Out-Null
Copy-Item "$src\pkg\README.md" "$dst\pkg\README.md" -Force
Copy-Item "$src\pkg\examples\demo.py" "$dst\examples\demo.py" -Force
Copy-Item "$src\pkg\MIGRATION.md" "$dst\pkg\MIGRATION.md" -Force
Copy-Item "$src\pkg\api_surface.txt" "$dst\pkg\api_surface.txt" -Force
Copy-Item "$src\pkg\API.md" "$dst\pkg\API.md" -Force
Copy-Item "$src\bench\bench_ab.py" "$dst\bench\bench_ab.py" -Force
Copy-Item "$src\bench\api_ab.py" "$dst\bench\api_ab.py" -Force
Copy-Item "$src\bench\api_ab_sameproc.py" "$dst\bench\api_ab_sameproc.py" -Force
Copy-Item "$src\bench\api_tour.py" "$dst\bench\api_tour.py" -Force
Copy-Item "$src\bench\live_cache_check.py" "$dst\bench\live_cache_check.py" -Force
Copy-Item "$src\bench\action_target.ps1" "$dst\bench\action_target.ps1" -Force
Copy-Item "$src\bench\action_latency.py" "$dst\bench\action_latency.py" -Force
Copy-Item "$src\bench\scenarios.py" "$dst\bench\scenarios.py" -Force
Copy-Item "$src\bench\events_probe.py" "$dst\bench\events_probe.py" -Force
Copy-Item "$src\bench\template_probe.py" "$dst\bench\template_probe.py" -Force
Copy-Item "$src\bench\bulk_target.ps1" "$dst\bench\bulk_target.ps1" -Force
Copy-Item "$src\bench\find_cached_ab.py" "$dst\bench\find_cached_ab.py" -Force
Copy-Item "$src\bench\root_roster_ab.py" "$dst\bench\root_roster_ab.py" -Force
Copy-Item "$src\bench\batch_props_ab.py" "$dst\bench\batch_props_ab.py" -Force
Copy-Item "$src\bench\children_ab.py" "$dst\bench\children_ab.py" -Force
Copy-Item "$src\bench\mixed_scale_branch.py" "$dst\bench\mixed_scale_branch.py" -Force
Copy-Item "$src\bench\find_first_probe.py" "$dst\bench\find_first_probe.py" -Force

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

# --- 版本一致性守卫（2026-12-26 加）：源树与发布树的 pyproject 版本必须一致，
#     否则会发布出「代码是 0.2.14、元数据写 0.2.13」的错版（0.2.14 首推踩过这个坑）。
$srcVer = (Select-String -Path "$src\pyproject.toml" -Pattern '^version').Line.Trim()
$dstVer = (Select-String -Path "$dst\pyproject.toml" -Pattern '^version').Line.Trim()
if ($srcVer -ne $dstVer) {
    throw "版本不一致：源 $srcVer / 发布树 $dstVer（同步未完成，禁止发布）"
}
Write-Host "版本一致：$srcVer"
# 注：版本守卫在复制之后跑，用来确认「源已升版且确实同步过去」，不是拦截复制。
