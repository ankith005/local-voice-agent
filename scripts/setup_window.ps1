# The setup window: what "Install Jarvis.cmd" (and the Repair Jarvis shortcut) opens.
#
# Three pages, like a modern app installer:
#   1. Welcome     where it installs, how big, how long, free space; Desktop / sign-in choices;
#                  warnings (the folder is in OneDrive, not enough space). Nothing starts until Install.
#   2. Installing  the 7 steps, one progress bar, what's happening now, cards about the choices.
#   3. Finished    a tick, how long it took, Start Jarvis now, Finish. (Or: what went wrong, Try again.)
#
# The install itself is scripts\install.ps1, run hidden with -Status <file>; this window shows
# what that file says. Its checks (file fingerprints, signatures, hash-checked packages) are the
# console installer's. The look and the moving parts are in scripts\ui_common.ps1.
#
#   -Launch   (from Install Jarvis.cmd) start this window without a console behind it, then exit
#
# Plain ASCII on purpose: Windows PowerShell 5.1 misreads other characters in a script without a
# BOM, so symbols are written as [char] codes.
param([switch]$Launch)

$ErrorActionPreference = 'Continue'
$Root = Split-Path -Parent $PSScriptRoot
$Installer = Join-Path $PSScriptRoot 'install.ps1'

# Ankith's note (one of the cards while it installs, and a line on the last page)
$Maker = 'R.Ankith Rao'
$LinkedIn = 'https://www.linkedin.com/in/ankith-ranuva-b790a7205/'      # empty: no link shown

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

# A log of this window, so a problem that stops it showing can still be found
New-Item -ItemType Directory -Force -Path (Join-Path $Root 'logs') | Out-Null
try { Start-Transcript -Path (Join-Path $Root 'logs\setup-window.log') | Out-Null } catch { }

. (Join-Path $PSScriptRoot 'ui_common.ps1')
Init-Ui 'RAnkithRao.Jarvis.Setup'

# the 7 steps of install.ps1, and how much of the whole each one is (the model is the big one)
$Steps = @('Python', 'Python packages', 'Ollama', 'The AI model', 'Voice files', 'Shortcuts and icon', 'Finishing')
$Weights = @(8, 22, 12, 38, 14, 3, 3)

$Cards = @(
    @('Everything runs on your PC', 'Jarvis''s brain, his ears and his voice all run on this computer. What you say never leaves it, and once he''s set up he works without the internet.'),
    @('Why the download is big', 'About 6 GB in all: the AI model (about 3 GB), Ollama (about 2 GB), the Python packages and the voice files. It''s downloaded once; after that, nothing big is fetched again.'),
    @('What Ollama is', 'Ollama is a free program that runs AI models on your own PC. Jarvis uses it in the background, so you never need to open it or make an account.'),
    @('Why it takes a few minutes', 'Every package is checked against the fingerprint recorded when this version was released, so nothing changed along the way gets installed.'),
    @('A note from Ankith', 'Thank you for installing Jarvis! I built him to run my PC by voice, privately, with nothing leaving it. I hope he saves you some clicks. Ideas and bugs are very welcome.'),
    @('Safe by design', 'Jarvis has safety rules nobody can switch off: dangerous commands are refused, Windows and system folders are protected, and risky actions need your click.'),
    @('No admin rights needed', 'Everything installs for your Windows account only, so Windows doesn''t ask to make changes to your PC.'),
    @('Then just talk to him', 'When he''s ready, say "Hey Jarvis" and what you want: "open YouTube", "what can you do?" or "start my morning routine". Or click his face and type.'),
    @('Routines', 'A routine is many steps with one name. Say "morning" and he opens your sites, apps and folders in order, and asks only if a step goes wrong.'),
    @('Your settings', 'Change anything in config.local.yaml in the Jarvis folder: add only the lines you want, and they win. A small request: please leave config.yaml and the other files as they are, since a repair or an update would put them back.')
)
$NoteCard = 4         # the card that gets the LinkedIn link

# ------------------------------------------------------------------ what we know before starting
$Version = Read-Version
$Repair = Test-Path (Join-Path $Root '.venv\Scripts\python.exe')       # installed before: repair
$FreeGB = $null
try { $FreeGB = [math]::Round((New-Object System.IO.DriveInfo([IO.Path]::GetPathRoot($Root))).AvailableFreeSpace / 1GB) } catch { }
$Drive = [IO.Path]::GetPathRoot($Root).TrimEnd('\')
$InOneDrive = $false
foreach ($od in @($env:OneDrive, $env:OneDriveConsumer, $env:OneDriveCommercial)) {
    if ($od -and $Root.StartsWith($od.TrimEnd('\') + '\', [StringComparison]::OrdinalIgnoreCase)) { $InOneDrive = $true }
}
$LowSpace = ($FreeGB -ne $null -and $FreeGB -lt 8 -and -not $Repair)

# ------------------------------------------------------------------ the window
$form = New-Window $(if ($Repair) { 'Repair Jarvis' } else { 'Jarvis Setup' })
$SidePanel = Add-Brand $form $Version
$Stepper = Add-Stepper $SidePanel 30 262 240 $Steps

# ---- page 1: welcome
$Welcome = New-Page $form
$wTitle = if ($Repair) { 'Repair Jarvis' } else { 'Install Jarvis' }
$wText = if ($Repair) { 'Choose how to fix Jarvis. Your settings, routines and the AI model are kept either way.' }
         else { 'Jarvis runs entirely on this PC: his brain, his ears and his voice. Nothing you say leaves it, and once he''s installed he works without the internet.' }
[void](Add-Label $Welcome $wTitle 0 44 500 40 (Font 20 'Bold') $Ink)
[void](Add-Label $Welcome $wText 0 90 500 52 (Font 10.5) $Muted)
$Info = Add-Card $Welcome 0 170 500 168
$Info.Visible = -not $Repair                  # repair shows the two choices in its place
$rows = @(
    @('Installs to', $Root, $Ink),
    @('Downloads', $(if ($Repair) { 'Only what''s missing' } else { 'About 6 GB, once' }), $Ink),
    @('Takes', $(if ($Repair) { 'A minute or two' } else { '5 to 15 minutes, depending on your internet' }), $Ink)
)
$spaceText = if ($FreeGB -ne $null) { "$FreeGB GB on $Drive" } else { 'unknown' }
if ($FreeGB -ne $null -and -not $LowSpace) { $spaceText += "  $Tick" }
$rows += , @('Free space', $spaceText, $(if ($LowSpace) { $Warning } else { $Good }))
for ($i = 0; $i -lt $rows.Count; $i++) {
    $y = 16 + $i * 38
    [void](Add-Label $Info $rows[$i][0] 20 ($y + 2) 110 24 (Font 9.5) $Muted)
    $v = Add-Label $Info $rows[$i][1] 130 $y 350 26 (Font 10.5) $rows[$i][2]
    $v.AutoEllipsis = $true
}
$warn = ''
if ($InOneDrive) {
    $warn = 'This folder is in OneDrive, which would upload Jarvis''s 6 GB of files and can lock them while he runs. Better: move the Jarvis folder outside OneDrive (for example C:\Users\you\Apps), then run Install Jarvis from there.'
} elseif ($LowSpace) {
    $warn = "Only $FreeGB GB free on $Drive. Jarvis needs about 10 GB: free some space first, or the download may stop halfway."
}
if ($Repair -and $InOneDrive) { $warn = 'This folder is in OneDrive, which can lock Jarvis''s files. Better: move it outside OneDrive.' }
$WarnLabel = Add-Label $Welcome $warn 0 346 500 52 (Font 9.5) $Warning
# Repair: fix what's missing, or delete and install it all fresh
$FixChoice = Add-Choice $Welcome 'Repair' 'Checks everything and puts back only what''s missing or broken. Usually under a minute.' 0 148 500 86 $true
$CleanChoice = Add-Choice $Welcome 'Clean reinstall' 'Deletes the Python packages and voice files, then downloads and installs them fresh (about 1.5 GB). For when Repair didn''t help.' 0 242 500 86
Set-ChoiceGroup @($FixChoice, $CleanChoice)
$ResetBox = Add-Check $Welcome 'Also reset my settings and routines (a copy goes to Documents)' 0 336 500 $false
$ResetBox.Visible = $false
foreach ($c in $FixChoice, $CleanChoice) { $c.Visible = $Repair }
if ($Repair) { $WarnLabel.Location = P 0 372; $WarnLabel.Size = Z 500 30 }
$DesktopBox = Add-Check $Welcome 'Put a shortcut on the Desktop' 0 404 480
$StartupBox = Add-Check $Welcome 'Start Jarvis when I sign in to Windows' 0 438 480
[void](Add-Label $Welcome 'No admin rights needed. Everything installs for your Windows account only.' 0 474 500 22 (Font 9) $Muted)
$WelcomeCancel = Add-Button $Welcome 'Cancel' 210 510 130 'plain'
$InstallButton = Add-Button $Welcome $(if ($Repair) { 'Repair' } else { 'Install' }) 350 510 150 'primary'
$onChoice = {
    param($chosen)
    $clean = ($chosen -eq $CleanChoice)
    $ResetBox.Visible = $clean; if (-not $clean) { $ResetBox.Checked = $false }
    Set-ButtonText $InstallButton $(if ($clean) { 'Reinstall' } else { 'Repair' })
}
$FixChoice.Tag.OnSelect = $onChoice; $CleanChoice.Tag.OnSelect = $onChoice

# ---- page 2: installing (and, if it fails, what went wrong)
$Progress = New-Page $form
$NowTitle = Add-Label $Progress 'Getting ready' 0 44 500 40 (Font 20 'Bold') $Ink
$NowText = Add-Label $Progress 'Checking the downloaded files...' 0 88 500 36 (Font 10.5) $Muted
$NowText.AutoEllipsis = $true
$Bar = Add-Bar $Progress 0 128 500
$Overall = Add-Label $Progress '' 0 146 500 22 (Font 9) $Muted
$Carousel = Add-Carousel $Progress 0 196 500 230
$Details = Add-Link $Progress 'Show details' 0 522 160
$Secondary = Add-Button $Progress 'Cancel' 350 510 150 'plain'
$Primary = Add-Button $Progress 'Try again' 190 510 150 'primary'
$Primary.Visible = $false

# ---- page 3: finished
$Finished = New-Page $form
$Badge = New-Object System.Windows.Forms.Panel
$Badge.Location = P 0 44; $Badge.Size = Z 66 66; $Badge.BackColor = $Bg
Smooth $Badge
$Badge.Add_Paint({
    param($sender, $e)
    $g = $e.Graphics; $g.SmoothingMode = 'AntiAlias'; $g.Clear($sender.BackColor)
    $s = $sender.Width
    $fill = New-Object System.Drawing.SolidBrush((Rgb '#133524')); $g.FillEllipse($fill, 1, 1, $s - 3, $s - 3); $fill.Dispose()
    $pen = New-Object System.Drawing.Pen($Good, [float](S 2)); $g.DrawEllipse($pen, 1, 1, $s - 3, $s - 3); $pen.Dispose()
    $tick = New-Object System.Drawing.Pen($Good, [float](S 5))
    $tick.StartCap = 'Round'; $tick.EndCap = 'Round'; $tick.LineJoin = 'Round'
    $points = [System.Drawing.PointF[]]@((New-Object System.Drawing.PointF(($s * 0.28), ($s * 0.52))),
                                         (New-Object System.Drawing.PointF(($s * 0.44), ($s * 0.68))),
                                         (New-Object System.Drawing.PointF(($s * 0.73), ($s * 0.33))))
    $g.DrawLines($tick, $points); $tick.Dispose()
})
$Finished.Controls.Add($Badge)
$DoneTitle = Add-Label $Finished 'Jarvis is ready' 0 128 500 40 (Font 20 'Bold') $Ink
$DoneText = Add-Label $Finished '' 0 174 500 52 (Font 10.5) $Muted
$Tip = Add-Card $Finished 0 236 500 144
[void](Add-Label $Tip 'Say "Hey Jarvis"' 22 16 456 30 (Font 12 'Bold') $Accent)
[void](Add-Label $Tip 'His face sits at the bottom right of your screen. Say "Hey Jarvis", then what you want, or click his face and type. Right-click it for routines and more.' 22 54 456 80 (Font 10.5) $Ink)
$StartNow = Add-Check $Finished 'Start Jarvis now' 0 404 300
$MadeBy = Add-Link $Finished '' 0 450 500 $Accent
$MadeBy.ForeColor = $Muted
if ($LinkedIn) {
    $MadeBy.Text = "Made by $Maker  $Middle  LinkedIn"
    $MadeBy.LinkArea = New-Object System.Windows.Forms.LinkArea(($MadeBy.Text.Length - 8), 8)
} else {
    $MadeBy.Text = "Made by $Maker"; $MadeBy.LinkArea = New-Object System.Windows.Forms.LinkArea(0, 0)
}
$DoneDetails = Add-Link $Finished 'Show details' 0 522 160
$FinishButton = Add-Button $Finished 'Finish' 350 510 150 'primary'

function Show-Page($page) {
    foreach ($p in @($Welcome, $Progress, $Finished)) { $p.Visible = ($p -eq $page) }
}

# ------------------------------------------------------------------ state
$script:Child = $null
$script:StatusFile = Join-Path $Root 'logs\setup-status.txt'
$script:Pos = 0
$script:Partial = ''
$script:Current = 0           # the step running now (1-7), 0 before the first
$script:Pct = 0
$script:State = 'welcome'     # welcome, running, done, failed, cancelled
$script:Warned = @{}
$script:Started = Get-Date
$script:Percent = 0
$script:CardAt = 0
$script:CardShownAt = Get-Date
$script:Pinned = $false       # a card the installer asked to show (Ollama) stays a while

function Show-Card($i) {
    $script:CardAt = $i % $Cards.Count
    $link = if ($script:CardAt -eq $NoteCard -and $LinkedIn) { $LinkedIn } else { '' }
    Show-CarouselCard $Carousel $Cards[$script:CardAt][0] $Cards[$script:CardAt][1] $script:CardAt $Cards.Count $Accent $link 'Connect on LinkedIn'
    $script:CardShownAt = Get-Date
}

function Clock {
    $secs = [int]((Get-Date) - $script:Started).TotalSeconds
    return '{0}:{1:d2}' -f [int][math]::Floor($secs / 60), ($secs % 60)
}

function Set-Bar {
    $done = 0
    for ($k = 0; $k -lt $Steps.Count; $k++) {
        if ($k + 1 -lt $script:Current) { $done += $Weights[$k] }
        elseif ($k + 1 -eq $script:Current) { $done += $Weights[$k] * [math]::Min([double]100, $script:Pct) / 100 }
    }
    if ($script:State -eq 'done') { $done = 100 }
    $script:Percent = [math]::Min([double]100, $done)
    Set-BarValue $Bar $script:Percent
    $Bar.Tag.Busy = ($script:State -eq 'running')
    $step = if ($script:Current -gt 0) { "Step $($script:Current) of 7" } else { 'Starting' }
    $Overall.Text = "$step  $Middle  $([int]$script:Percent)% overall  $Middle  $(Clock)"
}

function Finish-Step {
    if ($script:Current -ge 1) {
        $state = if ($script:Warned[$script:Current]) { 'warn' } else { 'done' }
        Set-StepState $Stepper $script:Current $state
    }
}

function On-Line($line) {
    $kind, $rest = $line -split "`t", 2
    switch ($kind) {
        'STEP' {
            Finish-Step
            $n, $title = $rest -split "`t", 2
            $script:Current = [int]$n; $script:Pct = 0
            Set-StepState $Stepper $script:Current 'now'
            $NowTitle.Text = ($title -replace '\s*\(.*$', '')        # "Ollama (runs the AI ...)" -> "Ollama"
            $NowText.ForeColor = $Muted; $NowText.Text = 'Working...'
        }
        'SUB' { $NowText.ForeColor = $Muted; $NowText.Text = $rest }
        'PCT' { $script:Pct = [int]$rest }
        'OK' { $NowText.ForeColor = $Muted; $NowText.Text = $rest; $script:Pct = 100 }
        'WARN' { $script:Warned[$script:Current] = $true; $NowText.ForeColor = $Warning; $NowText.Text = $rest }
        'INFO' {
            Show-CarouselCard $Carousel 'Good to know' $rest $script:CardAt $Cards.Count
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
    if ($script:Current -ge 1) { Set-StepState $Stepper $script:Current 'fail' }
    $NowTitle.Text = 'Setup stopped'; $NowTitle.ForeColor = $Bad
    $NowText.ForeColor = $Muted; $NowText.Text = 'Nothing is broken. Fix the problem below, then press Try again.'
    Show-CarouselCard $Carousel 'What happened' $why 0 0 $Bad
    $Bar.Tag.Color = $Bad; $Bar.Tag.Busy = $false; $Bar.Invalidate()
    Set-ButtonText $Primary 'Try again'; $Primary.Visible = $true
    Set-ButtonText $Secondary 'Close'
    if ($why -match '^no internet') { Show-Offline 'stopped' }
}

# ------------------------------------------------------------------ no internet
function Show-Offline($when) {
    $script:OfflineTries++
    $heading = if ($script:OfflineTries -gt 1) { 'Still offline' } else { 'You''re offline' }
    # $when: 'install' (before a first install), 'clean' (before a clean reinstall),
    # 'repair' (before a repair), 'stopped' (the installer stopped for it)
    $retry = @('Try again', 'primary', { Start-Install })
    switch ($when) {
        'install' { Show-Overlay $form $heading 'Jarvis needs the internet once, to download about 6 GB. Connect to Wi-Fi or a cable, then press Try again. After that he works offline.' @(@('Cancel', 'secondary', $null), $retry) }
        'clean'   { Show-Overlay $form $heading 'A clean reinstall deletes the Python packages and voice files and downloads them again, so it needs the internet. Connect, then press Try again.' @(@('Cancel', 'secondary', $null), $retry) }
        'repair'  { Show-Overlay $form $heading 'Repair can still check what''s installed, but it can''t download anything that''s missing. Connect for a full repair, or carry on offline.' @(@('Continue offline', 'secondary', { Begin-Install }), $retry) }
        default   { Show-Overlay $form $heading 'Setup needs the internet to download what''s missing. Connect to Wi-Fi or a cable, then press Try again.' @(@('Not now', 'secondary', $null), $retry) }
    }
}
function Is-Clean { return $Repair -and $CleanChoice.Tag.Selected }

function Show-Done {
    if ($script:State -ne 'running') { return }
    $script:State = 'done'
    Finish-Step
    for ($k = 1; $k -le $Steps.Count; $k++) { if ($Stepper.Tag.States[$k - 1] -ne 'warn') { Set-StepState $Stepper $k 'done' } }
    $secs = [int]((Get-Date) - $script:Started).TotalSeconds
    $took = if ($secs -ge 60) { '{0} min {1} s' -f [int][math]::Floor($secs / 60), ($secs % 60) } else { "$secs s" }
    $atSignIn = if ($StartupBox.Checked) { 'He starts by himself when you sign in to Windows. ' } else { '' }
    $what = if (Is-Clean) { 'He''s reinstalled fresh. ' } elseif ($Repair) { 'He''s repaired. ' } else { 'He''s installed. ' }
    $DoneText.Text = "$what$($atSignIn)Took $took."
    $DoneTitle.Text = if (Is-Clean) { 'Jarvis is reinstalled' } elseif ($Repair) { 'Jarvis is repaired' } else { 'Jarvis is ready' }
    $Bar.Tag.Color = $Good
    Set-Bar
    Show-Page $Finished
}

function Start-Install {
    # the internet first: offline, a message over the whole window says so
    $form.Cursor = [System.Windows.Forms.Cursors]::WaitCursor
    $online = Test-Online
    $form.Cursor = [System.Windows.Forms.Cursors]::Default
    if (-not $online) {
        Show-Page $Welcome
        if (Is-Clean) { Show-Offline 'clean' } elseif ($Repair) { Show-Offline 'repair' } else { Show-Offline 'install' }
        return
    }
    $script:OfflineTries = 0
    Begin-Install
}

function Begin-Install {
    $script:State = 'running'; $script:Current = 0; $script:Pct = 0; $script:Pos = 0; $script:Partial = ''
    $script:Warned = @{}; $script:Started = Get-Date; $script:Pinned = $false
    for ($k = 1; $k -le $Steps.Count; $k++) { Set-StepState $Stepper $k 'todo' }
    $NowTitle.ForeColor = $Ink; $NowTitle.Text = 'Getting ready'
    $NowText.ForeColor = $Muted; $NowText.Text = 'Checking the downloaded files...'
    $Bar.Tag.Color = $Accent; $Bar.Tag.Shown = 0.0
    $Primary.Visible = $false; Set-ButtonText $Secondary 'Cancel'
    Show-Card 0
    Show-Page $Progress
    New-Item -ItemType Directory -Force -Path (Join-Path $Root 'logs') | Out-Null
    [System.IO.File]::WriteAllText($script:StatusFile, '')
    $options = ''
    if (-not $DesktopBox.Checked) { $options += ' -NoDesktop' }
    if (-not $StartupBox.Checked) { $options += ' -NoStartup' }
    if (Is-Clean) { $options += ' -Clean'; if ($ResetBox.Checked) { $options += ' -ResetSettings' } }
    $arguments = '-NoProfile -ExecutionPolicy Bypass -File "' + $Installer + '" -NoStart -Status "' + $script:StatusFile + '"' + $options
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
$openLog = {
    $log = Join-Path $Root 'logs\install.log'
    if (Test-Path $log) { Start-Process notepad.exe -ArgumentList ('"' + $log + '"') }
}
$Details.Add_LinkClicked($openLog)
$DoneDetails.Add_LinkClicked($openLog)
$MadeBy.Add_LinkClicked({ if ($LinkedIn) { Start-Process $LinkedIn } })
$Carousel.Tag.OnClick = { if ($script:State -eq 'running') { $script:Pinned = $false; Show-Card ($script:CardAt + 1) } }

$InstallButton.Add_Click({ Start-Install })
$WelcomeCancel.Add_Click({ $form.Close() })
$Primary.Add_Click({ if ($script:State -eq 'failed') { Start-Install } })
$Secondary.Add_Click({ $form.Close() })
$FinishButton.Add_Click({
    if ($StartNow.Checked) {
        $pyw = Join-Path $Root '.venv\Scripts\pythonw.exe'
        if (Test-Path $pyw) { Start-Process -FilePath $pyw -ArgumentList '-m', 'agent.app' -WorkingDirectory $Root }
    }
    $form.Close()
})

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

# ------------------------------------------------------------------ the clock: 30 frames a second
# Every frame: the moving parts. Every 8th (about 4 a second): read the installer's news.
$script:Frame = 0
$script:LastTick = Get-Date
$timer = New-Object System.Windows.Forms.Timer
$timer.Interval = 33
$timer.Add_Tick({
    $now = Get-Date
    $dt = [math]::Min([double]0.1, ($now - $script:LastTick).TotalSeconds); $script:LastTick = $now
    Step-Animations $dt
    $script:Frame++
    if ($script:Frame % 8 -ne 0) { return }
    Read-Status
    if ($script:State -eq 'running') {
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

$starter = New-Object System.Windows.Forms.Timer
$starter.Interval = 150
$starter.Add_Tick({ $starter.Stop(); Show-Front $form; $timer.Start() })
Show-Page $Welcome
$form.Add_Load({ $starter.Start() })
[void][System.Windows.Forms.Application]::Run($form)
$timer.Stop()
try { Stop-Transcript | Out-Null } catch { }
