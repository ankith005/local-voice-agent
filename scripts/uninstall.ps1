# Removes Jarvis's shortcuts and stops him. Run it with "Uninstall Jarvis.cmd".
# It asks before deleting the AI model or this folder (your settings and routines).
$ErrorActionPreference = 'Continue'
$Root = Split-Path -Parent $PSScriptRoot

Write-Host 'Uninstalling Jarvis...' -ForegroundColor White

# 1. Stop him
Get-CimInstance Win32_Process -Filter "Name = 'pythonw.exe' OR Name = 'python.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -match 'agent\.(tray|app)' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Write-Host '  OK  stopped' -ForegroundColor Green

# 2. Shortcuts: Start menu, Desktop, start at sign-in (and the old tray one)
$links = @(
    (Join-Path ([Environment]::GetFolderPath('Programs')) 'Jarvis.lnk'),
    (Join-Path ([Environment]::GetFolderPath('Desktop')) 'Jarvis.lnk'),
    (Join-Path ([Environment]::GetFolderPath('Startup')) 'Jarvis.lnk'),
    (Join-Path ([Environment]::GetFolderPath('Startup')) 'Local Voice Agent.lnk'),
    (Join-Path ([Environment]::GetFolderPath('Programs')) 'Shiro.lnk'),
    (Join-Path ([Environment]::GetFolderPath('Desktop')) 'Shiro.lnk'),
    (Join-Path ([Environment]::GetFolderPath('Startup')) 'Shiro.lnk'),
    (Join-Path ([Environment]::GetFolderPath('Programs')) 'Uninstall Jarvis.lnk'),
    (Join-Path $Root 'Jarvis.lnk'),
    (Join-Path $Root 'Uninstall Jarvis.lnk'),
    (Join-Path $Root 'Repair Jarvis.lnk')
)
foreach ($link in $links) { Remove-Item $link -ErrorAction SilentlyContinue }
Write-Host '  OK  shortcuts removed (Start menu, Desktop, sign-in)' -ForegroundColor Green
# the installer hid Install Jarvis.cmd: show it again, to reinstall from this folder
$InstallCmd = Join-Path $Root 'Install Jarvis.cmd'
if (Test-Path -LiteralPath $InstallCmd) { try { (Get-Item -LiteralPath $InstallCmd -Force).Attributes = 'Archive' } catch { } }
Remove-Item 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Jarvis' -Recurse -ErrorAction SilentlyContinue
Write-Host '  OK  removed from Settings > Apps' -ForegroundColor Green

# 3. The AI model (optional; other apps that use Ollama may share it)
$ollama = Get-Command ollama -ErrorAction SilentlyContinue
$venvPy = Join-Path $Root '.venv\Scripts\python.exe'
if ($ollama -and (Test-Path $venvPy)) {
    $model = (& $venvPy -c "from agent.settings import load_settings; print(load_settings()['model'])" 2>$null)
    if ($model) {
        $answer = Read-Host "  Also delete the AI model $model (a few GB)? [y/N]"
        if ($answer -match '^(y|yes)$') { & $ollama.Source rm $model; Write-Host '  OK  model deleted' -ForegroundColor Green }
    }
}

# 4. This folder (optional): Jarvis himself, your settings and routines, the voice files
$deleting = $false
$looksLikeJarvis = (Test-Path (Join-Path $Root 'agent\guardrails.py')) -and (Test-Path (Join-Path $Root 'Install Jarvis.cmd'))
$home_ = [Environment]::GetFolderPath('UserProfile')
$safe = $looksLikeJarvis -and ($Root.Length -gt 3) -and ($Root -ne $home_) -and -not (Test-Path (Join-Path $Root '.git'))
if (Test-Path (Join-Path $Root '.git')) {
    Write-Host '  -   this is a developer copy (a git folder), so it is not deleted'
} elseif ($safe) {
    Write-Host ''
    Write-Host "  This folder holds Jarvis, your settings and routines, and the voice files:"
    Write-Host "    $Root"
    $answer = Read-Host '  Delete it too? [y/N]'
    if ($answer -match '^(y|yes)$') {
        $settings = @(Get-ChildItem -Path $Root -Filter '*.local.yaml' -File -ErrorAction SilentlyContinue)
        if ($settings.Count -gt 0) {
            $keep = Read-Host '  Keep a copy of your settings and routines in Documents first? [Y/n]'
            if ($keep -notmatch '^(n|no)$') {
                $backup = Join-Path ([Environment]::GetFolderPath('MyDocuments')) ('Jarvis settings backup ' + (Get-Date -Format 'yyyy-MM-dd'))
                New-Item -ItemType Directory -Force -Path $backup | Out-Null
                $settings | Copy-Item -Destination $backup
                Write-Host "  OK  settings and routines copied to $backup" -ForegroundColor Green
            }
        }
        $deleting = $true
    }
}

Write-Host ''
if ($deleting) {
    Write-Host 'Done. The Jarvis folder is deleted a few seconds after this window closes.'
    Write-Host '  - Ollama and Python: uninstall them in Settings > Apps if nothing else uses them'
} else {
    Write-Host 'Done. What is left:'
    Write-Host "  - This folder: $Root (delete it to remove Jarvis, his settings and voice files)"
    Write-Host '  - Ollama and Python: uninstall them in Settings > Apps if nothing else uses them'
}
Write-Host ''
Read-Host 'Press Enter to close'
if ($deleting) {
    # This window is running from inside the folder, so it can't delete itself: a hidden helper
    # waits until it has closed, then removes the folder.
    attrib -r "$Root" 2>$null
    Set-Location $env:TEMP
    $rm = 'timeout /t 3 /nobreak >nul & rmdir /s /q "' + $Root + '"'
    Start-Process -FilePath (Join-Path $env:SystemRoot 'System32\cmd.exe') -ArgumentList '/c', $rm -WindowStyle Hidden -WorkingDirectory $env:TEMP
}
