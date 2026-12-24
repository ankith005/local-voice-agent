# Loads the setup window's functions (scripts\setup_window.ps1 and scripts\ui_common.ps1, not
# the window itself) and feeds them a status file, as the installer would write it. Run by
# tests/test_install_progress.py when PowerShell is installed.
# Windows PowerShell 5.1 prints in the old console code page; print UTF-8 like PowerShell 7
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$window = $args[0]
$common = Join-Path (Split-Path $window) 'ui_common.ps1'
foreach ($file in $common, $window) {
    $ast = [System.Management.Automation.Language.Parser]::ParseFile($file, [ref]$null, [ref]$null)
    $funcs = $ast.FindAll({ $args[0] -is [System.Management.Automation.Language.FunctionDefinitionAst] }, $false)
    foreach ($f in $funcs) { Invoke-Expression $f.Extent.Text }
}
function Stub($tag) {
    $o = [pscustomobject]@{ Text = ''; ForeColor = ''; Visible = $true; Checked = $true; Tag = $tag }
    $o | Add-Member -MemberType ScriptMethod -Name Invalidate -Value { }
    return $o
}
function L { Stub @{ Text = '' } }
# the message over the window: remember what it said
function Show-Overlay { $script:Overlay = @{ Title = $args[1]; Text = $args[2]; Buttons = (@($args[3]) | ForEach-Object { $_[0] }) -join '/' } }
function Set-ButtonText($b, $t) { $b.Tag.Text = $t }
$Ink='ink'; $Muted='muted'; $Faint='faint'; $Accent='accent'; $Good='good'; $Warning='warn'; $Bad='bad'; $Middle='.'
$Steps = @('Python', 'Python packages', 'Ollama', 'The AI model', 'Voice files', 'Shortcuts and icon', 'Finishing')
$Weights = @(8, 22, 12, 38, 14, 3, 3)
$Cards = @(@('t1','x1'), @('t2','x2')); $NoteCard = 1; $LinkedIn = 'https://example.com'; $Repair = $false
$Stepper = Stub @{ Kind = 'stepper'; Names = $Steps; States = @($Steps | ForEach-Object { 'todo' }); Phase = 0.0 }
$Bar = Stub @{ Kind = 'bar'; Target = 0.0; Shown = 0.0; Color = 'accent'; Busy = $false; Shine = 0.0 }
$Carousel = Stub @{ Kind = 'carousel'; Cur = $null; Prev = $null; T = 1.0; Index = 0; PrevIndex = 0; Count = 0 }
$script:UiAnimated = @($Stepper, $Bar, $Carousel)
$NowTitle = L; $NowText = L; $Overall = L; $Primary = L; $Secondary = L; $DoneTitle = L; $DoneText = L; $StartupBox = L
$Welcome = L; $Progress = L; $Finished = L
$script:StatusFile = (Join-Path ([IO.Path]::GetTempPath()) 'jarvis-status-test.txt'); Set-Content $script:StatusFile '' -NoNewline
$script:Pos = 0; $script:Partial = ''; $script:Current = 0; $script:Pct = 0; $script:State = 'running'
$script:Warned = @{}; $script:Started = Get-Date; $script:CardShownAt = Get-Date

function Say($text) { [IO.File]::AppendAllText($script:StatusFile, $text) }
Say "STEP`t1`tPython`nOK`tPython ready`nSTEP`t2`tPython packages (the first"
Read-Status
"after part 1: current=$($script:Current) partial='$($script:Partial)' states=$($Stepper.Tag.States -join ',') title=$($NowTitle.Text)"
Say " time)`nSUB`t12 of 56 packages, downloading`nPCT`t40`n"
Read-Status; Set-Bar
"after part 2: current=$($script:Current) title=$($NowTitle.Text) sub=$($NowText.Text) percent=$([int]$script:Percent) target=$([int]$Bar.Tag.Target) busy=$($Bar.Tag.Busy)"
for ($i = 0; $i -lt 30; $i++) { Step-Animations 0.033 }
"animated: shown=$([int]$Bar.Tag.Shown) phase>0=$($Stepper.Tag.Phase -gt 0)"
Say "OK`tpackages installed`nSTEP`t5`tVoice files`nWARN`tvoice files did not download`nSTEP`t6`tShortcuts`nINFO`tGood news`n"
Read-Status
"after part 3: states=$($Stepper.Tag.States -join ',') card=$($Carousel.Tag.Cur.Text) pinned=$($script:Pinned)"
Show-Card 1
"note card: title=$($Carousel.Tag.Cur.Title) link=$($Carousel.Tag.Cur.Link) t=$($Carousel.Tag.T) prev=$($Carousel.Tag.Prev.Text)"
for ($i = 0; $i -lt 20; $i++) { Step-Animations 0.033 }
"slid: t=$($Carousel.Tag.T)"
Say "DONE`tJarvis is installed`n"
Read-Status
"done: state=$($script:State) title=$($DoneTitle.Text) states=$($Stepper.Tag.States -join ',') finished=$($Finished.Visible) progress=$($Progress.Visible) percent=$([int]$script:Percent) busy=$($Bar.Tag.Busy) text=$($DoneText.Text)"
# a failure run
$script:State = 'running'; $script:Pos = 0; $script:Partial = ''; Set-Content $script:StatusFile '' -NoNewline
Say ([char]0xFEFF + "STEP`t2`tPython packages`nFAIL`tno internet connection. Connect and run Install Jarvis again.`n")
Read-Status
"failed: state=$($script:State) title=$($NowTitle.Text) why=$($Carousel.Tag.Cur.Text) s2=$($Stepper.Tag.States[1]) primary=$($Primary.Tag.Text) visible=$($Primary.Visible) secondary=$($Secondary.Tag.Text)"
"offline: title=$($script:Overlay.Title) buttons=$($script:Overlay.Buttons)"
foreach ($when in 'install', 'repair', 'clean') { Show-Offline $when; "offline $($when): buttons=$($script:Overlay.Buttons) text=$($script:Overlay.Text)" }
# repair: choosing Clean reinstall shows the reset box and renames the button
$Repair = $true; $InstallButton = L; $ResetBox = L; $ResetBox.Visible = $false
$FixChoice = Stub @{ Kind = 'choice'; Selected = $true; Group = @(); OnSelect = $null }
$CleanChoice = Stub @{ Kind = 'choice'; Selected = $false; Group = @(); OnSelect = $null }
Set-ChoiceGroup @($FixChoice, $CleanChoice)
$onChoice = { param($chosen) $clean = ($chosen -eq $CleanChoice); $ResetBox.Visible = $clean; Set-ButtonText $InstallButton $(if ($clean) { 'Reinstall' } else { 'Repair' }) }
$FixChoice.Tag.OnSelect = $onChoice; $CleanChoice.Tag.OnSelect = $onChoice
Select-Choice $CleanChoice
"clean chosen: fix=$($FixChoice.Tag.Selected) clean=$($CleanChoice.Tag.Selected) reset=$($ResetBox.Visible) button=$($InstallButton.Tag.Text) is-clean=$(Is-Clean)"
Select-Choice $FixChoice
"fix chosen: clean=$($CleanChoice.Tag.Selected) reset=$($ResetBox.Visible) button=$($InstallButton.Tag.Text) is-clean=$(Is-Clean)"
