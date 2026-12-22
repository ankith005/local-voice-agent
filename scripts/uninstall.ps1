# Removes Jarvis's shortcuts and stops him. Run it with "Uninstall Jarvis.cmd".
# Your files are not deleted: it tells you what is left and how to remove it.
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
    (Join-Path $Root 'Uninstall Jarvis.lnk')
)
foreach ($link in $links) { Remove-Item $link -ErrorAction SilentlyContinue }
Write-Host '  OK  shortcuts removed (Start menu, Desktop, sign-in)' -ForegroundColor Green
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

Write-Host ''
Write-Host 'Done. What is left:'
Write-Host "  - This folder: $Root (delete it to remove Jarvis, his settings and voice files)"
Write-Host '  - Ollama and Python: uninstall them in Settings > Apps if nothing else uses them'
Write-Host ''
Read-Host 'Press Enter to close'
