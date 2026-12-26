# -*- coding: utf-8 -*-
# 批量读取靶：一个 WinForms 窗口，里面塞几百个真 UIA 元素，用来量「整窗取属性」这条路。
# 跑法： powershell.exe -ExecutionPolicy Bypass -File D:\ControlCatcher\bench\bulk_target.ps1
# 关法： 关窗口
#
# 为什么单独做一个：动作靶只有 5 个控件，量不出批量路径的差别。老包读属性是
# 「一个属性一次跨进程往返」，我们有一次 FindAll 带 16 属性的缓存档；差异只在
# 元素多的时候才显形，5 个控件看不出东西。
#
# 结构：BULKROOT 窗口 → 20 个 GroupBox（GRPxx）→ 每个 20 个 Label（Lyy）
# = 窗口+20+400 个元素，深度 3 层，都是标准 WinForms provider，缓存请求能吃下。

Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing

$form = New-Object System.Windows.Forms.Form
$form.Text = 'spycore-bulk-target'
$form.Width = 760
$form.Height = 620
$form.StartPosition = 'Manual'
$form.Left = 120
$form.Top = 80
$form.TopMost = $true

$groups = 20
$itemsPerGroup = 20
$cols = 4

for ($g = 0; $g -lt $groups; $g++) {
    $box = New-Object System.Windows.Forms.GroupBox
    $box.Name = ('GRP{0:d2}' -f $g)
    $box.Text = ('G{0:d2}' -f $g)
    $box.Left = 10 + ([int]($g % $cols)) * 183
    $box.Top = 10 + ([int][math]::Floor($g / $cols)) * 148
    $box.Width = 178
    $box.Height = 142
    for ($i = 0; $i -lt $itemsPerGroup; $i++) {
        $lbl = New-Object System.Windows.Forms.Label
        $lbl.Name = ('L{0:d2}{1:d2}' -f $g, $i)
        $lbl.Text = ('item {0}-{1}' -f $g, $i)
        $lbl.Left = 6
        $lbl.Top = 18 + $i * 6
        $lbl.Width = 160
        $lbl.Height = 14
        $box.Controls.Add($lbl)
    }
    $form.Controls.Add($box)
}

[void]$form.Show()
[System.Windows.Forms.Application]::Run($form)
