param([Parameter(Mandatory=$true)][string]$Ini,[bool]$PreviouslyEnabled,[scriptblock]$Apply)
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
[Windows.Forms.Application]::EnableVisualStyles()

$settings=@{}
if ([IO.File]::Exists($Ini)) {
    $section=''
    foreach ($line in Get-Content -LiteralPath $Ini) {
        if ($line -match '^\[(\w+)\]\s*$') { $section=$Matches[1] }
        elseif ($line -match '^\s*(\w+)\s*=\s*(-?\d{1,5})\s*$') {
            $settings["$section/$($Matches[1])"]=[int]$Matches[2]
        }
    }
}
function Value($Key,$Default,$Min,$Max) {
    if (!$settings.ContainsKey($Key)) { return $Default }
    return [Math]::Max($Min,[Math]::Min($Max,$settings[$Key]))
}
$form=[Windows.Forms.Form]::new()
$form.Text='女王之愿 · 体验设置'
$form.ClientSize=[Drawing.Size]::new(480,248)
$form.StartPosition='CenterScreen'
$form.FormBorderStyle='FixedDialog'
$form.MaximizeBox=$false
$form.MinimizeBox=$false
$form.Font=[Drawing.Font]::new('Microsoft YaHei UI',10)

function AddNumber($Caption,$Y,$Key,$Min) {
    $label=[Windows.Forms.Label]::new()
    $label.Text=$Caption
    $label.AutoSize=$true
    $label.Location=[Drawing.Point]::new(22,$Y+3)
    $form.Controls.Add($label)
    $number=[Windows.Forms.NumericUpDown]::new()
    $number.Minimum=$Min
    $number.Maximum=300
    $number.Increment=10
    $number.Value=(Value $Key 100 $Min 300)
    $number.Location=[Drawing.Point]::new(382,$Y)
    $number.Width=74
    $form.Controls.Add($number)
    return $number
}
function AddCheck($Caption,$Y,$Key) {
    $box=[Windows.Forms.CheckBox]::new()
    $box.Text=$Caption
    $box.AutoSize=$true
    $box.Location=[Drawing.Point]::new(22,$Y)
    $box.Checked=(Value $Key ([int]$PreviouslyEnabled) 0 1) -eq 1
    $form.Controls.Add($box)
    return $box
}
$movement=AddNumber '探索移动速度（%）' 20 'Movement/Percent' 50
$font=AddNumber '汉化文字大小（%）' 58 'Font/Percent' 100
$markers=AddCheck '在可交互物上显示图标' 99 'World/InteractionIcons'
$camera=AddCheck '镜头自动跟随移动中的角色' 131 'World/FollowCharacter'
$note=[Windows.Forms.Label]::new()
$note.Text='应用后重新启动游戏。固定界面的文字会自动适配空间。'
$note.Size=[Drawing.Size]::new(436,40)
$note.Location=[Drawing.Point]::new(22,166)
$form.Controls.Add($note)
$save=[Windows.Forms.Button]::new()
$save.Text='应用'
$save.Location=[Drawing.Point]::new(302,209)
$form.Controls.Add($save)
$form.AcceptButton=$save
$cancel=[Windows.Forms.Button]::new()
$cancel.Text='关闭'
$cancel.DialogResult='Cancel'
$cancel.Location=[Drawing.Point]::new(381,209)
$form.Controls.Add($cancel)
$form.CancelButton=$cancel
$restore=[Windows.Forms.Button]::new()
$restore.Text='恢复默认'
$restore.Size=[Drawing.Size]::new(98,25)
$restore.Location=[Drawing.Point]::new(22,209)
$form.Controls.Add($restore)
$save.Add_Click({
    try {
        $note.Text=& $Apply ([int]$movement.Value) ([int]$font.Value) $markers.Checked $camera.Checked
    } catch { $note.Text=$_.Exception.Message }
})
$restore.Add_Click({
    try {
        $note.Text=& $Apply 100 100 $false $false
        $movement.Value=100
        $font.Value=100
        $markers.Checked=$false
        $camera.Checked=$false
    } catch { $note.Text=$_.Exception.Message }
})
try { [void]$form.ShowDialog() } finally { $form.Dispose() }
