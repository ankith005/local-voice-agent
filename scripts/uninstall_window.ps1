# The uninstall window: what "Uninstall Jarvis.cmd" (and the Uninstall Jarvis shortcut, and
# Settings > Apps > Uninstall) opens. The same look as the setup window, three pages:
#   1. Confirm    what gets removed, and choices: delete the Jarvis folder, keep a copy of your
#                 settings and routines, delete the AI model.
#   2. Removing   each step ticks off.
#   3. Goodbye    a note from Ankith, and where to tell him what went wrong.
# If you chose to delete the folder, it's gone before the window closes. (The window runs from
# Windows' own PowerShell and keeps nothing open in the folder, so the folder can be deleted.)
#
#   -Launch   (from Uninstall Jarvis.cmd) start this window without a console behind it, then exit
#
# Plain ASCII on purpose (see setup_window.ps1).
param([switch]$Launch)

$ErrorActionPreference = 'Continue'
$Root = Split-Path -Parent $PSScriptRoot
$Console = Join-Path $PSScriptRoot 'uninstall.ps1'
$Maker = 'R.Ankith Rao'
$LinkedIn = 'https://www.linkedin.com/in/ankith-ranuva-b790a7205/'
$Issues = 'https://github.com/ankith005/local-voice-agent/issues'
$Releases = 'https://github.com/ankith005/local-voice-agent/releases'

function Has-WindowsForms {
    try { Add-Type -AssemblyName System.Windows.Forms, System.Drawing -ErrorAction Stop; return $true }
    catch { return $false }
}
if ($Launch) {
    if (Has-WindowsForms) {
        $me = '-NoProfile -ExecutionPolicy Bypass -File "' + $PSCommandPath + '"'
        Start-Process -FilePath 'powershell.exe' -ArgumentList $me -WindowStyle Hidden -WorkingDirectory $env:TEMP
    } else {
        & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $Console
    }
    exit 0
}
if (-not (Has-WindowsForms)) {
    Start-Process -FilePath 'powershell.exe' -ArgumentList ('-NoProfile -ExecutionPolicy Bypass -File "' + $Console + '"')
    exit 0
}

# nothing of ours stays open inside the folder: work from Temp, log to Temp
Set-Location $env:TEMP
[Environment]::CurrentDirectory = $env:TEMP
try { Start-Transcript -Path (Join-Path $env:TEMP 'jarvis-uninstall.log') | Out-Null } catch { }

. (Join-Path $PSScriptRoot 'ui_common.ps1')
Init-Ui 'RAnkithRao.Jarvis.Uninstall'

# ------------------------------------------------------------------ what's here
$Version = Read-Version
$VenvPy = Join-Path $Root '.venv\Scripts\python.exe'
$DevCopy = Test-Path (Join-Path $Root '.git')
$home_ = [Environment]::GetFolderPath('UserProfile')
$LooksLikeJarvis = (Test-Path (Join-Path $Root 'agent\guardrails.py')) -and (Test-Path (Join-Path $Root 'Install Jarvis.cmd'))
$CanDelete = $LooksLikeJarvis -and ($Root.Length -gt 3) -and ($Root -ne $home_) -and -not $DevCopy
$Settings = @(Get-ChildItem -Path $Root -Filter '*.local.yaml' -File -ErrorAction SilentlyContinue)
$Ollama = (Get-Command ollama -ErrorAction SilentlyContinue)
if (-not $Ollama -and (Test-Path "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe")) { $Ollama = Get-Item "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe" }
$OllamaExe = if ($Ollama) { if ($Ollama.Source) { $Ollama.Source } else { $Ollama.FullName } } else { $null }
$Model = ''
if (Test-Path $VenvPy) { try { $Model = (& $VenvPy -c "from agent.settings import load_settings; print(load_settings()['model'])" 2>$null | Select-Object -Last 1) } catch { } }
if (-not $Model) {
    foreach ($cfg in 'config.local.yaml', 'config.yaml') {
        $f = Join-Path $Root $cfg
        if (-not $Model -and (Test-Path $f)) { $m = Select-String -Path $f -Pattern '^model:\s*(\S+)' | Select-Object -First 1; if ($m) { $Model = $m.Matches[0].Groups[1].Value } }
    }
}
$Model = "$Model".Trim()

$Steps = @('Stop Jarvis', 'Shortcuts', 'Settings > Apps', 'The AI model', 'A copy of your settings', 'The Jarvis folder')

# ------------------------------------------------------------------ the window
$form = New-Window 'Uninstall Jarvis'
$SidePanel = Add-Brand $form $Version
$Stepper = Add-Stepper $SidePanel 30 262 240 $Steps

# ---- page 1: confirm
$Confirm = New-Page $form
[void](Add-Label $Confirm 'Uninstall Jarvis' 0 44 500 40 (Font 20 'Bold') $Ink)
[void](Add-Label $Confirm 'This stops Jarvis and removes his shortcuts and his entry in Settings > Apps. Choose what else goes:' 0 90 500 52 (Font 10.5) $Muted)
$Choices = Add-Card $Confirm 0 160 500 214
$FolderBox = Add-Check $Choices 'Delete the Jarvis folder' 20 16 460 $CanDelete
$folderNote = if ($DevCopy) { 'This is a developer copy (a git folder), so it is never deleted.' }
              elseif (-not $CanDelete) { 'This doesn''t look like a Jarvis folder, so it is not deleted.' }
              else { "Jarvis himself, your settings and routines, and the voice files: $Root" }
$fn = Add-Label $Choices $folderNote 44 44 440 40 (Font 9) $Muted; $fn.AutoEllipsis = $true
$FolderBox.Enabled = $CanDelete
$BackupBox = Add-Check $Choices 'Keep a copy of my settings and routines in Documents' 20 90 460 $true
$BackupBox.Enabled = $CanDelete -and $Settings.Count -gt 0
if ($Settings.Count -eq 0) { $BackupBox.Checked = $false }
$ModelBox = Add-Check $Choices $(if ($Model) { "Also delete the AI model ($Model, about 3 GB)" } else { 'Also delete the AI model (about 3 GB)' }) 20 132 460 $false
$ModelBox.Enabled = [bool]($OllamaExe -and $Model)
[void](Add-Label $Choices 'Other apps that use Ollama may need it. Keep it if you might reinstall.' 44 160 440 40 (Font 9) $Muted)
$FolderBox.Add_CheckedChanged({ $BackupBox.Enabled = $FolderBox.Checked -and $Settings.Count -gt 0 })
[void](Add-Label $Confirm 'Python and Ollama stay installed: remove them in Settings > Apps if nothing else uses them.' 0 392 500 40 (Font 9) $Muted)
$ConfirmCancel = Add-Button $Confirm 'Cancel' 210 510 130 'plain'
$UninstallButton = Add-Button $Confirm 'Uninstall' 350 510 150 'danger'

# ---- page 2: removing
$Working = New-Page $form
$WorkTitle = Add-Label $Working 'Uninstalling' 0 44 500 40 (Font 20 'Bold') $Ink
$WorkText = Add-Label $Working 'Stopping Jarvis...' 0 88 500 36 (Font 10.5) $Muted
$Bar = Add-Bar $Working 0 128 500

# ---- page 3: goodbye
$Goodbye = New-Page $form
$ByeTitle = Add-Label $Goodbye 'Jarvis is uninstalled' 0 44 500 40 (Font 20 'Bold') $Ink
$ByeText = Add-Label $Goodbye '' 0 90 500 52 (Font 10.5) $Muted
$Note = Add-Card $Goodbye 0 160 500 232
[void](Add-Label $Note 'Sorry to see you go' 22 18 456 30 (Font 12 'Bold') $Accent)
[void](Add-Label $Note 'Thanks for giving Jarvis a try. If something didn''t work for you, or he was missing something you needed, I''d really like to hear it: tell me and I''ll fix it. I hope to see you back.' 22 56 456 96 (Font 10.5) $Ink)
[void](Add-Label $Note "- $Maker" 22 150 456 24 (Font 10 'Italic') $Muted)
$TellMe = Add-Link $Note 'Tell me what went wrong (GitHub)' 22 184 230 $Accent
$Connect = Add-Link $Note 'Connect on LinkedIn' 262 184 200 $Accent
$Back = Add-Link $Goodbye 'Changed your mind? Get Jarvis again from GitHub Releases' 0 410 500 $Muted
$ByeClose = Add-Button $Goodbye 'Close' 350 510 150 'primary'

function Show-Page($page) { foreach ($p in @($Confirm, $Working, $Goodbye)) { $p.Visible = ($p -eq $page) } }

# ------------------------------------------------------------------ the uninstall itself
function Pump { for ($i = 0; $i -lt 3; $i++) { [System.Windows.Forms.Application]::DoEvents(); Start-Sleep -Milliseconds 30 } }

function Run-Step($i, $text, $action) {
    Set-StepState $Stepper $i 'now'
    $WorkText.Text = $text
    Set-BarValue $Bar ((($i - 1) / $Steps.Count) * 100)
    Pump
    $ok = $true
    # a step fails if it throws or its last output is $false
    try { $out = @(& $action); $ok = ($out.Count -eq 0) -or ($out[-1] -ne $false) } catch { $ok = $false }
    Set-StepState $Stepper $i $(if ($ok) { 'done' } else { 'warn' })
    Set-BarValue $Bar (($i / $Steps.Count) * 100)
    Pump
    return $ok
}

function Stop-Jarvis {
    Get-CimInstance Win32_Process -Filter "Name = 'pythonw.exe' OR Name = 'python.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -match 'agent\.(tray|app)' } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Start-Sleep -Milliseconds 400
}

function Remove-Shortcuts {
    $programs = [Environment]::GetFolderPath('Programs'); $desktop = [Environment]::GetFolderPath('Desktop')
    $startup = [Environment]::GetFolderPath('Startup')
    $links = @((Join-Path $programs 'Jarvis.lnk'), (Join-Path $desktop 'Jarvis.lnk'), (Join-Path $startup 'Jarvis.lnk'),
               (Join-Path $startup 'Local Voice Agent.lnk'), (Join-Path $programs 'Shiro.lnk'), (Join-Path $desktop 'Shiro.lnk'),
               (Join-Path $startup 'Shiro.lnk'), (Join-Path $programs 'Uninstall Jarvis.lnk'),
               (Join-Path $Root 'Jarvis.lnk'), (Join-Path $Root 'Uninstall Jarvis.lnk'), (Join-Path $Root 'Repair Jarvis.lnk'))
    foreach ($link in $links) { Remove-Item -LiteralPath $link -ErrorAction SilentlyContinue }
    # the installer hid Install Jarvis.cmd: show it again (if the folder stays, to reinstall)
    $install = Join-Path $Root 'Install Jarvis.cmd'
    if (Test-Path -LiteralPath $install) { try { (Get-Item -LiteralPath $install -Force).Attributes = 'Archive' } catch { } }
}

function Remove-Model { & $OllamaExe rm $Model 2>&1 | Out-Null; return ($LASTEXITCODE -eq 0) }

function Delete-Folder {
    # Thousands of files (.venv): done by a background PowerShell, so the window keeps moving.
    $job = Start-Job -ArgumentList $Root -ScriptBlock {
        param($root)
        # the folder icon's desktop.ini is system + hidden, and the folder itself read-only
        & attrib.exe -r -s -h "$root\desktop.ini" 2>&1 | Out-Null
        & attrib.exe -r "$root" 2>&1 | Out-Null
        for ($try = 0; $try -lt 5; $try++) {
            Remove-Item -LiteralPath $root -Recurse -Force -ErrorAction SilentlyContinue
            if (-not (Test-Path -LiteralPath $root)) { return }
            Start-Sleep -Milliseconds 600             # a file still closing (Jarvis just stopped)
        }
    }
    while ($job.State -eq 'Running' -or $job.State -eq 'NotStarted') { Pump }
    Remove-Job $job -Force -ErrorAction SilentlyContinue
    return -not (Test-Path -LiteralPath $Root)
}

function Start-Uninstall {
    Show-Page $Working
    $Bar.Tag.Busy = $true
    $deleteFolder = $FolderBox.Checked -and $CanDelete
    $backup = $deleteFolder -and $BackupBox.Checked -and $Settings.Count -gt 0
    $deleteModel = $ModelBox.Checked -and $OllamaExe -and $Model
    $script:Kept = ''

    [void](Run-Step 1 'Stopping Jarvis...' { Stop-Jarvis })
    [void](Run-Step 2 'Removing the Start menu, Desktop and sign-in shortcuts...' { Remove-Shortcuts })
    [void](Run-Step 3 'Removing Jarvis from Settings > Apps...' {
        Remove-Item 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Jarvis' -Recurse -ErrorAction SilentlyContinue
    })
    if ($deleteModel) {
        [void](Run-Step 4 "Deleting the AI model ($Model)..." { Remove-Model })
    } else { Set-StepState $Stepper 4 'skip' }
    if ($backup) {
        [void](Run-Step 5 'Copying your settings and routines to Documents...' {
            $script:Kept = Join-Path ([Environment]::GetFolderPath('MyDocuments')) ('Jarvis settings backup ' + (Get-Date -Format 'yyyy-MM-dd'))
            New-Item -ItemType Directory -Force -Path $script:Kept | Out-Null
            $Settings | Copy-Item -Destination $script:Kept
        })
    } else { Set-StepState $Stepper 5 'skip' }
    $folderGone = $false
    if ($deleteFolder) {
        $folderGone = Run-Step 6 'Deleting the Jarvis folder...' { Delete-Folder }
    } else { Set-StepState $Stepper 6 'skip' }
    Set-BarValue $Bar 100; $Bar.Tag.Busy = $false; $Bar.Tag.Color = $Good
    Pump

    $lines = @()
    if ($deleteFolder -and $folderGone) { $lines += 'The Jarvis folder is deleted.' }
    elseif ($deleteFolder) { $lines += "Some files couldn't be deleted; delete what's left of $Root yourself." }
    else { $lines += "The Jarvis folder stays: $Root" }
    if ($script:Kept) { $lines += "Your settings and routines are in $script:Kept." }
    $ByeText.Text = ($lines -join ' ')
    Show-Page $Goodbye
}

# ------------------------------------------------------------------ buttons
$ConfirmCancel.Add_Click({ $form.Close() })
$UninstallButton.Add_Click({ $UninstallButton.Enabled = $false; Start-Uninstall })
$ByeClose.Add_Click({ $form.Close() })
$TellMe.Add_LinkClicked({ Start-Process $Issues })
$Connect.Add_LinkClicked({ Start-Process $LinkedIn })
$Back.Add_LinkClicked({ Start-Process $Releases })

$script:LastTick = Get-Date
$timer = New-Object System.Windows.Forms.Timer
$timer.Interval = 33
$timer.Add_Tick({
    $now = Get-Date
    $dt = [math]::Min([double]0.1, ($now - $script:LastTick).TotalSeconds); $script:LastTick = $now
    Step-Animations $dt
})
$starter = New-Object System.Windows.Forms.Timer
$starter.Interval = 150
$starter.Add_Tick({ $starter.Stop(); Show-Front $form; $timer.Start() })
Show-Page $Confirm
$form.Add_Load({ $starter.Start() })
[void][System.Windows.Forms.Application]::Run($form)
$timer.Stop()
try { Stop-Transcript | Out-Null } catch { }
