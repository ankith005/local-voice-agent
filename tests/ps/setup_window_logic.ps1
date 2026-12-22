# Loads setup_window.ps1's functions (not its window) and feeds them a status file, as the
# installer would write it. Run by tests/test_install_progress.py when PowerShell is installed.
# Windows PowerShell 5.1 prints in the old console code page; print UTF-8 like PowerShell 7
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$path = $args[0]
$ast = [System.Management.Automation.Language.Parser]::ParseFile($path, [ref]$null, [ref]$null)
$funcs = $ast.FindAll({ $args[0] -is [System.Management.Automation.Language.FunctionDefinitionAst] }, $false)
foreach ($f in $funcs) { if ($f.Name -notin 'Has-WindowsForms','Font','Rgb','New-Button','Add-Label') { Invoke-Expression $f.Extent.Text } }
function P($x, $y) { "$x,$y" }
function L { [pscustomobject]@{ Text = ''; ForeColor = ''; Visible = $true; Location = ''; Width = 0; BackColor = '' } }
$Ink='ink'; $Muted='muted'; $Accent='accent'; $Good='good'; $Warning='warn'; $Bad='bad'
$Tick = [string][char]0x2713; $Cross = [string][char]0x2715; $Dot = [string][char]0x25CB; $Bullet='*'; $Middle='.'
$Spin = @('a','b','c','d')
$Steps = @('Python', 'Python packages', 'Ollama', 'The AI model', 'Voice files', 'Shortcuts and icon', 'Finishing')
$Weights = @(8, 22, 12, 38, 14, 3, 3)
$Cards = @(@('t1','x1'), @('t2','x2'))
$StepGlyphs = 1..7 | ForEach-Object { L }; $StepNames = 1..7 | ForEach-Object { L }
$NowTitle = L; $NowText = L; $CardTitle = L; $CardText = L; $CardDots = L; $Overall = L; $Primary = L; $Secondary = L
$FillBar = L; $TrackBar = [pscustomobject]@{ ClientSize = [pscustomobject]@{ Width = 468 } }
$script:StatusFile = (Join-Path ([IO.Path]::GetTempPath()) 'jarvis-status-test.txt'); Set-Content $script:StatusFile '' -NoNewline
$script:Pos = 0; $script:Partial = ''; $script:Current = 0; $script:Pct = 0; $script:State = 'running'
$script:Warned = @{}; $script:Started = Get-Date; $script:CardShownAt = Get-Date

function Say($text) { [IO.File]::AppendAllText($script:StatusFile, $text) }
Say "STEP`t1`tPython`nOK`tPython ready`nSTEP`t2`tPython packages (the first"
Read-Status
"after part 1: current=$($script:Current) partial='$($script:Partial)' glyph1=$($StepGlyphs[0].Text) title=$($NowTitle.Text)"
Say " time)`nSUB`t12 of 56 packages, downloading`nPCT`t40`n"
Read-Status; Set-Bar
"after part 2: current=$($script:Current) title=$($NowTitle.Text) sub=$($NowText.Text) bar=$($FillBar.Width) overall=$($Overall.Text)"
Say "OK`tpackages installed`nSTEP`t5`tVoice files`nWARN`tvoice files did not download`nSTEP`t6`tShortcuts`nINFO`tGood news`n"
Read-Status
"after part 3: g2=$($StepGlyphs[1].Text) g5=$($StepGlyphs[4].Text) card=$($CardText.Text) pinned=$($script:Pinned)"
Say "DONE`tJarvis is installed`n"
Read-Status
"done: state=$($script:State) title=$($NowTitle.Text) glyphs=$(($StepGlyphs | ForEach-Object Text) -join ' ') primary=$($Primary.Text) bar=$($FillBar.Width)"
# a failure run
$script:State = 'running'; $script:Pos = 0; $script:Partial = ''; Set-Content $script:StatusFile '' -NoNewline
Say ([char]0xFEFF + "STEP`t2`tPython packages`nFAIL`tno internet connection. Connect and run Install Jarvis again.`n")
Read-Status
"failed: state=$($script:State) title=$($NowTitle.Text) why=$($CardText.Text) g2=$($StepGlyphs[1].Text) primary=$($Primary.Text) secondary=$($Secondary.Text)"
