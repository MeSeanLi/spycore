# -*- coding: utf-8 -*-
# 动作层基准靶：一个 WinForms 窗口，控件都是真 UIA 元素，且「动作是否真的生效」可验证。
# 跑法： powershell.exe -ExecutionPolicy Bypass -File D:\ControlCatcher\bench\action_target.ps1
# 关法： 关窗口，或 powershell Get-Process | Where MainWindowTitle -eq 'spycore-action-target'
#
# 控件约定（AutomationId / Name）：
#   lblCount  COUNT   —— 文本是「点击次数」，每次点 BTN +1
#   btnCount  BTN     —— 按钮，点一次 lblCount+1
#   chkFlag   CHK     —— 复选框，TogglePattern
#   txtBox    EDT     —— 文本框，ValuePattern.SetValue

Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing

$form = New-Object System.Windows.Forms.Form
$form.Text = 'spycore-action-target'
$form.Width = 420
$form.Height = 220
$form.StartPosition = 'Manual'
$form.Left = 60
$form.Top = 60
$form.TopMost = $true

$lbl = New-Object System.Windows.Forms.Label
$lbl.Name = 'COUNT'
$lbl.Text = '0'
$lbl.Left = 20
$lbl.Top = 20
$lbl.Width = 200
$lbl.Height = 24
$form.Controls.Add($lbl)

$script:count = 0

$btn = New-Object System.Windows.Forms.Button
$btn.Name = 'BTN'
$btn.Text = 'BTN'
$btn.Left = 20
$btn.Top = 56
$btn.Width = 160
$btn.Height = 32
$btn.add_Click({
    $script:count++
    $lbl.Text = [string]$script:count
})
$form.Controls.Add($btn)

$chk = New-Object System.Windows.Forms.CheckBox
$chk.Name = 'CHK'
$chk.Text = 'CHK'
$chk.Left = 20
$chk.Top = 100
$chk.Width = 160
$chk.Height = 24
$form.Controls.Add($chk)

$txt = New-Object System.Windows.Forms.TextBox
$txt.Name = 'EDT'
$txt.Text = ''
$txt.Left = 20
$txt.Top = 132
$txt.Width = 340
$form.Controls.Add($txt)

[void]$form.Show()
[System.Windows.Forms.Application]::Run($form)
