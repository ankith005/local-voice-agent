# Loads the uninstall window's functions (not the window) and runs the uninstall with the real
# steps swapped for fakes, for each set of choices. Run by tests/test_install_progress.py.
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$window = $args[0]
$common = Join-Path (Split-Path $window) 'ui_common.ps1'
foreach ($file in $common, $window) {
    $ast = [System.Management.Automation.Language.Parser]::ParseFile($file, [ref]$null, [ref]$null)
    $funcs = $ast.FindAll({ $args[0] -is [System.Management.Automation.Language.FunctionDefinitionAst] }, $false)
    foreach ($f in $funcs) { Invoke-Expression $f.Extent.Text }
}
function Stub($tag) {
    $o = [pscustomobject]@{ Text = ''; ForeColor = ''; Visible = $true; Checked = $false; Enabled = $true; Tag = $tag }
    $o | Add-Member -MemberType ScriptMethod -Name Invalidate -Value { }
    return $o
}
$Good='good'; $Accent='accent'
$Steps = @('Stop Jarvis', 'Shortcuts', 'Settings > Apps', 'The AI model', 'A copy of your settings', 'The Jarvis folder')
$Root = 'C:\Users\you\Apps\Jarvis'; $Model = 'qwen3.5:4b'; $OllamaExe = 'ollama.exe'; $CanDelete = $true
$Settings = @('config.local.yaml')
$script:did = @()
function Pump { }
function Stop-Jarvis { $script:did += 'stop' }
function Remove-Shortcuts { $script:did += 'links' }
function Delete-Folder { $script:did += 'folder'; return $true }
function Remove-Item { $script:did += 'registry' }
function Copy-Item { $script:did += 'copy' }
function New-Item { }
function Remove-Model { $script:did += 'model'; return $true }
function Join-Path($a, $b) { "$a\$b" }
foreach ($case in @(@{ folder = $true; backup = $true; model = $false }, @{ folder = $false; backup = $true; model = $true })) {
    $script:did = @()
    $Stepper = Stub @{ Kind = 'stepper'; Names = $Steps; States = @($Steps | ForEach-Object { 'todo' }); Phase = 0.0 }
    $Bar = Stub @{ Kind = 'bar'; Target = 0.0; Shown = 0.0; Color = 'accent'; Busy = $false; Shine = 0.0 }
    $WorkText = Stub @{}; $ByeText = Stub @{}; $Confirm = Stub @{}; $Working = Stub @{}; $Goodbye = Stub @{}
    $FolderBox = Stub @{}; $FolderBox.Checked = $case.folder
    $BackupBox = Stub @{}; $BackupBox.Checked = $case.backup
    $ModelBox = Stub @{}; $ModelBox.Checked = $case.model
    Start-Uninstall
    "case folder=$($case.folder) model=$($case.model): states=$($Stepper.Tag.States -join ',') did=$($script:did -join ',') bar=$([int]$Bar.Tag.Target) goodbye=$($Goodbye.Visible) text=$($ByeText.Text)"
}
