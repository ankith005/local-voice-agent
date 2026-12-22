# The setup window: what "Install Jarvis.cmd" opens.
#
# It runs scripts\install.ps1 hidden, with -Status <file>, and shows what that file says:
# the 7 steps with a tick as each one finishes, one progress bar, what is happening right now,
# and cards that explain the choices while you wait. The install itself (file fingerprints,
# signatures, hash-checked packages) is exactly the console installer's.
#
#   -Launch   (from Install Jarvis.cmd) start this window without a console behind it, then exit
#
# Plain ASCII on purpose: Windows PowerShell 5.1 misreads other characters in a script without
# a BOM, so symbols are written as [char] codes.
param([switch]$Launch)

$ErrorActionPreference = 'Continue'
$Root = Split-Path -Parent $PSScriptRoot
$Installer = Join-Path $PSScriptRoot 'install.ps1'

function Has-WindowsForms {
    try { Add-Type -AssemblyName System.Windows.Forms, System.Drawing -ErrorAction Stop; return $true }
    catch { return $false }
}

if ($Launch) {
    if (Has-WindowsForms) {
        # again, hidden: only the window shows, not a console
        $me = '-NoProfile -ExecutionPolicy Bypass -File "' + $PSCommandPath + '"'
        Start-Process -FilePath 'powershell.exe' -ArgumentList $me -WindowStyle Hidden -WorkingDirectory $Root
    } else {
        # no window toolkit (rare, e.g. Windows Server Core): the console installer, right here
        & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $Installer
    }
    exit 0
}

if (-not (Has-WindowsForms)) {
    Start-Process -FilePath 'powershell.exe' -ArgumentList ('-NoProfile -ExecutionPolicy Bypass -File "' + $Installer + '"')
    exit 0
}

# sharp text on high-DPI screens (otherwise Windows stretches the window and it looks blurry)
try {
    Add-Type -Namespace Jarvis -Name Dpi -MemberDefinition '[DllImport("user32.dll")] public static extern bool SetProcessDPIAware();' -ErrorAction Stop
    [void][Jarvis.Dpi]::SetProcessDPIAware()
} catch { }
[System.Windows.Forms.Application]::EnableVisualStyles()
$Scale = 1.0
try { $Scale = [System.Drawing.Graphics]::FromHwnd([IntPtr]::Zero).DpiX / 96.0 } catch { }
function S($n) { return [int][math]::Round($n * $Scale) }
function P($x, $y) { return New-Object System.Drawing.Point((S $x), (S $y)) }
function Z($w, $h) { return New-Object System.Drawing.Size((S $w), (S $h)) }

# ------------------------------------------------------------------ look
function Rgb($hex) { return [System.Drawing.ColorTranslator]::FromHtml($hex) }
$Bg = Rgb '#0b1220'; $Panel = Rgb '#131c2e'; $Track = Rgb '#1e2a40'
$Ink = Rgb '#eef3f9'; $Muted = Rgb '#93a6bc'; $Accent = Rgb '#2fd3ff'
$Good = Rgb '#4ade80'; $Warning = Rgb '#f2a33a'; $Bad = Rgb '#ff6b6b'
function Font($size, $style = 'Regular', $family = 'Segoe UI') {
    return New-Object System.Drawing.Font($family, $size, [System.Drawing.FontStyle]::$style)
}
$Tick = [string][char]0x2713; $Cross = [string][char]0x2715; $Dot = [string][char]0x25CB
$Spin = @([string][char]0x25D0, [string][char]0x25D3, [string][char]0x25D1, [string][char]0x25D2)
$Bullet = [string][char]0x25CF; $Middle = [string][char]0x00B7

# the 7 steps of install.ps1, and how much of the whole each one is (the model is the big one)
$Steps = @('Python', 'Python packages', 'Ollama', 'The AI model', 'Voice files', 'Shortcuts and icon', 'Finishing')
$Weights = @(8, 22, 12, 38, 14, 3, 3)

$Cards = @(
    @('Everything runs on your PC', 'Jarvis''s brain, his ears and his voice all run on this computer. What you say never leaves it, and once he''s set up he works without the internet.'),
    @('Why the download is big', 'About 6 GB in all: the AI model (about 3 GB), Ollama (about 2 GB), the Python packages and the voice files. It''s downloaded once; after that, nothing big is fetched again.'),
    @('What Ollama is', 'Ollama is a free program that runs AI models on your own PC. Jarvis uses it in the background, so you never need to open it or make an account.'),
    @('Why it takes a few minutes', 'Every package is checked against the fingerprint recorded when this version was released, so nothing changed along the way gets installed.'),
    @('Safe by design', 'Jarvis has safety rules nobody can switch off: dangerous commands are refused, Windows and system folders are protected, and risky actions need your click.'),
    @('No admin rights needed', 'Everything installs for your Windows account only, so Windows doesn''t ask to make changes to your PC.'),
    @('Then just talk to him', 'When he''s ready, say "Hey Jarvis" and what you want: "open YouTube", "what can you do?" or "start my morning routine". Or click his face and type.'),
    @('Routines', 'A routine is many steps with one name. Say "morning" and he opens your sites, apps and folders in order, and asks only if a step goes wrong.')
)

# ------------------------------------------------------------------ the window
$form = New-Object System.Windows.Forms.Form
$form.Text = 'Jarvis Setup'
$form.ClientSize = Z 820 560
$form.FormBorderStyle = 'FixedSingle'
$form.MaximizeBox = $false
$form.StartPosition = 'CenterScreen'
$form.BackColor = $Bg
$form.ForeColor = $Ink
$form.Font = Font 10
$IconPath = Join-Path $Root 'assets\jarvis.ico'
if (Test-Path $IconPath) { try { $form.Icon = New-Object System.Drawing.Icon($IconPath) } catch { } }

function Add-Label($text, $x, $y, $w, $h, $font, $color) {
    $l = New-Object System.Windows.Forms.Label
    $l.Text = $text; $l.Location = P $x $y
    $l.Size = Z $w $h; $l.Font = $font; $l.ForeColor = $color
    $l.BackColor = [System.Drawing.Color]::Transparent
    return $l
}

# header: the orb, the name, what this is
if (Test-Path $IconPath) {
    try {
        $pic = New-Object System.Windows.Forms.PictureBox
        $pic.Image = (New-Object System.Drawing.Icon($IconPath, 64, 64)).ToBitmap()
        $pic.SizeMode = 'Zoom'; $pic.Location = P 28 22
        $pic.Size = Z 60 60; $pic.BackColor = $Bg
        $form.Controls.Add($pic)
    } catch { }
}
$form.Controls.Add((Add-Label 'Jarvis' 100 22 400 36 (Font 20 'Bold') $Ink))
$form.Controls.Add((Add-Label 'Setting up your local voice assistant' 102 60 500 24 (Font 10) $Muted))

# left: the steps
$StepGlyphs = @(); $StepNames = @()
for ($i = 0; $i -lt $Steps.Count; $i++) {
    $y = 118 + $i * 46
    $g = Add-Label $Dot 30 $y 30 30 (Font 14 'Regular' 'Segoe UI Symbol') $Muted
    $n = Add-Label $Steps[$i] 62 ($y + 3) 230 26 (Font 11) $Muted
    $form.Controls.Add($g); $form.Controls.Add($n)
    $StepGlyphs += $g; $StepNames += $n
}

# right: now, the bar, the cards
$NowTitle = Add-Label 'Getting ready' 320 112 470 32 (Font 15 'Bold') $Ink
$NowText = Add-Label 'Checking the downloaded files...' 322 148 468 40 (Font 10) $Muted
$NowText.AutoEllipsis = $true
$form.Controls.Add($NowTitle); $form.Controls.Add($NowText)

$TrackBar = New-Object System.Windows.Forms.Panel
$TrackBar.Location = P 322 196; $TrackBar.Size = Z 468 10
$TrackBar.BackColor = $Track
$FillBar = New-Object System.Windows.Forms.Panel
$FillBar.Location = P 0 0; $FillBar.Size = Z 0 10
$FillBar.BackColor = $Accent
$TrackBar.Controls.Add($FillBar)
$form.Controls.Add($TrackBar)
$Overall = Add-Label '' 322 212 468 22 (Font 9) $Muted
$form.Controls.Add($Overall)

$CardBox = New-Object System.Windows.Forms.Panel
$CardBox.Location = P 322 250; $CardBox.Size = Z 468 190
$CardBox.BackColor = $Panel
$CardTitle = Add-Label '' 20 16 430 28 (Font 12 'Bold') $Accent
$CardText = Add-Label '' 20 50 430 100 (Font 10) $Ink
$CardDots = Add-Label '' 20 156 430 20 (Font 8 'Regular' 'Segoe UI Symbol') $Muted
$CardBox.Controls.Add($CardTitle); $CardBox.Controls.Add($CardText); $CardBox.Controls.Add($CardDots)
$form.Controls.Add($CardBox)

# bottom: details, and the buttons
$Details = New-Object System.Windows.Forms.LinkLabel
$Details.Text = 'Show details'; $Details.Location = P 28 508
$Details.Size = Z 200 24; $Details.LinkColor = $Muted; $Details.ActiveLinkColor = $Accent
$Details.BackColor = [System.Drawing.Color]::Transparent
$form.Controls.Add($Details)

function New-Button($text, $x, $primary) {
    $b = New-Object System.Windows.Forms.Button
    $b.Text = $text; $b.Location = P $x 498
    $b.Size = Z 140 40; $b.FlatStyle = 'Flat'; $b.Font = Font 10 'Bold'
    $b.FlatAppearance.BorderSize = 1
    if ($primary) { $b.BackColor = $Accent; $b.ForeColor = $Bg; $b.FlatAppearance.BorderColor = $Accent }
    else { $b.BackColor = $Panel; $b.ForeColor = $Ink; $b.FlatAppearance.BorderColor = $Track }
    $b.Cursor = [System.Windows.Forms.Cursors]::Hand
    return $b
}
$Primary = New-Button 'Start Jarvis' 650 $true
$Secondary = New-Button 'Cancel' 500 $false
$Primary.Visible = $false
$form.Controls.Add($Primary); $form.Controls.Add($Secondary)

# ------------------------------------------------------------------ state
$script:Child = $null
$script:StatusFile = Join-Path $Root 'logs\setup-status.txt'
$script:Pos = 0
$script:Partial = ''
$script:Current = 0           # the step running now (1-7), 0 before the first
$script:Pct = 0
$script:State = 'running'     # running, done, failed, cancelled
$script:Warned = @{}
$script:Started = Get-Date
$script:SpinAt = 0
$script:CardAt = 0
$script:CardShownAt = Get-Date
$script:Pinned = $false       # a card the installer asked to show (Ollama) stays a while

function Show-Card($i) {
    $script:CardAt = $i % $Cards.Count
    $CardTitle.Text = $Cards[$script:CardAt][0]
    $CardText.Text = $Cards[$script:CardAt][1]
    $dots = @()
    for ($k = 0; $k -lt $Cards.Count; $k++) { if ($k -eq $script:CardAt) { $dots += $Bullet } else { $dots += $Dot } }
    $CardDots.Text = ($dots -join '  ')
    $script:CardShownAt = Get-Date
}

function Set-Bar {
    $done = 0
    for ($k = 0; $k -lt $Steps.Count; $k++) {
        if ($k + 1 -lt $script:Current) { $done += $Weights[$k] }
        elseif ($k + 1 -eq $script:Current) { $done += $Weights[$k] * [math]::Min(100, $script:Pct) / 100 }
    }
    if ($script:State -eq 'done') { $done = 100 }
    $FillBar.Width = [int]($TrackBar.ClientSize.Width * [math]::Min(100, $done) / 100)
    $secs = [int]((Get-Date) - $script:Started).TotalSeconds
    $clock = '{0}:{1:d2}' -f [int][math]::Floor($secs / 60), ($secs % 60)
    $step = if ($script:Current -gt 0) { "Step $($script:Current) of 7" } else { 'Starting' }
    $Overall.Text = "$step  $Middle  $([int]$done)% overall  $Middle  $clock"
}

function Mark($i, $glyph, $color, $nameColor) {
    if ($i -lt 1 -or $i -gt $Steps.Count) { return }
    $StepGlyphs[$i - 1].Text = $glyph; $StepGlyphs[$i - 1].ForeColor = $color
    $StepNames[$i - 1].ForeColor = $nameColor
}

function Finish-Step {
    if ($script:Current -ge 1) {
        if ($script:Warned[$script:Current]) { Mark $script:Current '!' $Warning $Ink }
        else { Mark $script:Current $Tick $Good $Ink }
    }
}

function On-Line($line) {
    $kind, $rest = $line -split "`t", 2
    switch ($kind) {
        'STEP' {
            Finish-Step
            $n, $title = $rest -split "`t", 2
            $script:Current = [int]$n; $script:Pct = 0
            Mark $script:Current $Spin[0] $Accent $Ink
            $NowTitle.Text = $title
            $NowText.ForeColor = $Muted; $NowText.Text = 'Working...'
        }
        'SUB' { $NowText.ForeColor = $Muted; $NowText.Text = $rest }
        'PCT' { $script:Pct = [int]$rest }
        'OK' { $NowText.ForeColor = $Muted; $NowText.Text = $rest; $script:Pct = 100 }
        'WARN' { $script:Warned[$script:Current] = $true; $NowText.ForeColor = $Warning; $NowText.Text = $rest }
        'INFO' {
            $CardTitle.Text = 'Good to know'; $CardText.Text = $rest; $CardDots.Text = ''
            $script:CardShownAt = Get-Date; $script:Pinned = $true
        }
        'FAIL' { Show-Failure $rest }
        'DONE' { Show-Done }
    }
}

function Read-Status {
    if (-not (Test-Path -LiteralPath $script:StatusFile)) { return }
    try {
        $fs = [System.IO.File]::Open($script:StatusFile, 'Open', 'Read', 'ReadWrite')
        try {
            if ($fs.Length -le $script:Pos) { return }
            [void]$fs.Seek($script:Pos, 'Begin')
            $reader = New-Object System.IO.StreamReader($fs, [System.Text.Encoding]::UTF8)
            $chunk = $reader.ReadToEnd()
            $script:Pos = $fs.Length
        } finally { $fs.Dispose() }
    } catch { return }
    $chunk = $script:Partial + $chunk.Replace([string][char]0xFEFF, '')
    $lines = $chunk -split "`r?`n"
    $script:Partial = $lines[-1]                  # an unfinished last line waits for the rest
    if ($lines.Count -lt 2) { return }
    foreach ($line in $lines[0..($lines.Count - 2)]) { if ($line) { On-Line $line } }
}

function Show-Failure($why) {
    if ($script:State -ne 'running') { return }
    $script:State = 'failed'
    if ($script:Current -ge 1) { Mark $script:Current $Cross $Bad $Ink }
    $NowTitle.Text = 'Setup stopped'; $NowTitle.ForeColor = $Bad
    $NowText.ForeColor = $Muted; $NowText.Text = 'Nothing is broken: fix the problem below, then press Try again.'
    $CardTitle.Text = 'What happened'; $CardTitle.ForeColor = $Bad
    $CardText.Text = $why; $CardDots.Text = 'Show details (bottom left) has the full log.'
    $Primary.Text = 'Try again'; $Primary.Visible = $true
    $Secondary.Text = 'Close'; $Secondary.Location = P 500 498
    $FillBar.BackColor = $Bad
}

function Show-Done {
    if ($script:State -ne 'running') { return }
    $script:State = 'done'
    Finish-Step
    for ($k = 1; $k -le $Steps.Count; $k++) { if ($StepGlyphs[$k - 1].Text -ne '!') { Mark $k $Tick $Good $Ink } }
    $NowTitle.Text = 'Jarvis is ready'
    $NowText.ForeColor = $Muted; $NowText.Text = 'He starts by himself when you sign in to Windows.'
    $CardTitle.ForeColor = $Accent; $CardTitle.Text = 'Say "Hey Jarvis"'
    $CardText.Text = 'His face sits at the bottom right of your screen. Say "Hey Jarvis", then what you want, or click his face and type. Right-click it for routines, sleep and more.'
    $CardDots.Text = ''
    $FillBar.BackColor = $Good
    $Primary.Text = 'Start Jarvis'; $Primary.Visible = $true
    $Secondary.Text = 'Close'; $Secondary.Location = P 500 498
    Set-Bar
}

function Start-Install {
    $script:State = 'running'; $script:Current = 0; $script:Pct = 0; $script:Pos = 0; $script:Partial = ''
    $script:Warned = @{}; $script:Started = Get-Date; $script:Pinned = $false
    for ($k = 1; $k -le $Steps.Count; $k++) { Mark $k $Dot $Muted $Muted }
    $NowTitle.ForeColor = $Ink; $NowTitle.Text = 'Getting ready'
    $NowText.ForeColor = $Muted; $NowText.Text = 'Checking the downloaded files...'
    $CardTitle.ForeColor = $Accent; $FillBar.BackColor = $Accent
    $Primary.Visible = $false; $Secondary.Text = 'Cancel'; $Secondary.Location = P 650 498
    Show-Card 0
    New-Item -ItemType Directory -Force -Path (Join-Path $Root 'logs') | Out-Null
    [System.IO.File]::WriteAllText($script:StatusFile, '')
    $arguments = '-NoProfile -ExecutionPolicy Bypass -File "' + $Installer + '" -NoStart -Status "' + $script:StatusFile + '"'
    try {
        $script:Child = Start-Process -FilePath 'powershell.exe' -ArgumentList $arguments -WindowStyle Hidden -WorkingDirectory $Root -PassThru -ErrorAction Stop
        $null = $script:Child.Handle                                # so its exit code can be read later
    } catch {
        $script:Child = $null
        Show-Failure ('The installer could not start: ' + $_.Exception.Message)
    }
    Set-Bar
}

function Stop-Install {
    if ($script:Child -and -not $script:Child.HasExited) {
        # the installer and everything it started (pip, winget, the model download)
        & taskkill.exe /PID $script:Child.Id /T /F 2>&1 | Out-Null
    }
}

# ------------------------------------------------------------------ what the buttons do
$Details.Add_LinkClicked({
    $log = Join-Path $Root 'logs\install.log'
    if (Test-Path $log) { Start-Process notepad.exe -ArgumentList ('"' + $log + '"') }
})
$CardBox.Add_Click({ if ($script:State -eq 'running') { $script:Pinned = $false; Show-Card ($script:CardAt + 1) } })
$CardText.Add_Click({ if ($script:State -eq 'running') { $script:Pinned = $false; Show-Card ($script:CardAt + 1) } })

$Primary.Add_Click({
    if ($script:State -eq 'failed') { Start-Install; return }
    if ($script:State -eq 'done') {
        $pyw = Join-Path $Root '.venv\Scripts\pythonw.exe'
        if (Test-Path $pyw) { Start-Process -FilePath $pyw -ArgumentList '-m', 'agent.app' -WorkingDirectory $Root }
        $form.Close()
    }
})
$Secondary.Add_Click({ $form.Close() })

$form.Add_FormClosing({
    param($sender, $e)
    if ($script:State -ne 'running') { return }
    $answer = [System.Windows.Forms.MessageBox]::Show($form,
        'Stop installing Jarvis? You can run Install Jarvis again later; it carries on from where it stopped.',
        'Jarvis Setup', 'YesNo', 'Question')
    if ($answer -ne 'Yes') { $e.Cancel = $true; return }
    $script:State = 'cancelled'
    Stop-Install
})

# ------------------------------------------------------------------ the clock: read, spin, cards
$timer = New-Object System.Windows.Forms.Timer
$timer.Interval = 250
$timer.Add_Tick({
    Read-Status
    if ($script:State -eq 'running') {
        $script:SpinAt = ($script:SpinAt + 1) % $Spin.Count
        if ($script:Current -ge 1) { $StepGlyphs[$script:Current - 1].Text = $Spin[$script:SpinAt] }
        $wait = if ($script:Pinned) { 15 } else { 9 }
        if (((Get-Date) - $script:CardShownAt).TotalSeconds -ge $wait) { $script:Pinned = $false; Show-Card ($script:CardAt + 1) }
        if ($script:Child -and $script:Child.HasExited) {
            Read-Status                                   # anything written just before it ended
            if ($script:State -eq 'running') {
                if ($script:Child.ExitCode -eq 0) { Show-Done }
                else { Show-Failure ('The installer stopped unexpectedly (code ' + $script:Child.ExitCode + '). Show details has the log.') }
            }
        }
        Set-Bar
    }
})

$form.Add_Shown({ Start-Install; $timer.Start(); $form.Activate() })
[void][System.Windows.Forms.Application]::Run($form)
$timer.Stop()
