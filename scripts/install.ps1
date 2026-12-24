# Installs everything Jarvis needs, then starts him. Run it with "Install Jarvis.cmd".
# Safe to run again: every step skips what is already done.
#
#   1. Python 3.12            (winget, per-user, no admin)
#   2. .venv + Python packages
#   3. Ollama                 (winget, per-user) and make sure it is running
#   4. The AI model           (ollama pull, a few GB, once)
#   5. Voice files            (wake word, speech recognition, the voice)
#   6. App icon + shortcuts   (Start menu, Desktop, start at sign-in)
#   7. Start Jarvis
#
# Run by the setup window (scripts\setup_window.ps1) with -Status <file>: every step is also
# written there, one line each, "KIND<tab>text", for the window to show:
#   STEP n<tab>title   OK text   WARN text   INFO text   SUB text (what's happening now)
#   PCT n (0-100, the current step)   FAIL text   DONE
# Run on its own (no -Status) it is the console installer, as before.
#   -NoDesktop   no shortcut on the Desktop (and remove one from an earlier install)
#   -NoStartup   don't start Jarvis at sign-in (and remove that shortcut)
param([switch]$NoStart, [string]$Status, [switch]$NoDesktop, [switch]$NoStartup, [switch]$Clean, [switch]$ResetSettings)

# 'Continue' on purpose: in Windows PowerShell, 'Stop' turns any warning a program prints
# into a crash. Each step checks $LASTEXITCODE instead.
$ErrorActionPreference = 'Continue'
$ProgressPreference = 'SilentlyContinue'
$env:PYTHONIOENCODING = 'utf-8'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
New-Item -ItemType Directory -Force -Path (Join-Path $Root 'logs') | Out-Null
$LogFile = Join-Path $Root 'logs\install.log'
Start-Transcript -Path $LogFile -Append | Out-Null

function Report($kind, $text) {
    if (-not $Status) { return }
    for ($try = 0; $try -lt 10; $try++) {          # the window may be reading it this instant
        try { Add-Content -LiteralPath $Status -Value ("$kind`t$text") -Encoding UTF8 -ErrorAction Stop; return }
        catch { Start-Sleep -Milliseconds 50 }
    }
}
function Step($n, $text) { Write-Host ''; Write-Host "[$n/7] $text" -ForegroundColor Cyan; Report 'STEP' "$n`t$text" }
function Ok($text) { Write-Host "      OK  $text" -ForegroundColor Green; Report 'OK' $text }
function Warn($text) { Write-Host "      !   $text" -ForegroundColor Yellow; Report 'WARN' $text }
function Say($text) { Write-Host "      $text"; Report 'SUB' $text }
function Fail($text) {
    Write-Host ''
    Write-Host "Setup stopped: $text" -ForegroundColor Red
    Write-Host "Details: $LogFile"
    Report 'FAIL' $text
    Stop-Transcript | Out-Null
    if (-not $Status) { Read-Host 'Press Enter to close' }
    exit 1
}
function Check-Signature($path, $publishers, $what) {
    # A program from the internet must carry a valid signature from its real publisher.
    # Tampered: stop. Unsigned or another publisher: warn (some setups, like the Microsoft
    # Store's Python, are signed differently).
    $sig = Get-AuthenticodeSignature -FilePath $path -ErrorAction SilentlyContinue
    if (-not $sig) { Warn "could not check the signature of $what"; return }
    if ($sig.Status -eq 'HashMismatch' -or $sig.Status -eq 'NotTrusted') {
        Fail "$what ($path) has a broken or untrusted signature: it may have been tampered with. Reinstall it from its official site."
    }
    $subject = if ($sig.SignerCertificate) { $sig.SignerCertificate.Subject } else { '' }
    if ($sig.Status -ne 'Valid' -or -not ($publishers | Where-Object { $subject -match $_ })) {
        Warn "$what is not signed by its usual publisher ($($sig.Status)): $path"
    } else {
        Ok "$what signature checked"
    }
}

# ------------------------------------------------------------------ 0. the download itself
# A release carries MANIFEST.sha256: every file's fingerprint, exactly as built by GitHub.
# A file that differs was changed after the release (or the download is damaged): stop.
$Manifest = Join-Path $Root 'MANIFEST.sha256'
if (Test-Path $Manifest) {
    $bad = @()
    foreach ($line in Get-Content $Manifest) {
        if (-not ($line -match '^([0-9a-f]{64})  (.+)$')) { continue }
        $want, $name = $Matches[1], $Matches[2]
        $file = Join-Path $Root ($name.Replace('/', [IO.Path]::DirectorySeparatorChar))
        if (-not (Test-Path -LiteralPath $file)) { $bad += "missing: $name"; continue }
        if ((Get-FileHash -Algorithm SHA256 -LiteralPath $file).Hash.ToLower() -ne $want) { $bad += "changed: $name" }
    }
    if ($bad.Count -gt 0) {
        Write-Host ($bad | Select-Object -First 10 | Out-String)
        Fail 'some files are not the ones in the release. Download Jarvis again from GitHub Releases and extract it fresh.'
    }
    Ok 'every file matches the release'
}

# ------------------------------------------------------------------ internet
# Downloads need the internet; without it, say so plainly instead of a page of retry errors.
function Test-Internet {
    try {
        Invoke-WebRequest -Uri 'https://pypi.org/simple/pip/' -Method Head -TimeoutSec 8 -UseBasicParsing | Out-Null
        return $true
    } catch { return $false }
}
$Online = Test-Internet
function Need-Internet($what) {
    if (-not $Online) {
        Fail "no internet connection. Jarvis needs the internet once, to download $what. Connect to the internet and run Install Jarvis again. After that he works offline."
    }
}

function Refresh-Path {
    # winget adds programs to PATH for NEW windows; this makes them visible in this one too
    $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' +
                [Environment]::GetEnvironmentVariable('Path', 'User')
}
function Winget-Install($id, $what, [string[]]$extra = @()) {
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
        Fail "$what is missing and winget is not available to install it. Install $what yourself, then run this again."
    }
    Need-Internet $what
    Say "Installing $what (this can take a few minutes)..."
    # winget's own source only (not the Microsoft Store), and its licence text goes to a log
    $wingetLog = Join-Path $Root 'logs\winget.log'
    winget install --id $id -e --source winget --silent --accept-source-agreements --accept-package-agreements --disable-interactivity @extra *> $wingetLog
    Refresh-Path
}

Write-Host 'Installing Jarvis. You can leave this window alone; it closes by itself when done.' -ForegroundColor White
if (-not $Online) { Warn 'no internet connection: only steps that are already done can be checked' }

# Files from a downloaded zip carry a "came from the internet" mark, and Windows then asks
# about every script. They are the files you chose to install, so clear the mark once.
Get-ChildItem -Path $Root -Recurse -File -Force -ErrorAction SilentlyContinue |      # -Force: hidden ones too
    Where-Object { $_.FullName -notlike '*\.venv\*' } | Unblock-File -ErrorAction SilentlyContinue

# ------------------------------------------------------------------ clean reinstall
# -Clean (Repair > Clean reinstall): delete what the installer made, then install it all fresh.
# Kept: your settings and routines (unless -ResetSettings, which copies them to Documents
# first), and the AI model (Ollama keeps it; it's checked again in step 4).
if ($Clean) {
    Say 'Clean reinstall: removing the old Python packages and voice files...'
    Get-CimInstance Win32_Process -Filter "Name = 'pythonw.exe' OR Name = 'python.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -match 'agent\.(tray|app)' } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Start-Sleep -Milliseconds 800                       # let Jarvis's files close
    if ($ResetSettings) {
        $mine = @(Get-ChildItem -Path $Root -Filter '*.local.yaml' -File -ErrorAction SilentlyContinue)
        $teach = Join-Path $Root 'teach'
        if ($mine.Count -or (Test-Path $teach)) {
            $copy = Join-Path ([Environment]::GetFolderPath('MyDocuments')) ('Jarvis settings backup ' + (Get-Date -Format 'yyyy-MM-dd HHmm'))
            New-Item -ItemType Directory -Force -Path $copy | Out-Null
            $mine | Copy-Item -Destination $copy
            if (Test-Path $teach) { Copy-Item -Path $teach -Destination $copy -Recurse }
            $mine | Remove-Item -Force -ErrorAction SilentlyContinue
            if (Test-Path $teach) { Remove-Item -Path $teach -Recurse -Force -ErrorAction SilentlyContinue }
            Report 'INFO' "Your old settings and routines are copied to $copy"
        }
    }
    $gone = @()
    foreach ($dir in '.venv', 'models', 'data\index') {
        $path = Join-Path $Root $dir
        if (Test-Path $path) {
            Remove-Item -Path $path -Recurse -Force -ErrorAction SilentlyContinue
            if (Test-Path $path) { Fail "could not delete the $dir folder: a file in it is still open. Close Jarvis (right-click his face, Quit) and try again." }
            $gone += $dir
        }
    }
    Get-ChildItem -Path (Join-Path $Root 'agent') -Directory -Recurse -Filter '__pycache__' -ErrorAction SilentlyContinue |
        Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
    if ($gone.Count) { Write-Host ('      removed: ' + ($gone -join ', ')) }
}

# ------------------------------------------------------------------ 1. Python
Step 1 'Python'
$VenvPy = Join-Path $Root '.venv\Scripts\python.exe'
$VenvPyw = Join-Path $Root '.venv\Scripts\pythonw.exe'

function Find-Python {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        foreach ($v in '3.12', '3.11') {
            $null = & py "-$v" --version 2>&1
            if ($LASTEXITCODE -eq 0) { return @{ Exe = 'py'; Args = @("-$v") } }
        }
    }
    foreach ($dir in "$env:LOCALAPPDATA\Programs\Python\Python312", "$env:LOCALAPPDATA\Programs\Python\Python311",
                     "$env:ProgramFiles\Python312", "$env:ProgramFiles\Python311") {
        $exe = Join-Path $dir 'python.exe'
        if (Test-Path $exe) { return @{ Exe = $exe; Args = @() } }
    }
    return $null
}

if (Test-Path $VenvPy) {
    Ok 'already set up (.venv)'
} else {
    $py = Find-Python
    if (-not $py) {
        Winget-Install 'Python.Python.3.12' 'Python 3.12' @('--scope', 'user')   # per-user: no admin prompt
        $py = Find-Python
        if (-not $py) { Fail 'Python 3.12 could not be installed. Install it from python.org, then run this again.' }
    }
    $pyArgs = $py.Args
    $pyPath = if ($py.Exe -eq 'py') { (& py @pyArgs -c "import sys; print(sys.executable)") } else { $py.Exe }
    if ($pyPath -and (Test-Path $pyPath)) { Check-Signature $pyPath @('Python Software Foundation', 'Microsoft') 'Python' }
    & $py.Exe @pyArgs -m venv .venv
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $VenvPy)) { Fail 'could not create the .venv folder' }
    Ok 'Python ready'
}

# ------------------------------------------------------------------ 2. Python packages
Step 2 'Python packages (the first time this takes 2 to 5 minutes and downloads a few hundred MB)'
$PipLog = Join-Path $Root 'logs\pip.log'
function Install-Packages([string[]]$pipArgs, $total) {
    # scripts\pip_progress.py runs pip, keeps its output in logs\pip.log and shows one line of
    # progress; its exit code says what went wrong (2 no internet, 3 a hash didn't match)
    $extra = @()
    if (-not $Online) { $extra += '--no-index' }       # offline: only check what's already installed
    $statusArgs = @()
    if ($Status) { $statusArgs = @('--status', $Status) }
    & $VenvPy (Join-Path $Root 'scripts\pip_progress.py') --total $total --log $PipLog @statusArgs @pipArgs @extra
    switch ($LASTEXITCODE) {
        0 { return }
        2 { $script:Online = $false; Need-Internet 'the Python packages' }
        3 { Fail "a downloaded package did not match its recorded fingerprint, so it was refused. Try again later; if it keeps happening, report it on GitHub. Details: $PipLog" }
        default { Fail "installing the Python packages. Details: $PipLog" }
    }
}
if ($Online) { & $VenvPy -m pip install --upgrade pip --quiet --disable-pip-version-check 2>$null | Out-Null }
if (Test-Path (Join-Path $Root 'requirements.lock')) {
    # exact versions, and pip refuses any file whose hash isn't the one recorded
    Say 'requirements.lock (exact versions, checked by hash)'
    $total = @(Select-String -Path (Join-Path $Root 'requirements.lock') -Pattern '^[A-Za-z0-9][^ ]*==').Count
    # (the same as: pip install --require-hashes -r requirements.lock)
    Install-Packages @('--require-hashes', '-r', 'requirements.lock') $total
} else {
    Warn 'no requirements.lock (a developer copy): installing the newest allowed versions, not checked by hash'
    foreach ($file in 'requirements.txt', 'requirements-voice.txt', 'requirements-app.txt') {
        Write-Host "      $file"
        Install-Packages @('-r', $file) 0
    }
}
Ok 'packages installed'

# ------------------------------------------------------------------ 3. Ollama
Step 3 'Ollama (runs the AI model on this PC)'
function Find-Ollama {
    $cmd = Get-Command ollama -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $exe = "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe"
    if (Test-Path $exe) { return $exe }
    return $null
}
function Test-Ollama {
    try { Invoke-RestMethod 'http://127.0.0.1:11434/api/version' -TimeoutSec 2 | Out-Null; return $true }
    catch { return $false }
}
function Close-OllamaWindow {
    # Ollama's installer opens its welcome / sign-in window. Jarvis doesn't need an Ollama
    # account, so close the window (Ollama itself keeps running in the tray).
    for ($i = 0; $i -lt 15; $i++) {
        $windows = @(Get-Process -Name 'ollama*' -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowHandle -ne 0 })
        if ($windows.Count -gt 0) { $windows | ForEach-Object { $null = $_.CloseMainWindow() }; return }
        Start-Sleep -Seconds 1
    }
}
Write-Host '      Ollama is a free program that runs AI models on your own PC, so nothing you say'
Write-Host '      leaves it. Jarvis uses it in the background; you never need to open it or sign in.'
Report 'INFO' 'Ollama runs the AI model on your PC. Jarvis uses it in the background: you never need to open it or sign in.'
$Ollama = Find-Ollama
if (-not $Ollama) {
    Winget-Install 'Ollama.Ollama' 'Ollama'
    $Ollama = Find-Ollama
    if (-not $Ollama) { Fail 'Ollama could not be installed. Get it from ollama.com, then run this again.' }
    Close-OllamaWindow
}
Check-Signature $Ollama @('Ollama') 'Ollama'
if (-not (Test-Ollama)) {
    $app = Join-Path (Split-Path $Ollama) 'ollama app.exe'
    if (Test-Path $app) { Start-Process $app } else { Start-Process $Ollama -ArgumentList 'serve' -WindowStyle Hidden }
    for ($i = 0; $i -lt 60 -and -not (Test-Ollama); $i++) { Start-Sleep -Seconds 1 }
}
if (-not (Test-Ollama)) { Fail 'Ollama is installed but did not start. Open the Ollama app, then run this again.' }
Ok 'Ollama is running'

# ------------------------------------------------------------------ 4. The AI model
$Model = (& $VenvPy -c "from agent.settings import load_settings; print(load_settings()['model'])").Trim()
Step 4 "The AI model ($Model)"
$have = & $Ollama list 2>$null | Select-String -SimpleMatch $Model
if ($have) {
    Ok 'already downloaded'
} else {
    Need-Internet "the AI model ($Model)"
    Say 'Downloading (about 3 GB, once; this is the brain that runs on your PC)...'
    $statusArgs = @()
    if ($Status) { $statusArgs = @('--status', $Status) }
    & $VenvPy (Join-Path $Root 'scripts\pull_model.py') $Model @statusArgs
    switch ($LASTEXITCODE) {
        0 { }
        2 { $script:Online = $false; Need-Internet "the AI model ($Model)" }
        4 { & $Ollama pull $Model; if ($LASTEXITCODE -ne 0) { Fail "downloading $Model" } }   # API unreachable: Ollama's own way
        default { Fail "downloading $Model. Details: $LogFile" }
    }
    Ok 'downloaded'
}

# ------------------------------------------------------------------ 5. Voice files
Step 5 'Voice files (wake word, speech recognition, the voice)'
Report 'SUB' 'Getting the voice files (about 600 MB the first time)...'
& $VenvPy -m agent.voice download --quiet
if ($LASTEXITCODE -ne 0) {
    $why = if ($Online) { 'voice files did not download' } else { 'no internet, so the voice files could not download' }
    Warn "$why; Jarvis will work by typing. Run Install Jarvis again when you're online."
}
else { Ok 'voice ready' }

# ------------------------------------------------------------------ 6. Icon and shortcuts
Step 6 'App icon and shortcuts'
# Your own settings file: every install has one, so changing a setting never means making a
# file first. Never overwritten: once it's there, it's yours.
$LocalSettings = Join-Path $Root 'config.local.yaml'
if (-not (Test-Path $LocalSettings)) {
    $note = @(
        '# Your own settings for Jarvis. This file is yours: Jarvis reads config.yaml first, then this',
        '# file, and what you write here wins. Updates and repairs never change it.',
        '#',
        '# Add only what you want to change. For example, to make "Hey Jarvis" wake him more easily:',
        '#',
        '# voice:',
        '#   wake_threshold: 0.35     # lower = wakes more easily, higher = less (default 0.4)',
        '#',
        '# Every setting, with what it does, is in config.yaml; more examples are in',
        '# config.local.example.yaml. After saving, restart Jarvis (right-click his face, Quit,',
        '# then start him again).',
        '#',
        '# A small request: please make your changes here, not in config.yaml or the other files',
        '# in this folder. The installer checks those, and a repair or an update would put them back.',
        ''
    )
    [IO.File]::WriteAllText($LocalSettings, ($note -join "`r`n"), (New-Object System.Text.UTF8Encoding($false)))
    Ok 'made config.local.yaml, your own settings file'
}
$Icon = Join-Path $Root 'assets\jarvis.ico'
$UninstallIcon = Join-Path $Root 'assets\uninstall.ico'
if (-not (Test-Path $Icon) -or -not (Test-Path $UninstallIcon)) { & $VenvPy -m agent.app --make-icon | Out-Null }     # shipped; drawn only if missing
if (-not (Test-Path $Icon)) { Warn 'could not draw the app icon; shortcuts will use a plain one' }
function New-Shortcut($path, $target = $VenvPyw, $arguments = '-m agent.app', $description = 'Jarvis, your local voice assistant', $icon = $Icon) {
    $s = (New-Object -ComObject WScript.Shell).CreateShortcut($path)
    $s.TargetPath = $target
    $s.Arguments = $arguments
    $s.WorkingDirectory = $Root
    if (-not (Test-Path $icon)) { $icon = $Icon }
    if (Test-Path $icon) { $s.IconLocation = "$icon,0" }
    $s.Description = $description
    $s.Save()
}
$StartupDir = [Environment]::GetFolderPath('Startup')
# earlier names of the same app
foreach ($old in 'Local Voice Agent.lnk', 'Shiro.lnk') { Remove-Item (Join-Path $StartupDir $old) -ErrorAction SilentlyContinue }
foreach ($dir in [Environment]::GetFolderPath('Programs'), [Environment]::GetFolderPath('Desktop')) {
    Remove-Item (Join-Path $dir 'Shiro.lnk') -ErrorAction SilentlyContinue
}
New-Shortcut (Join-Path ([Environment]::GetFolderPath('Programs')) 'Jarvis.lnk')
$DesktopLink = Join-Path ([Environment]::GetFolderPath('Desktop')) 'Jarvis.lnk'
$StartupLink = Join-Path $StartupDir 'Jarvis.lnk'
$made = @('Start menu')
if ($NoDesktop) { Remove-Item $DesktopLink -ErrorAction SilentlyContinue } else { New-Shortcut $DesktopLink; $made += 'Desktop' }
if ($NoStartup) { Remove-Item $StartupLink -ErrorAction SilentlyContinue } else { New-Shortcut $StartupLink; $made += 'start at sign-in' }
Ok ($made -join ', ')

# With icons in this folder too (.cmd files can't have their own icon, so these shortcuts do)
$Uninstaller = Join-Path $Root 'Uninstall Jarvis.cmd'
$Cmd = Join-Path $env:SystemRoot 'System32\cmd.exe'
New-Shortcut (Join-Path $Root 'Jarvis.lnk')
New-Shortcut (Join-Path $Root 'Uninstall Jarvis.lnk') $Cmd ('/c "' + $Uninstaller + '"') 'Uninstall Jarvis' $UninstallIcon
# Repair: the same setup again; it puts back anything missing and skips what's fine
$SetupWindow = Join-Path $Root 'scripts\setup_window.ps1'
$Powershell = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
New-Shortcut (Join-Path $Root 'Repair Jarvis.lnk') $Powershell ('-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + $SetupWindow + '" -Launch') 'Repair Jarvis: install anything missing again'
# Install Jarvis.cmd isn't needed once he's installed (Repair Jarvis does the same, with an
# icon): hide it. Uninstall Jarvis.cmd stays in sight. Uninstalling shows Install again.
$InstallCmd = Join-Path $Root 'Install Jarvis.cmd'
if (Test-Path -LiteralPath $InstallCmd) { try { (Get-Item -LiteralPath $InstallCmd -Force).Attributes = 'Hidden, Archive' } catch { } }
New-Shortcut (Join-Path ([Environment]::GetFolderPath('Programs')) 'Uninstall Jarvis.lnk') $Cmd ('/c "' + $Uninstaller + '"') 'Uninstall Jarvis' $UninstallIcon
# the folder itself shows the Jarvis icon
try {
    $Ini = Join-Path $Root 'desktop.ini'
    if (Test-Path $Ini) { attrib -s -h $Ini }
    Set-Content -Path $Ini -Encoding Unicode -Value "[.ShellClassInfo]`r`nIconResource=assets\jarvis.ico,0`r`nInfoTip=Jarvis, your local voice assistant"
    attrib +s +h $Ini
    attrib +r $Root
    Ok 'Jarvis, Repair Jarvis and Uninstall Jarvis shortcuts (with icons) in this folder; Jarvis and Uninstall in the Start menu'
} catch { Warn "could not give the folder its icon: $($_.Exception.Message)" }

# In Settings > Apps > Installed apps, with its icon and an Uninstall button (for this user only)
$Version = (& $VenvPy -c "import agent; print(agent.__version__)" 2>$null)
$Key = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Jarvis'
try {
    New-Item -Path $Key -Force | Out-Null
    $values = @{
        DisplayName = 'Jarvis (local voice assistant)'; DisplayVersion = "$Version"; Publisher = 'R.Ankith Rao'
        InstallLocation = $Root; UninstallString = '"' + (Join-Path $Root 'Uninstall Jarvis.cmd') + '"'
        URLInfoAbout = 'https://github.com/ankith005/local-voice-agent'
    }
    if (Test-Path $Icon) { $values.DisplayIcon = $Icon }
    foreach ($name in $values.Keys) { Set-ItemProperty -Path $Key -Name $name -Value $values[$name] }
    Set-ItemProperty -Path $Key -Name NoModify -Value 1 -Type DWord
    Set-ItemProperty -Path $Key -Name NoRepair -Value 1 -Type DWord
    Ok 'listed in Settings > Apps, with an Uninstall button'
} catch { Warn "could not add Jarvis to Settings > Apps: $($_.Exception.Message)" }

# ------------------------------------------------------------------ 7. Start
Step 7 'Starting Jarvis'
# an older copy (tray or app) would block the new one: stop it first
Get-CimInstance Win32_Process -Filter "Name = 'pythonw.exe' OR Name = 'python.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -match 'agent\.(tray|app)' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
if (-not $NoStart) {
    Start-Process $VenvPyw -ArgumentList '-m', 'agent.app' -WorkingDirectory $Root
    Ok 'look for his face at the bottom right of your screen'
}

Write-Host ''
Report 'DONE' 'Jarvis is installed'
if ($Status) {
    Stop-Transcript | Out-Null
} else {
    Write-Host 'All done. This window closes in 10 seconds.' -ForegroundColor Green
    Stop-Transcript | Out-Null
    Start-Sleep -Seconds 10
}
