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
param([switch]$NoStart)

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

function Step($n, $text) { Write-Host ''; Write-Host "[$n/7] $text" -ForegroundColor Cyan }
function Ok($text) { Write-Host "      OK  $text" -ForegroundColor Green }
function Warn($text) { Write-Host "      !   $text" -ForegroundColor Yellow }
function Fail($text) {
    Write-Host ''
    Write-Host "Setup stopped: $text" -ForegroundColor Red
    Write-Host "Details: $LogFile"
    Stop-Transcript | Out-Null
    Read-Host 'Press Enter to close'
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
    Write-Host '      OK  every file matches the release' -ForegroundColor Green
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
    Write-Host "      Installing $what (this can take a few minutes)..."
    winget install --id $id -e --silent --accept-source-agreements --accept-package-agreements --disable-interactivity @extra
    Refresh-Path
}

Write-Host 'Installing Jarvis. You can leave this window alone; it closes by itself when done.' -ForegroundColor White

# Files from a downloaded zip carry a "came from the internet" mark, and Windows then asks
# about every script. They are the files you chose to install, so clear the mark once.
Get-ChildItem -Path $Root -Recurse -File -ErrorAction SilentlyContinue |
    Where-Object { $_.FullName -notlike '*\.venv\*' } | Unblock-File -ErrorAction SilentlyContinue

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
Step 2 'Python packages (the first time this downloads a few hundred MB)'
& $VenvPy -m pip install --upgrade pip --quiet --disable-pip-version-check
if (Test-Path (Join-Path $Root 'requirements.lock')) {
    # exact versions, and pip refuses any file whose hash isn't the one recorded
    Write-Host '      requirements.lock (exact versions, checked by hash)'
    & $VenvPy -m pip install --require-hashes -r requirements.lock --quiet --disable-pip-version-check
    if ($LASTEXITCODE -ne 0) { Fail 'installing the packages (a package did not match its recorded hash, or the download failed)' }
} else {
    Warn 'no requirements.lock (a developer copy): installing the newest allowed versions, not checked by hash'
    foreach ($file in 'requirements.txt', 'requirements-voice.txt', 'requirements-app.txt') {
        Write-Host "      $file"
        & $VenvPy -m pip install -r $file --quiet --disable-pip-version-check
        if ($LASTEXITCODE -ne 0) { Fail "installing the packages in $file" }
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
$Ollama = Find-Ollama
if (-not $Ollama) {
    Winget-Install 'Ollama.Ollama' 'Ollama'
    $Ollama = Find-Ollama
    if (-not $Ollama) { Fail 'Ollama could not be installed. Get it from ollama.com, then run this again.' }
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
    Write-Host '      Downloading (a few GB, once)...'
    & $Ollama pull $Model
    if ($LASTEXITCODE -ne 0) { Fail "downloading $Model" }
    Ok 'downloaded'
}

# ------------------------------------------------------------------ 5. Voice files
Step 5 'Voice files (wake word, speech recognition, the voice)'
& $VenvPy -m agent.voice download
if ($LASTEXITCODE -ne 0) { Warn 'voice files did not download; Jarvis will work by typing. Run this again later.' }
else { Ok 'voice ready' }

# ------------------------------------------------------------------ 6. Icon and shortcuts
Step 6 'App icon and shortcuts'
$Icon = Join-Path $Root 'assets\jarvis.ico'
if (-not (Test-Path $Icon)) { & $VenvPy -m agent.app --make-icon | Out-Null }     # shipped; drawn only if missing
if (-not (Test-Path $Icon)) { Warn 'could not draw the app icon; shortcuts will use a plain one' }
function New-Shortcut($path, $target = $VenvPyw, $arguments = '-m agent.app', $description = 'Jarvis, your local voice assistant') {
    $s = (New-Object -ComObject WScript.Shell).CreateShortcut($path)
    $s.TargetPath = $target
    $s.Arguments = $arguments
    $s.WorkingDirectory = $Root
    if (Test-Path $Icon) { $s.IconLocation = "$Icon,0" }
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
New-Shortcut (Join-Path ([Environment]::GetFolderPath('Desktop')) 'Jarvis.lnk')
New-Shortcut (Join-Path $StartupDir 'Jarvis.lnk')
Ok 'Start menu, Desktop, and start at sign-in'

# With icons in this folder too (.cmd files can't have their own icon, so these shortcuts do)
$Uninstaller = Join-Path $Root 'Uninstall Jarvis.cmd'
$Cmd = Join-Path $env:SystemRoot 'System32\cmd.exe'
New-Shortcut (Join-Path $Root 'Jarvis.lnk')
New-Shortcut (Join-Path $Root 'Uninstall Jarvis.lnk') $Cmd ('/c "' + $Uninstaller + '"') 'Uninstall Jarvis'
New-Shortcut (Join-Path ([Environment]::GetFolderPath('Programs')) 'Uninstall Jarvis.lnk') $Cmd ('/c "' + $Uninstaller + '"') 'Uninstall Jarvis'
# the folder itself shows the Jarvis icon
try {
    $Ini = Join-Path $Root 'desktop.ini'
    if (Test-Path $Ini) { attrib -s -h $Ini }
    Set-Content -Path $Ini -Encoding Unicode -Value "[.ShellClassInfo]`r`nIconResource=assets\jarvis.ico,0`r`nInfoTip=Jarvis, your local voice assistant"
    attrib +s +h $Ini
    attrib +r $Root
    Ok 'Jarvis and Uninstall shortcuts (with icons) in this folder and the Start menu'
} catch { Warn "could not give the folder its icon: $($_.Exception.Message)" }

# In Settings > Apps > Installed apps, with its icon and an Uninstall button (for this user only)
$Version = (& $VenvPy -c "import agent; print(agent.__version__)" 2>$null)
$Key = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Jarvis'
try {
    New-Item -Path $Key -Force | Out-Null
    $values = @{
        DisplayName = 'Jarvis (local voice assistant)'; DisplayVersion = "$Version"; Publisher = 'local-voice-agent'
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
Write-Host 'All done. This window closes in 10 seconds.' -ForegroundColor Green
Stop-Transcript | Out-Null
Start-Sleep -Seconds 10
