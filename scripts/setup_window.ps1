# The setup window: what "Install Jarvis.cmd" (and the Repair Jarvis shortcut) opens.
#
# Three pages, like a modern app installer:
#   1. Welcome   where it installs, how big, how long, free space; Desktop / sign-in choices;
#                warnings (the folder is in OneDrive, not enough space). Nothing starts until Install.
#   2. Installing  the 7 steps, one progress bar, what's happening now, cards about the choices.
#   3. Finished  a tick, how long it took, Start Jarvis now, Finish. (Or: what went wrong, Try again.)
#
# The install itself is scripts\install.ps1, run hidden with -Status <file>; this window shows
# what that file says. Its checks (file fingerprints, signatures, hash-checked packages) are the
# console installer's.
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

try {
    Add-Type -Namespace Jarvis -Name Win -ErrorAction Stop -MemberDefinition @'
[DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
[DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
[DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
[DllImport("kernel32.dll")] public static extern IntPtr GetConsoleWindow();
[DllImport("shell32.dll", CharSet = CharSet.Unicode)] public static extern int SetCurrentProcessExplicitAppUserModelID(string id);
[DllImport("dwmapi.dll")] public static extern int DwmSetWindowAttribute(IntPtr hwnd, int attribute, ref int value, int size);
'@
    # sharp text on high-DPI screens (otherwise Windows stretches the window and it looks blurry)
    [void][Jarvis.Win]::SetProcessDPIAware()
    # its own taskbar button with the orb, not grouped under PowerShell's icon
    [void][Jarvis.Win]::SetCurrentProcessExplicitAppUserModelID('RAnkithRao.Jarvis.Setup')
    # Install Jarvis.cmd starts this hidden, so no console shows. Windows then also hides the
    # FIRST window this program shows. Spend that first time on the (hidden) console instead.
    $console = [Jarvis.Win]::GetConsoleWindow()
    if ($console -ne [IntPtr]::Zero) { [void][Jarvis.Win]::ShowWindow($console, 0) }
} catch { }
[System.Windows.Forms.Application]::EnableVisualStyles()
$Scale = 1.0
try { $Scale = [System.Drawing.Graphics]::FromHwnd([IntPtr]::Zero).DpiX / 96.0 } catch { }
function S($n) { return [int][math]::Round($n * $Scale) }
function P($x, $y) { return New-Object System.Drawing.Point((S $x), (S $y)) }
function Z($w, $h) { return New-Object System.Drawing.Size((S $w), (S $h)) }

# ------------------------------------------------------------------ look
function Rgb($hex) { return [System.Drawing.ColorTranslator]::FromHtml($hex) }
$Bg = Rgb '#0b1220'; $Side = Rgb '#0f1829'; $Card = Rgb '#141e31'; $Track = Rgb '#1f2b42'; $Line = Rgb '#1b2740'
$Ink = Rgb '#eef3f9'; $Muted = Rgb '#8fa3ba'; $Faint = Rgb '#5f7390'; $Accent = Rgb '#2fd3ff'; $AccentHover = Rgb '#6be0ff'
$Good = Rgb '#4ade80'; $Warning = Rgb '#f2a33a'; $Bad = Rgb '#ff6b6b'; $ButtonHover = Rgb '#1c283f'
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
    @('A note from Ankith', 'Thank you for installing Jarvis! I built him to run my PC by voice, privately, with nothing leaving it. I hope he saves you some clicks. Ideas and bugs are very welcome.'),
    @('Safe by design', 'Jarvis has safety rules nobody can switch off: dangerous commands are refused, Windows and system folders are protected, and risky actions need your click.'),
    @('No admin rights needed', 'Everything installs for your Windows account only, so Windows doesn''t ask to make changes to your PC.'),
    @('Then just talk to him', 'When he''s ready, say "Hey Jarvis" and what you want: "open YouTube", "what can you do?" or "start my morning routine". Or click his face and type.'),
    @('Routines', 'A routine is many steps with one name. Say "morning" and he opens your sites, apps and folders in order, and asks only if a step goes wrong.')
)
$NoteCard = 4         # the card that gets the LinkedIn link

# ------------------------------------------------------------------ what we know before starting
$Version = ''
try {
    $init = Get-Content -Raw -LiteralPath (Join-Path $Root 'agent\__init__.py')
    if ($init -match '__version__\s*=\s*"([^"]+)"') { $Version = 'v' + $Matches[1] }
} catch { }
$Repair = Test-Path (Join-Path $Root '.venv\Scripts\python.exe')       # installed before: repair
$FreeGB = $null
try { $FreeGB = [math]::Round((New-Object System.IO.DriveInfo([IO.Path]::GetPathRoot($Root))).AvailableFreeSpace / 1GB) } catch { }
$Drive = [IO.Path]::GetPathRoot($Root).TrimEnd('\')
$InOneDrive = $false
foreach ($od in @($env:OneDrive, $env:OneDriveConsumer, $env:OneDriveCommercial)) {
    if ($od -and $Root.StartsWith($od.TrimEnd('\') + '\', [StringComparison]::OrdinalIgnoreCase)) { $InOneDrive = $true }
}

# ------------------------------------------------------------------ drawing helpers
function Round-Path($x, $y, $w, $h, $r) {
    $p = New-Object System.Drawing.Drawing2D.GraphicsPath
    $d = [math]::Min($r * 2, [math]::Min($w, $h))
    if ($d -lt 1) { $p.AddRectangle((New-Object System.Drawing.RectangleF($x, $y, $w, $h))); return $p }
    $p.AddArc($x, $y, $d, $d, 180, 90)
    $p.AddArc($x + $w - $d, $y, $d, $d, 270, 90)
    $p.AddArc($x + $w - $d, $y + $h - $d, $d, $d, 0, 90)
    $p.AddArc($x, $y + $h - $d, $d, $d, 90, 90)
    $p.CloseFigure()
    return $p
}
function Smooth($ctrl) {
    # double buffering: no flicker when the bar or a button repaints
    $flags = [System.Reflection.BindingFlags]'NonPublic, Instance'
    try { $ctrl.GetType().GetProperty('DoubleBuffered', $flags).SetValue($ctrl, $true, $null) } catch { }
}

function Add-Label($parent, $text, $x, $y, $w, $h, $font, $color) {
    $l = New-Object System.Windows.Forms.Label
    $l.Text = $text; $l.Location = P $x $y; $l.Size = Z $w $h; $l.Font = $font; $l.ForeColor = $color
    $l.BackColor = [System.Drawing.Color]::Transparent
    $parent.Controls.Add($l)
    return $l
}

function Add-Card($parent, $x, $y, $w, $h) {
    # a rounded panel; labels on it are transparent, so they show the rounded fill
    $c = New-Object System.Windows.Forms.Panel
    $c.Location = P $x $y; $c.Size = Z $w $h; $c.BackColor = $parent.BackColor
    $c.Add_Paint({
        param($sender, $e)
        $e.Graphics.SmoothingMode = 'AntiAlias'
        $path = Round-Path 0 0 ($sender.Width - 1) ($sender.Height - 1) (S 12)
        $brush = New-Object System.Drawing.SolidBrush($Card)
        $e.Graphics.FillPath($brush, $path)
        $brush.Dispose(); $path.Dispose()
    })
    $parent.Controls.Add($c)
    return $c
}

function Add-Button($parent, $text, $x, $y, $w, $primary) {
    # drawn by hand: rounded, flat, with a hover colour
    $b = New-Object System.Windows.Forms.Label
    $b.Location = P $x $y; $b.Size = Z $w 42; $b.BackColor = $parent.BackColor
    $b.Cursor = [System.Windows.Forms.Cursors]::Hand
    $b.Tag = @{ Text = $text; Primary = $primary; Hover = $false }
    Smooth $b
    $b.Add_Paint({
        param($sender, $e)
        $t = $sender.Tag
        $g = $e.Graphics; $g.SmoothingMode = 'AntiAlias'; $g.TextRenderingHint = 'ClearTypeGridFit'
        $g.Clear($sender.BackColor)
        if ($t.Primary) { $fill = if ($t.Hover) { $AccentHover } else { $Accent }; $fore = $Bg }
        else { $fill = if ($t.Hover) { $ButtonHover } else { $Card }; $fore = $Ink }
        $path = Round-Path 0 0 ($sender.Width - 1) ($sender.Height - 1) (S 8)
        $brush = New-Object System.Drawing.SolidBrush($fill); $g.FillPath($brush, $path); $brush.Dispose()
        if (-not $t.Primary) { $pen = New-Object System.Drawing.Pen($Track); $g.DrawPath($pen, $path); $pen.Dispose() }
        $path.Dispose()
        $format = New-Object System.Drawing.StringFormat
        $format.Alignment = 'Center'; $format.LineAlignment = 'Center'
        $textBrush = New-Object System.Drawing.SolidBrush($fore)
        $rect = New-Object System.Drawing.RectangleF(0, 0, $sender.Width, $sender.Height)
        $g.DrawString($t.Text, (Font 10.5 'Bold'), $textBrush, $rect, $format)
        $textBrush.Dispose(); $format.Dispose()
    })
    $b.Add_MouseEnter({ $this.Tag.Hover = $true; $this.Invalidate() })
    $b.Add_MouseLeave({ $this.Tag.Hover = $false; $this.Invalidate() })
    $parent.Controls.Add($b)
    return $b
}
function Set-ButtonText($b, $text) { $b.Tag.Text = $text; $b.Invalidate() }

function Add-Check($parent, $text, $x, $y, $w) {
    $c = New-Object System.Windows.Forms.CheckBox
    $c.Text = $text; $c.Location = P $x $y; $c.Size = Z $w 28; $c.Checked = $true
    $c.Font = Font 10.5; $c.ForeColor = $Ink; $c.BackColor = $parent.BackColor
    $c.FlatStyle = 'Flat'; $c.FlatAppearance.BorderColor = $Muted; $c.FlatAppearance.CheckedBackColor = $Accent
    $c.Cursor = [System.Windows.Forms.Cursors]::Hand
    $parent.Controls.Add($c)
    return $c
}

# ------------------------------------------------------------------ the window
$form = New-Object System.Windows.Forms.Form
$form.Text = if ($Repair) { 'Repair Jarvis' } else { 'Jarvis Setup' }
$form.ClientSize = Z 860 580
$form.FormBorderStyle = 'FixedSingle'
$form.MaximizeBox = $false
$form.StartPosition = 'CenterScreen'
$form.BackColor = $Bg; $form.ForeColor = $Ink; $form.Font = Font 10
$IconPath = Join-Path $Root 'assets\jarvis.ico'
if (Test-Path $IconPath) { try { $form.Icon = New-Object System.Drawing.Icon($IconPath) } catch { } }
Smooth $form

# left: who, which version, the steps
$SidePanel = New-Object System.Windows.Forms.Panel
$SidePanel.Location = P 0 0; $SidePanel.Size = Z 280 580; $SidePanel.BackColor = $Side
$form.Controls.Add($SidePanel)
try {
    $pic = New-Object System.Windows.Forms.PictureBox
    # the PNG: .NET can't read the PNG-compressed images inside the .ico (it shows noise)
    $png = Join-Path $Root 'assets\jarvis.png'
    if (Test-Path $png) { $pic.Image = [System.Drawing.Image]::FromFile($png) }
    elseif (Test-Path $IconPath) { $pic.Image = (New-Object System.Drawing.Icon($IconPath, 32, 32)).ToBitmap() }
    $pic.SizeMode = 'Zoom'; $pic.Location = P 92 40; $pic.Size = Z 96 96; $pic.BackColor = $Side
    $SidePanel.Controls.Add($pic)
} catch { }
$name = Add-Label $SidePanel 'Jarvis' 0 146 280 44 (Font 22 'Bold') $Ink; $name.TextAlign = 'MiddleCenter'
$what = Add-Label $SidePanel 'Local voice assistant' 0 190 280 22 (Font 10) $Muted; $what.TextAlign = 'MiddleCenter'
$ver = Add-Label $SidePanel $Version 0 212 280 20 (Font 9) $Faint; $ver.TextAlign = 'MiddleCenter'
$rule = New-Object System.Windows.Forms.Panel
$rule.Location = P 40 246; $rule.Size = Z 200 1; $rule.BackColor = $Line
$SidePanel.Controls.Add($rule)
$StepGlyphs = @(); $StepNames = @()
for ($i = 0; $i -lt $Steps.Count; $i++) {
    $y = 262 + $i * 38
    $StepGlyphs += Add-Label $SidePanel $Dot 42 $y 28 28 (Font 12 'Regular' 'Segoe UI Symbol') $Faint
    $StepNames += Add-Label $SidePanel $Steps[$i] 72 ($y + 2) 200 26 (Font 10.5) $Muted
}

function New-Page {
    $p = New-Object System.Windows.Forms.Panel
    $p.Location = P 320 0; $p.Size = Z 520 580; $p.BackColor = $Bg; $p.Visible = $false
    $form.Controls.Add($p)
    return $p
}

# ---- page 1: welcome
$Welcome = New-Page
$wTitle = if ($Repair) { 'Repair Jarvis' } else { 'Install Jarvis' }
$wText = if ($Repair) { 'Puts back anything that''s missing and checks the rest. Your settings, routines and the AI model stay as they are.' }
         else { 'Jarvis runs entirely on this PC: his brain, his ears and his voice. Nothing you say leaves it, and once he''s installed he works without the internet.' }
[void](Add-Label $Welcome $wTitle 0 44 500 40 (Font 20 'Bold') $Ink)
[void](Add-Label $Welcome $wText 0 90 500 52 (Font 10.5) $Muted)
$Info = Add-Card $Welcome 0 170 500 168
$rows = @(
    @('Installs to', $Root, $Ink),
    @('Downloads', $(if ($Repair) { 'Only what''s missing' } else { 'About 6 GB, once' }), $Ink),
    @('Takes', $(if ($Repair) { 'A minute or two' } else { '5 to 15 minutes, depending on your internet' }), $Ink)
)
$spaceText = if ($FreeGB -ne $null) { "$FreeGB GB on $Drive" } else { 'unknown' }
$spaceColor = if ($FreeGB -ne $null -and $FreeGB -lt 8 -and -not $Repair) { $Warning } else { $Good }
if ($FreeGB -ne $null -and -not ($FreeGB -lt 8 -and -not $Repair)) { $spaceText += "  $Tick" }
$rows += , @('Free space', $spaceText, $spaceColor)
for ($i = 0; $i -lt $rows.Count; $i++) {
    $y = 16 + $i * 38
    [void](Add-Label $Info $rows[$i][0] 20 ($y + 2) 110 24 (Font 9.5) $Muted)
    $v = Add-Label $Info $rows[$i][1] 130 $y 350 26 (Font 10.5) $rows[$i][2]
    $v.AutoEllipsis = $true
}
$warn = ''
if ($InOneDrive) {
    $warn = 'This folder is in OneDrive, which would upload Jarvis''s 6 GB of files and can lock them while he runs. Better: move the Jarvis folder outside OneDrive (for example C:\Users\you\Apps), then run Install Jarvis from there.'
} elseif ($FreeGB -ne $null -and $FreeGB -lt 8 -and -not $Repair) {
    $warn = "Only $FreeGB GB free on $Drive. Jarvis needs about 10 GB: free some space first, or the download may stop halfway."
}
$WarnLabel = Add-Label $Welcome $warn 0 346 500 52 (Font 9.5) $Warning
$DesktopBox = Add-Check $Welcome 'Put a shortcut on the Desktop' 0 404 480
$StartupBox = Add-Check $Welcome 'Start Jarvis when I sign in to Windows' 0 438 480
[void](Add-Label $Welcome 'No admin rights needed. Everything installs for your Windows account only.' 0 474 500 22 (Font 9) $Muted)
$WelcomeCancel = Add-Button $Welcome 'Cancel' 210 510 130 $false
$InstallButton = Add-Button $Welcome $(if ($Repair) { 'Repair' } else { 'Install' }) 350 510 150 $true

# ---- page 2: installing (and, if it fails, what went wrong)
$Progress = New-Page
$NowTitle = Add-Label $Progress 'Getting ready' 0 44 500 40 (Font 20 'Bold') $Ink
$NowText = Add-Label $Progress 'Checking the downloaded files...' 0 88 500 36 (Font 10.5) $Muted
$NowText.AutoEllipsis = $true
$Bar = New-Object System.Windows.Forms.Panel
$Bar.Location = P 0 128; $Bar.Size = Z 500 10; $Bar.BackColor = $Bg
$Bar.Tag = @{ Pct = 0.0; Color = $Accent }
Smooth $Bar
$Bar.Add_Paint({
    param($sender, $e)
    $g = $e.Graphics; $g.SmoothingMode = 'AntiAlias'; $g.Clear($sender.BackColor)
    $h = $sender.Height - 1; $w = $sender.Width - 1
    $track = Round-Path 0 0 $w $h ($h / 2)
    $b1 = New-Object System.Drawing.SolidBrush($Track); $g.FillPath($b1, $track); $b1.Dispose(); $track.Dispose()
    $fillW = $w * [math]::Min(100, [math]::Max(0, $sender.Tag.Pct)) / 100
    if ($fillW -ge 1) {
        $fill = Round-Path 0 0 ([math]::Max($fillW, $h)) $h ($h / 2)
        $b2 = New-Object System.Drawing.SolidBrush($sender.Tag.Color); $g.FillPath($b2, $fill); $b2.Dispose(); $fill.Dispose()
    }
})
$Progress.Controls.Add($Bar)
$Overall = Add-Label $Progress '' 0 146 500 22 (Font 9) $Muted
$CardBox = Add-Card $Progress 0 196 500 214
$CardTitle = Add-Label $CardBox '' 22 18 456 30 (Font 12 'Bold') $Accent
$CardText = Add-Label $CardBox '' 22 56 456 120 (Font 10.5) $Ink
$CardLink = New-Object System.Windows.Forms.LinkLabel
$CardLink.Text = 'Connect on LinkedIn'; $CardLink.Location = P 22 150; $CardLink.Size = Z 300 24
$CardLink.Font = Font 10 'Bold'; $CardLink.LinkColor = $Accent; $CardLink.ActiveLinkColor = $AccentHover
$CardLink.BackColor = [System.Drawing.Color]::Transparent; $CardLink.Visible = $false
$CardBox.Controls.Add($CardLink)
$CardDots = Add-Label $CardBox '' 22 184 456 20 (Font 7 'Regular' 'Segoe UI Symbol') $Faint
$Details = New-Object System.Windows.Forms.LinkLabel
$Details.Text = 'Show details'; $Details.Location = P 0 522; $Details.Size = Z 160 24
$Details.Font = Font 9.5; $Details.LinkColor = $Muted; $Details.ActiveLinkColor = $Accent
$Details.LinkBehavior = 'HoverUnderline'; $Details.BackColor = [System.Drawing.Color]::Transparent
$Progress.Controls.Add($Details)
$Secondary = Add-Button $Progress 'Cancel' 350 510 150 $false
$Primary = Add-Button $Progress 'Try again' 190 510 150 $true
$Primary.Visible = $false

# ---- page 3: finished
$Finished = New-Page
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
$MadeBy = New-Object System.Windows.Forms.LinkLabel
$MadeBy.Location = P 0 450; $MadeBy.Size = Z 500 24; $MadeBy.Font = Font 9.5
$MadeBy.LinkColor = $Accent; $MadeBy.ActiveLinkColor = $AccentHover; $MadeBy.ForeColor = $Muted
$MadeBy.BackColor = [System.Drawing.Color]::Transparent; $MadeBy.LinkBehavior = 'HoverUnderline'
if ($LinkedIn) {
    $MadeBy.Text = "Made by $Maker  $Middle  LinkedIn"
    $MadeBy.LinkArea = New-Object System.Windows.Forms.LinkArea(($MadeBy.Text.Length - 8), 8)
} else {
    $MadeBy.Text = "Made by $Maker"; $MadeBy.LinkArea = New-Object System.Windows.Forms.LinkArea(0, 0)
}
$Finished.Controls.Add($MadeBy)
$DoneDetails = New-Object System.Windows.Forms.LinkLabel
$DoneDetails.Text = 'Show details'; $DoneDetails.Location = P 0 522; $DoneDetails.Size = Z 160 24
$DoneDetails.Font = Font 9.5; $DoneDetails.LinkColor = $Muted; $DoneDetails.ActiveLinkColor = $Accent
$DoneDetails.LinkBehavior = 'HoverUnderline'; $DoneDetails.BackColor = [System.Drawing.Color]::Transparent
$Finished.Controls.Add($DoneDetails)
$FinishButton = Add-Button $Finished 'Finish' 350 510 150 $true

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
$script:SpinAt = 0
$script:CardAt = 0
$script:CardShownAt = Get-Date
$script:Pinned = $false       # a card the installer asked to show (Ollama) stays a while

function Show-Card($i) {
    $script:CardAt = $i % $Cards.Count
    $CardTitle.ForeColor = $Accent
    $CardTitle.Text = $Cards[$script:CardAt][0]
    $CardText.Text = $Cards[$script:CardAt][1]
    $CardLink.Visible = ($script:CardAt -eq $NoteCard -and [bool]$LinkedIn)
    $dots = @()
    for ($k = 0; $k -lt $Cards.Count; $k++) { if ($k -eq $script:CardAt) { $dots += $Bullet } else { $dots += $Dot } }
    $CardDots.Text = ($dots -join '  ')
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
        elseif ($k + 1 -eq $script:Current) { $done += $Weights[$k] * [math]::Min(100, $script:Pct) / 100 }
    }
    if ($script:State -eq 'done') { $done = 100 }
    $script:Percent = [math]::Min(100, $done)
    $Bar.Tag.Pct = $script:Percent
    $Bar.Invalidate()
    $step = if ($script:Current -gt 0) { "Step $($script:Current) of 7" } else { 'Starting' }
    $Overall.Text = "$step  $Middle  $([int]$script:Percent)% overall  $Middle  $(Clock)"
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
            $NowTitle.Text = ($title -replace '\s*\(.*$', '')        # "Ollama (runs the AI ...)" -> "Ollama"
            $NowText.ForeColor = $Muted; $NowText.Text = 'Working...'
        }
        'SUB' { $NowText.ForeColor = $Muted; $NowText.Text = $rest }
        'PCT' { $script:Pct = [int]$rest }
        'OK' { $NowText.ForeColor = $Muted; $NowText.Text = $rest; $script:Pct = 100 }
        'WARN' { $script:Warned[$script:Current] = $true; $NowText.ForeColor = $Warning; $NowText.Text = $rest }
        'INFO' {
            $CardTitle.ForeColor = $Accent; $CardTitle.Text = 'Good to know'; $CardText.Text = $rest
            $CardDots.Text = ''; $CardLink.Visible = $false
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
    $NowText.ForeColor = $Muted; $NowText.Text = 'Nothing is broken. Fix the problem below, then press Try again.'
    $CardTitle.Text = 'What happened'; $CardTitle.ForeColor = $Bad
    $CardText.Text = $why; $CardLink.Visible = $false
    $CardDots.Text = 'Show details has the full log.'
    $Bar.Tag.Color = $Bad; $Bar.Invalidate()
    Set-ButtonText $Primary 'Try again'; $Primary.Visible = $true
    Set-ButtonText $Secondary 'Close'
}

function Show-Done {
    if ($script:State -ne 'running') { return }
    $script:State = 'done'
    Finish-Step
    for ($k = 1; $k -le $Steps.Count; $k++) { if ($StepGlyphs[$k - 1].Text -ne '!') { Mark $k $Tick $Good $Ink } }
    $secs = [int]((Get-Date) - $script:Started).TotalSeconds
    $took = if ($secs -ge 60) { '{0} min {1} s' -f [int][math]::Floor($secs / 60), ($secs % 60) } else { "$secs s" }
    $atSignIn = if ($StartupBox.Checked) { 'He starts by himself when you sign in to Windows. ' } else { '' }
    $what = if ($Repair) { 'He''s repaired. ' } else { 'He''s installed. ' }
    $DoneText.Text = "$what$($atSignIn)Took $took."
    $DoneTitle.Text = if ($Repair) { 'Jarvis is repaired' } else { 'Jarvis is ready' }
    $Bar.Tag.Color = $Good
    Set-Bar
    Show-Page $Finished
}

function Start-Install {
    $script:State = 'running'; $script:Current = 0; $script:Pct = 0; $script:Pos = 0; $script:Partial = ''
    $script:Warned = @{}; $script:Started = Get-Date; $script:Pinned = $false
    for ($k = 1; $k -le $Steps.Count; $k++) { Mark $k $Dot $Faint $Muted }
    $NowTitle.ForeColor = $Ink; $NowTitle.Text = 'Getting ready'
    $NowText.ForeColor = $Muted; $NowText.Text = 'Checking the downloaded files...'
    $Bar.Tag.Color = $Accent
    $Primary.Visible = $false; Set-ButtonText $Secondary 'Cancel'
    Show-Card 0
    Show-Page $Progress
    New-Item -ItemType Directory -Force -Path (Join-Path $Root 'logs') | Out-Null
    [System.IO.File]::WriteAllText($script:StatusFile, '')
    $options = ''
    if (-not $DesktopBox.Checked) { $options += ' -NoDesktop' }
    if (-not $StartupBox.Checked) { $options += ' -NoStartup' }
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
$openLinkedIn = { if ($LinkedIn) { Start-Process $LinkedIn } }
$CardLink.Add_LinkClicked($openLinkedIn)
$MadeBy.Add_LinkClicked($openLinkedIn)
$CardBox.Add_Click({ if ($script:State -eq 'running') { $script:Pinned = $false; Show-Card ($script:CardAt + 1) } })
$CardText.Add_Click({ if ($script:State -eq 'running') { $script:Pinned = $false; Show-Card ($script:CardAt + 1) } })

$InstallButton.Add_Click({ Start-Install; $timer.Start() })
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

# When the window exists: dark title bar, make sure it's really on screen (shown normally, in
# front), then the welcome page waits for Install.
$starter = New-Object System.Windows.Forms.Timer
$starter.Interval = 150
$starter.Add_Tick({
    $starter.Stop()
    try {
        $dark = 1
        if ([Jarvis.Win]::DwmSetWindowAttribute($form.Handle, 20, [ref]$dark, 4) -ne 0) {      # Windows 11 / 10 20H1+
            [void][Jarvis.Win]::DwmSetWindowAttribute($form.Handle, 19, [ref]$dark, 4)        # older Windows 10
        }
        [void][Jarvis.Win]::ShowWindow($form.Handle, 1)          # SW_SHOWNORMAL
        [void][Jarvis.Win]::SetForegroundWindow($form.Handle)
    } catch { }
    $form.Activate()
})
Show-Page $Welcome
$form.Add_Load({ $starter.Start() })
[void][System.Windows.Forms.Application]::Run($form)
$timer.Stop()
try { Stop-Transcript | Out-Null } catch { }
