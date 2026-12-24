# What the setup and uninstall windows share: colours, fonts, the screen's scale, rounded
# drawing, and the animated parts (the steps, the progress bar, the cards). Dot-sourced by
# scripts\setup_window.ps1 and scripts\uninstall_window.ps1 after System.Windows.Forms is loaded.
#
# Animation: everything that moves registers in $script:UiAnimated, and the window calls
# Step-Animations about 30 times a second. Plain ASCII on purpose (see setup_window.ps1).

# ------------------------------------------------------------------ the system side
function Init-Ui($appId) {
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
        [void][Jarvis.Win]::SetCurrentProcessExplicitAppUserModelID($appId)
        # The .cmd starts this hidden, so no console shows. Windows then also hides the FIRST
        # window this program shows. Spend that first time on the (hidden) console instead.
        $console = [Jarvis.Win]::GetConsoleWindow()
        if ($console -ne [IntPtr]::Zero) { [void][Jarvis.Win]::ShowWindow($console, 0) }
    } catch { }
    [System.Windows.Forms.Application]::EnableVisualStyles()
    $script:Scale = 1.0
    try { $script:Scale = [System.Drawing.Graphics]::FromHwnd([IntPtr]::Zero).DpiX / 96.0 } catch { }
}

function Show-Front($form) {
    # dark title bar, and make sure the window is really on screen (shown normally, in front)
    try {
        $dark = 1
        if ([Jarvis.Win]::DwmSetWindowAttribute($form.Handle, 20, [ref]$dark, 4) -ne 0) {      # Windows 11 / 10 20H1+
            [void][Jarvis.Win]::DwmSetWindowAttribute($form.Handle, 19, [ref]$dark, 4)        # older Windows 10
        }
        [void][Jarvis.Win]::ShowWindow($form.Handle, 1)          # SW_SHOWNORMAL
        [void][Jarvis.Win]::SetForegroundWindow($form.Handle)
    } catch { }
    $form.Activate()
}

$script:Scale = 1.0
function S($n) { return [int][math]::Round($n * $script:Scale) }
function P($x, $y) { return New-Object System.Drawing.Point((S $x), (S $y)) }
function Z($w, $h) { return New-Object System.Drawing.Size((S $w), (S $h)) }

# ------------------------------------------------------------------ look
function Rgb($hex) { return [System.Drawing.ColorTranslator]::FromHtml($hex) }
function Fade($color, $alpha) { return [System.Drawing.Color]::FromArgb([int][math]::Max([double]0, [math]::Min([double]255, 255 * $alpha)), $color) }
$Bg = Rgb '#0b1220'; $Side = Rgb '#0f1829'; $Card = Rgb '#141e31'; $Track = Rgb '#1f2b42'; $Line = Rgb '#1b2740'
$Ink = Rgb '#eef3f9'; $Muted = Rgb '#8fa3ba'; $Faint = Rgb '#5f7390'; $Accent = Rgb '#2fd3ff'; $AccentHover = Rgb '#6be0ff'
$Raised = Rgb '#243250'; $RaisedHover = Rgb '#2e3f63'
$Good = Rgb '#4ade80'; $Warning = Rgb '#f2a33a'; $Bad = Rgb '#ff6b6b'; $BadHover = Rgb '#ff8f8f'; $ButtonHover = Rgb '#1c283f'
$Middle = [string][char]0x00B7; $Tick = [string][char]0x2713
function Font($size, $style = 'Regular', $family = 'Segoe UI') {
    return New-Object System.Drawing.Font($family, $size, [System.Drawing.FontStyle]::$style)
}
$script:Fonts = @{}
function F($size, $style = 'Regular') {
    # fonts used while painting are made once, not 30 times a second
    $key = "$size/$style"
    if (-not $script:Fonts.ContainsKey($key)) { $script:Fonts[$key] = Font $size $style }
    return $script:Fonts[$key]
}

function Ease($t) { $t = [math]::Max([double]0, [math]::Min([double]1, $t)); return 1 - [math]::Pow(1 - $t, 3) }     # ease-out cubic

function Round-Path($x, $y, $w, $h, $r) {
    $p = New-Object System.Drawing.Drawing2D.GraphicsPath
    $d = [math]::Min([double]$r * 2, [math]::Min([double]$w, $h))
    if ($d -lt 1) { $p.AddRectangle((New-Object System.Drawing.RectangleF($x, $y, $w, $h))); return $p }
    $p.AddArc($x, $y, $d, $d, 180, 90)
    $p.AddArc($x + $w - $d, $y, $d, $d, 270, 90)
    $p.AddArc($x + $w - $d, $y + $h - $d, $d, $d, 0, 90)
    $p.AddArc($x, $y + $h - $d, $d, $d, 90, 90)
    $p.CloseFigure()
    return $p
}
function Fill-Round($g, $color, $x, $y, $w, $h, $r) {
    $path = Round-Path $x $y $w $h $r
    $brush = New-Object System.Drawing.SolidBrush($color); $g.FillPath($brush, $path); $brush.Dispose(); $path.Dispose()
}
function Smooth($ctrl) {
    # double buffering: no flicker when it repaints
    $flags = [System.Reflection.BindingFlags]'NonPublic, Instance'
    try { $ctrl.GetType().GetProperty('DoubleBuffered', $flags).SetValue($ctrl, $true, $null) } catch { }
}
function Load-Image($path) {
    # read into memory: Image.FromFile keeps the file locked (the uninstaller deletes the folder)
    if (-not (Test-Path -LiteralPath $path)) { return $null }
    try { return [System.Drawing.Image]::FromStream((New-Object System.IO.MemoryStream(, [System.IO.File]::ReadAllBytes($path)))) }
    catch { return $null }
}

# ------------------------------------------------------------------ plain parts
function Add-Label($parent, $text, $x, $y, $w, $h, $font, $color) {
    $l = New-Object System.Windows.Forms.Label
    $l.Text = $text; $l.Location = P $x $y; $l.Size = Z $w $h; $l.Font = $font; $l.ForeColor = $color
    $l.BackColor = [System.Drawing.Color]::Transparent
    $parent.Controls.Add($l)
    return $l
}

function Add-Card($parent, $x, $y, $w, $h) {
    $c = New-Object System.Windows.Forms.Panel
    $c.Location = P $x $y; $c.Size = Z $w $h; $c.BackColor = $parent.BackColor
    $c.Tag = @{ Kind = 'card' }                 # what's drawn on it sits on $Card, not on the page
    Smooth $c
    $c.Add_Paint({
        param($sender, $e)
        $e.Graphics.SmoothingMode = 'AntiAlias'
        Fill-Round $e.Graphics $Card 0 0 ($sender.Width - 1) ($sender.Height - 1) (S 12)
    })
    $parent.Controls.Add($c)
    return $c
}

function Add-Button($parent, $text, $x, $y, $w, $kind) {
    # kind: primary, danger or plain; drawn by hand: rounded, flat, with a hover colour
    $b = New-Object System.Windows.Forms.Label
    $b.Location = P $x $y; $b.Size = Z $w 42; $b.BackColor = $parent.BackColor
    $b.Cursor = [System.Windows.Forms.Cursors]::Hand
    $b.Tag = @{ Text = $text; Kind = $kind; Hover = $false }
    Smooth $b
    $b.Add_Paint({
        param($sender, $e)
        $t = $sender.Tag
        $g = $e.Graphics; $g.SmoothingMode = 'AntiAlias'; $g.TextRenderingHint = 'ClearTypeGridFit'
        $g.Clear($sender.BackColor)
        switch ($t.Kind) {
            'primary' { $fill = if ($t.Hover) { $AccentHover } else { $Accent }; $fore = $Bg }
            'danger' { $fill = if ($t.Hover) { $BadHover } else { $Bad }; $fore = $Bg }
            'secondary' { $fill = if ($t.Hover) { $RaisedHover } else { $Raised }; $fore = $Ink }
            default { $fill = if ($t.Hover) { $ButtonHover } else { $Card }; $fore = $Ink }
        }
        $path = Round-Path 0 0 ($sender.Width - 1) ($sender.Height - 1) (S 8)
        $brush = New-Object System.Drawing.SolidBrush($fill); $g.FillPath($brush, $path); $brush.Dispose()
        if ($t.Kind -eq 'plain') { $pen = New-Object System.Drawing.Pen($Track); $g.DrawPath($pen, $path); $pen.Dispose() }
        $path.Dispose()
        $format = New-Object System.Drawing.StringFormat
        $format.Alignment = 'Center'; $format.LineAlignment = 'Center'
        $textBrush = New-Object System.Drawing.SolidBrush($fore)
        $g.DrawString($t.Text, (F 10.5 'Bold'), $textBrush, (New-Object System.Drawing.RectangleF(0, 0, $sender.Width, $sender.Height)), $format)
        $textBrush.Dispose(); $format.Dispose()
    })
    $b.Add_MouseEnter({ $this.Tag.Hover = $true; $this.Invalidate() })
    $b.Add_MouseLeave({ $this.Tag.Hover = $false; $this.Invalidate() })
    $parent.Controls.Add($b)
    return $b
}
function Set-ButtonText($b, $text) { $b.Tag.Text = $text; $b.Invalidate() }

function Add-Check($parent, $text, $x, $y, $w, $checked = $true) {
    # A real CheckBox (keyboard, Space, Checked, CheckedChanged all work) painted over by hand:
    # a rounded box that fills with the accent colour, a tick that draws itself, a hover ring.
    $c = New-Object System.Windows.Forms.CheckBox
    $c.Text = $text; $c.Location = P $x $y; $c.Size = Z $w 30; $c.Checked = $checked
    $c.Font = Font 10.5; $c.ForeColor = $Ink; $c.AutoSize = $false
    $onCard = ($parent.Tag -is [hashtable]) -and $parent.Tag.Kind -eq 'card'
    $c.BackColor = if ($onCard) { $Card } else { $parent.BackColor }
    $c.Cursor = [System.Windows.Forms.Cursors]::Hand
    $c.Tag = @{ Kind = 'check'; T = $(if ($checked) { 1.0 } else { 0.0 }); Hover = $false }
    Smooth $c
    $c.Add_MouseEnter({ $this.Tag.Hover = $true; $this.Invalidate() })
    $c.Add_MouseLeave({ $this.Tag.Hover = $false; $this.Invalidate() })
    $c.Add_EnabledChanged({ $this.Invalidate() })
    $c.Add_GotFocus({ $this.Invalidate() }); $c.Add_LostFocus({ $this.Invalidate() })
    $c.Add_Paint({
        param($sender, $e)
        $t = $sender.Tag; $g = $e.Graphics; $g.Clear($sender.BackColor); $g.SmoothingMode = 'AntiAlias'
        $dim = if ($sender.Enabled) { 1.0 } else { 0.4 }
        $box = S 20; $bx = 1; $by = [math]::Floor(($sender.Height - $box) / 2)
        $k = Ease $t.T
        # the box: an outline when off, filled with the accent when on
        Fill-Round $g (Fade $Track $dim) $bx $by $box $box (S 5)
        if ($k -gt 0.01) { Fill-Round $g (Fade $Accent ($dim * $k)) $bx $by $box $box (S 5) }
        $edge = if ($t.Hover -and $sender.Enabled) { $Accent } elseif ($k -gt 0.5) { $Accent } else { $Muted }
        $path = Round-Path ($bx + 0.5) ($by + 0.5) ($box - 1) ($box - 1) (S 5)
        $pen = New-Object System.Drawing.Pen((Fade $edge $dim), [float](S 1.5)); $g.DrawPath($pen, $path); $pen.Dispose(); $path.Dispose()
        if ($sender.Focused -and $sender.ShowFocusCues) {
            $ring = Round-Path ($bx - 2) ($by - 2) ($box + 4) ($box + 4) (S 7)
            $pen = New-Object System.Drawing.Pen((Fade $Accent 0.5), [float]1); $g.DrawPath($pen, $ring); $pen.Dispose(); $ring.Dispose()
        }
        # the tick draws itself from left to right as it turns on
        if ($k -gt 0.01) {
            $p1 = New-Object System.Drawing.PointF(($bx + $box * 0.25), ($by + $box * 0.53))
            $p2 = New-Object System.Drawing.PointF(($bx + $box * 0.43), ($by + $box * 0.70))
            $p3 = New-Object System.Drawing.PointF(($bx + $box * 0.76), ($by + $box * 0.32))
            $pen = New-Object System.Drawing.Pen((Fade $Ink $dim), [float](S 2.2))
            $pen.StartCap = 'Round'; $pen.EndCap = 'Round'; $pen.LineJoin = 'Round'
            $first = [math]::Min([double]1, $k / 0.4)
            $g.DrawLine($pen, $p1, (New-Object System.Drawing.PointF(($p1.X + ($p2.X - $p1.X) * $first), ($p1.Y + ($p2.Y - $p1.Y) * $first))))
            if ($k -gt 0.4) {
                $second = ($k - 0.4) / 0.6
                $g.DrawLine($pen, $p2, (New-Object System.Drawing.PointF(($p2.X + ($p3.X - $p2.X) * $second), ($p2.Y + ($p3.Y - $p2.Y) * $second))))
            }
            $pen.Dispose()
        }
        $textColour = if ($sender.Enabled) { $Ink } else { $Faint }
        $rect = New-Object System.Drawing.Rectangle(($bx + $box + (S 12)), 0, ($sender.Width - $box - (S 14)), $sender.Height)
        $flags = [System.Windows.Forms.TextFormatFlags]'Left, VerticalCenter, EndEllipsis, SingleLine'
        [System.Windows.Forms.TextRenderer]::DrawText($g, $sender.Text, $sender.Font, $rect, $textColour, $flags)
    })
    $parent.Controls.Add($c)
    $script:UiAnimated += $c
    return $c
}

function Add-Link($parent, $text, $x, $y, $w, $color = $Muted) {
    $l = New-Object System.Windows.Forms.LinkLabel
    $l.Text = $text; $l.Location = P $x $y; $l.Size = Z $w 24; $l.Font = Font 9.5
    $l.LinkColor = $color; $l.ActiveLinkColor = $Accent; $l.LinkBehavior = 'HoverUnderline'
    $l.BackColor = [System.Drawing.Color]::Transparent
    $parent.Controls.Add($l)
    return $l
}

# ------------------------------------------------------------------ the moving parts
$script:UiAnimated = @()

# The steps: a circle per step, joined by a line that fills in as steps finish.
# States: todo, now (a spinning ring), done (a tick), warn (!), fail (x), skip (a dash).
function Add-Stepper($parent, $x, $y, $w, $names) {
    $s = New-Object System.Windows.Forms.Panel
    $s.Location = P $x $y; $s.Size = Z $w ($names.Count * 40); $s.BackColor = $parent.BackColor
    $s.Tag = @{ Kind = 'stepper'; Names = $names; States = @($names | ForEach-Object { 'todo' }); Phase = 0.0 }
    Smooth $s
    $s.Add_Paint({
        param($sender, $e)
        $t = $sender.Tag; $g = $e.Graphics
        $g.SmoothingMode = 'AntiAlias'; $g.TextRenderingHint = 'ClearTypeGridFit'; $g.Clear($sender.BackColor)
        $row = S 40; $r = S 11; $cx = S 14; $top = S 9
        for ($i = 0; $i -lt $t.Names.Count; $i++) {
            $cy = $top + $i * $row + $r
            if ($i -lt $t.Names.Count - 1) {         # the line down to the next step
                $finished = $t.States[$i] -in 'done', 'warn', 'skip'
                $pen = New-Object System.Drawing.Pen($(if ($finished) { $Accent } else { $Track }), [float](S 2))
                $g.DrawLine($pen, $cx, ($cy + $r + (S 3)), $cx, ($cy + $row - $r - (S 3))); $pen.Dispose()
            }
            $state = $t.States[$i]
            $box = New-Object System.Drawing.RectangleF(($cx - $r), ($cy - $r), (2 * $r), (2 * $r))
            switch ($state) {
                'now' {
                    $p1 = New-Object System.Drawing.Pen($Track, [float](S 3)); $g.DrawEllipse($p1, $box); $p1.Dispose()
                    $p2 = New-Object System.Drawing.Pen($Accent, [float](S 3)); $p2.StartCap = 'Round'; $p2.EndCap = 'Round'
                    $g.DrawArc($p2, $box, [float](($t.Phase * 360) % 360), [float]100); $p2.Dispose()
                }
                { $_ -in 'done', 'warn', 'fail' } {
                    $fill = switch ($state) { 'done' { $Good } 'warn' { $Warning } default { $Bad } }
                    $b = New-Object System.Drawing.SolidBrush($fill); $g.FillEllipse($b, $box); $b.Dispose()
                    $pen = New-Object System.Drawing.Pen($Bg, [float](S 2.4)); $pen.StartCap = 'Round'; $pen.EndCap = 'Round'; $pen.LineJoin = 'Round'
                    if ($state -eq 'done') {
                        $pts = [System.Drawing.PointF[]]@((New-Object System.Drawing.PointF(($cx - $r * 0.45), ($cy + $r * 0.02))),
                                                          (New-Object System.Drawing.PointF(($cx - $r * 0.1), ($cy + $r * 0.38))),
                                                          (New-Object System.Drawing.PointF(($cx + $r * 0.5), ($cy - $r * 0.35))))
                        $g.DrawLines($pen, $pts)
                    } elseif ($state -eq 'warn') {
                        $g.DrawLine($pen, $cx, ($cy - $r * 0.48), $cx, ($cy + $r * 0.12))
                        $g.DrawLine($pen, $cx, ($cy + $r * 0.45), $cx, ($cy + $r * 0.46))
                    } else {
                        $k = $r * 0.38
                        $g.DrawLine($pen, ($cx - $k), ($cy - $k), ($cx + $k), ($cy + $k)); $g.DrawLine($pen, ($cx - $k), ($cy + $k), ($cx + $k), ($cy - $k))
                    }
                    $pen.Dispose()
                }
                default {      # todo, skip
                    $pen = New-Object System.Drawing.Pen($(if ($state -eq 'skip') { $Line } else { $Faint }), [float](S 1.6))
                    $g.DrawEllipse($pen, $box)
                    if ($state -eq 'skip') { $g.DrawLine($pen, ($cx - $r * 0.4), $cy, ($cx + $r * 0.4), $cy) }
                    $pen.Dispose()
                }
            }
            $color = switch ($state) { 'todo' { $Muted } 'skip' { $Faint } default { $Ink } }
            $font = if ($state -eq 'now') { F 10.5 'Bold' } else { F 10.5 }
            $tb = New-Object System.Drawing.SolidBrush($color)
            $g.DrawString($t.Names[$i], $font, $tb, [float](S 38), [float]($cy - (S 10))); $tb.Dispose()
        }
    })
    $parent.Controls.Add($s)
    $script:UiAnimated += $s
    return $s
}
function Set-StepState($stepper, $i, $state) {
    if ($i -lt 1 -or $i -gt $stepper.Tag.Names.Count) { return }
    $stepper.Tag.States[$i - 1] = $state
    $stepper.Invalidate()
}

# The progress bar: glides to its value; a soft shine moves along it while busy.
function Add-Bar($parent, $x, $y, $w) {
    $b = New-Object System.Windows.Forms.Panel
    $b.Location = P $x $y; $b.Size = Z $w 10; $b.BackColor = $parent.BackColor
    $b.Tag = @{ Kind = 'bar'; Target = 0.0; Shown = 0.0; Color = $Accent; Busy = $false; Shine = 0.0 }
    Smooth $b
    $b.Add_Paint({
        param($sender, $e)
        $t = $sender.Tag; $g = $e.Graphics; $g.SmoothingMode = 'AntiAlias'; $g.Clear($sender.BackColor)
        $h = $sender.Height - 1; $w = $sender.Width - 1
        Fill-Round $g $Track 0 0 $w $h ($h / 2)
        $fillW = $w * [math]::Min([double]100, [math]::Max([double]0, $t.Shown)) / 100
        if ($fillW -ge 1) {
            $fw = [math]::Max([double]$fillW, $h)
            Fill-Round $g $t.Color 0 0 $fw $h ($h / 2)
            if ($t.Busy -and $fw -gt (S 30)) {
                # the shine: a light band sweeping along the filled part
                $band = [math]::Max([double](S 40), $fw * 0.25)
                $bx = ($fw + $band) * ($t.Shine % 1.0) - $band
                $clip = Round-Path 0 0 $fw $h ($h / 2); $g.SetClip($clip)
                $rect = New-Object System.Drawing.RectangleF($bx, 0, $band, ($h + 1))
                $lg = New-Object System.Drawing.Drawing2D.LinearGradientBrush($rect, (Fade $Ink 0), (Fade $Ink 0), [float]0)
                $blend = New-Object System.Drawing.Drawing2D.ColorBlend(3)
                $blend.Colors = [System.Drawing.Color[]]@((Fade $Ink 0), (Fade $Ink 0.45), (Fade $Ink 0))
                $blend.Positions = [float[]]@(0, 0.5, 1)
                $lg.InterpolationColors = $blend
                $g.FillRectangle($lg, $rect); $lg.Dispose(); $g.ResetClip(); $clip.Dispose()
            }
        }
    })
    $parent.Controls.Add($b)
    $script:UiAnimated += $b
    return $b
}
function Set-BarValue($bar, $percent) { $bar.Tag.Target = [double]$percent }

# The cards: each new one slides in from the right and fades in as the old one leaves; the
# dots below show which card it is. A card may have a link (text, url) under its text.
function Add-Carousel($parent, $x, $y, $w, $h) {
    $c = New-Object System.Windows.Forms.Panel
    $c.Location = P $x $y; $c.Size = Z $w $h; $c.BackColor = $parent.BackColor
    $c.Tag = @{ Kind = 'carousel'; Cur = $null; Prev = $null; T = 1.0; Index = 0; PrevIndex = 0; Count = 0; LinkRect = $null; OnClick = $null }
    Smooth $c
    $c.Add_Paint({
        param($sender, $e)
        $t = $sender.Tag; $g = $e.Graphics
        $g.SmoothingMode = 'AntiAlias'; $g.TextRenderingHint = 'ClearTypeGridFit'; $g.Clear($sender.BackColor)
        Fill-Round $g $Card 0 0 ($sender.Width - 1) ($sender.Height - 1) (S 12)
        $k = Ease $t.T
        $pad = S 22; $shift = S 36
        $draw = {
            param($card, $alpha, $dx)
            if (-not $card -or $alpha -le 0.01) { return }
            $tb = New-Object System.Drawing.SolidBrush((Fade $card.Color $alpha))
            $g.DrawString($card.Title, (F 12 'Bold'), $tb, [float]($pad + $dx), [float](S 18)); $tb.Dispose()
            $xb = New-Object System.Drawing.SolidBrush((Fade $Ink $alpha))
            $area = New-Object System.Drawing.RectangleF(($pad + $dx), (S 56), ($sender.Width - 2 * $pad), ($sender.Height - (S 110)))
            $g.DrawString($card.Text, (F 10.5), $xb, $area); $xb.Dispose()
            if ($card.Link) {
                $lb = New-Object System.Drawing.SolidBrush((Fade $Accent $alpha))
                $ly = $sender.Height - (S 64)
                $g.DrawString($card.LinkText, (F 10 'Bold'), $lb, [float]($pad + $dx), [float]$ly); $lb.Dispose()
                if ($alpha -ge 0.99) {
                    $size = $g.MeasureString($card.LinkText, (F 10 'Bold'))
                    $t.LinkRect = New-Object System.Drawing.RectangleF($pad, $ly, $size.Width, $size.Height)
                }
            }
        }
        $t.LinkRect = $null
        & $draw $t.Prev (1 - $k) (-$shift * $k)
        & $draw $t.Cur $k ($shift * (1 - $k))
        if ($t.Count -gt 1) {             # the dots: the current one is a pill that slides along
            $dy = $sender.Height - (S 26); $gap = S 12; $dot = S 6; $pill = S 18
            $from = $t.PrevIndex * $gap; $to = $t.Index * $gap
            $px = $pad + $from + ($to - $from) * $k
            for ($i = 0; $i -lt $t.Count; $i++) {
                $dx = $pad + $i * $gap + $(if ($i -gt $t.Index) { $pill - $dot } else { 0 })
                if ($i -ne $t.Index) { $db = New-Object System.Drawing.SolidBrush($Track); $g.FillEllipse($db, $dx, $dy, $dot, $dot); $db.Dispose() }
            }
            Fill-Round $g $Accent $px $dy $pill $dot ($dot / 2)
        }
    })
    $c.Add_MouseMove({
        $r = $this.Tag.LinkRect
        $this.Cursor = if ($r -and $r.Contains($_.X, $_.Y)) { [System.Windows.Forms.Cursors]::Hand } else { [System.Windows.Forms.Cursors]::Default }
    })
    $c.Add_MouseClick({
        $r = $this.Tag.LinkRect
        if ($r -and $r.Contains($_.X, $_.Y) -and $this.Tag.Cur.Link) { Start-Process $this.Tag.Cur.Link; return }
        if ($this.Tag.OnClick) { & $this.Tag.OnClick }
    })
    $parent.Controls.Add($c)
    $script:UiAnimated += $c
    return $c
}
function Show-CarouselCard($carousel, $title, $text, $index, $count, $color = $Accent, $link = '', $linkText = '') {
    $t = $carousel.Tag
    $t.Prev = $t.Cur
    $t.Cur = @{ Title = $title; Text = $text; Color = $color; Link = $link; LinkText = $linkText }
    $t.PrevIndex = $t.Index; $t.Index = $index; $t.Count = $count; $t.T = 0.0
    $carousel.Invalidate()
}

# ------------------------------------------------------------------ a choice card
# One of a few options (like radio buttons): a card with a round marker, a title and a line
# of text. Click anywhere on it to choose it. Group cards with Set-ChoiceGroup.
function Add-Choice($parent, $title, $text, $x, $y, $w, $h, $selected = $false) {
    $c = New-Object System.Windows.Forms.Panel
    $c.Location = P $x $y; $c.Size = Z $w $h; $c.BackColor = $parent.BackColor
    $c.Cursor = [System.Windows.Forms.Cursors]::Hand
    $c.Tag = @{ Kind = 'choice'; Title = $title; Text = $text; Selected = $selected; Hover = $false; Group = @(); OnSelect = $null }
    Smooth $c
    $c.Add_Paint({
        param($sender, $e)
        $t = $sender.Tag; $g = $e.Graphics; $g.Clear($sender.BackColor); $g.SmoothingMode = 'AntiAlias'
        $w = $sender.Width - 1; $h = $sender.Height - 1
        Fill-Round $g $(if ($t.Selected) { $Track } else { $Card }) 0 0 $w $h (S 12)
        $edge = if ($t.Selected) { $Accent } elseif ($t.Hover) { $Muted } else { $Line }
        $path = Round-Path 1 1 ($w - 2) ($h - 2) (S 11)
        $pen = New-Object System.Drawing.Pen($edge, [float]$(if ($t.Selected) { S 2 } else { 1 })); $g.DrawPath($pen, $path); $pen.Dispose(); $path.Dispose()
        # the round marker
        $r = S 10; $cx = S 26; $cy = S 26
        $pen = New-Object System.Drawing.Pen($(if ($t.Selected) { $Accent } else { $Muted }), [float](S 2))
        $g.DrawEllipse($pen, ($cx - $r), ($cy - $r), ($r * 2), ($r * 2)); $pen.Dispose()
        if ($t.Selected) {
            $dot = S 5; $brush = New-Object System.Drawing.SolidBrush($Accent)
            $g.FillEllipse($brush, ($cx - $dot), ($cy - $dot), ($dot * 2), ($dot * 2)); $brush.Dispose()
        }
        $left = S 48
        [System.Windows.Forms.TextRenderer]::DrawText($g, $t.Title, (F 11 'Bold'),
            (New-Object System.Drawing.Rectangle($left, (S 13), ($sender.Width - $left - (S 14)), (S 26))), $Ink,
            [System.Windows.Forms.TextFormatFlags]'Left, Top, SingleLine, EndEllipsis')
        [System.Windows.Forms.TextRenderer]::DrawText($g, $t.Text, (F 9.5),
            (New-Object System.Drawing.Rectangle($left, (S 40), ($sender.Width - $left - (S 14)), ($sender.Height - (S 44)))), $Muted,
            [System.Windows.Forms.TextFormatFlags]'Left, Top, WordBreak, EndEllipsis')
    })
    $c.Add_MouseEnter({ $this.Tag.Hover = $true; $this.Invalidate() })
    $c.Add_MouseLeave({ $this.Tag.Hover = $false; $this.Invalidate() })
    $c.Add_Click({ Select-Choice $this })
    $parent.Controls.Add($c)
    return $c
}
function Set-ChoiceGroup($choices) { foreach ($c in $choices) { $c.Tag.Group = $choices } }
function Select-Choice($choice) {
    foreach ($c in $choice.Tag.Group) { $c.Tag.Selected = ($c -eq $choice); $c.Invalidate() }
    if ($choice.Tag.OnSelect) { & $choice.Tag.OnSelect $choice }
}

# ------------------------------------------------------------------ a message over the window
# Covers the whole window with a blurred, darkened copy of itself and puts a card in the
# middle: for things nobody should miss, like "You're offline". $buttons: @(text, kind, action).
function Blur-Window($form) {
    $w = $form.ClientSize.Width; $h = $form.ClientSize.Height
    $shot = New-Object System.Drawing.Bitmap($w, $h)
    $g = [System.Drawing.Graphics]::FromImage($shot)
    try {
        # what's on the screen right now: the window exactly as you see it
        $g.CopyFromScreen($form.PointToScreen((New-Object System.Drawing.Point(0, 0))), (New-Object System.Drawing.Point(0, 0)), $form.ClientSize)
    } catch {
        Write-Host "overlay: screen copy failed ($($_.Exception.Message)); drawing the controls instead"
        $g.Clear($Bg)
        $controls = @($form.Controls)
        for ($i = $controls.Count - 1; $i -ge 0; $i--) {        # back to front
            $ctl = $controls[$i]
            if ($ctl.Visible -and $ctl.Width -gt 0 -and $ctl.Height -gt 0) { try { $ctl.DrawToBitmap($shot, $ctl.Bounds) } catch { } }
        }
    }
    $g.Dispose()
    # a blur: shrink it a lot, then stretch it back smoothly (twice, for a softer result)
    $soft = $shot
    foreach ($factor in 5, 12) {
        $sw = [int][math]::Max([double]1, [math]::Floor($w / $factor)); $sh = [int][math]::Max([double]1, [math]::Floor($h / $factor))
        $small = New-Object System.Drawing.Bitmap($sw, $sh)
        $g = [System.Drawing.Graphics]::FromImage($small); $g.InterpolationMode = 'HighQualityBilinear'
        $g.DrawImage($soft, 0, 0, $sw, $sh); $g.Dispose()
        $big = New-Object System.Drawing.Bitmap($w, $h)
        $g = [System.Drawing.Graphics]::FromImage($big); $g.InterpolationMode = 'HighQualityBicubic'; $g.PixelOffsetMode = 'Half'
        $g.DrawImage($small, 0, 0, $w, $h); $g.Dispose(); $small.Dispose()
        if (-not [object]::ReferenceEquals($soft, $shot)) { $soft.Dispose() }
        $soft = $big
    }
    $shot.Dispose()
    $g = [System.Drawing.Graphics]::FromImage($soft)
    $shade = New-Object System.Drawing.SolidBrush((Fade $Bg 0.6)); $g.FillRectangle($shade, 0, 0, $w, $h); $shade.Dispose(); $g.Dispose()
    return $soft
}

function Show-Overlay($form, $title, $text, $buttons, $icon = 'offline') {
    # Careful with names here: PowerShell ignores case, so $card would be $Card (the colour).
    Hide-Overlay
    $layer = New-Object System.Windows.Forms.Panel
    $layer.Location = New-Object System.Drawing.Point(0, 0); $layer.Size = $form.ClientSize; $layer.BackColor = $Bg
    $picture = $null
    try { $picture = Blur-Window $form } catch { Write-Host "overlay: blur failed ($($_.Exception.Message))" }
    # the card, in logical units (S scales them), centred
    $cw = 480; $ch = 300
    $lx = [math]::Floor(($layer.Width / $script:Scale - $cw) / 2); $ly = [math]::Floor(($layer.Height / $script:Scale - $ch) / 2)
    $layer.Tag = @{ Picture = $picture; Box = (New-Object System.Drawing.Rectangle((S $lx), (S $ly), (S $cw), (S $ch))); Icon = $icon }
    Smooth $layer
    $layer.Add_Paint({
        param($sender, $e)
        $t = $sender.Tag; $g = $e.Graphics; $g.SmoothingMode = 'AntiAlias'
        if ($t.Picture) { $g.DrawImageUnscaled($t.Picture, 0, 0) } else { $g.Clear($Bg) }
        $r = $t.Box
        for ($k = 10; $k -ge 1; $k--) {                       # a soft shadow under the card
            Fill-Round $g (Fade ([System.Drawing.Color]::Black) 0.035) ($r.X - $k) ($r.Y - $k + (S 8)) ($r.Width + 2 * $k) ($r.Height + 2 * $k) (S (16 + $k))
        }
        Fill-Round $g $Card $r.X $r.Y $r.Width $r.Height (S 16)
        $edge = Round-Path ($r.X + 0.5) ($r.Y + 0.5) ($r.Width - 1) ($r.Height - 1) (S 16)
        $pen = New-Object System.Drawing.Pen($Track, [float]1); $g.DrawPath($pen, $edge); $pen.Dispose(); $edge.Dispose()
        # the icon: a glowing circle with wi-fi waves crossed out (or an exclamation mark)
        $cx = $r.X + $r.Width / 2; $cy = $r.Y + (S 58)
        foreach ($ring in @(@(40, 0.07), @(32, 0.16))) {
            $rad = S $ring[0]; $brush = New-Object System.Drawing.SolidBrush((Fade $Warning $ring[1]))
            $g.FillEllipse($brush, ($cx - $rad), ($cy - $rad), (2 * $rad), (2 * $rad)); $brush.Dispose()
        }
        $pen = New-Object System.Drawing.Pen($Warning, [float](S 3)); $pen.StartCap = 'Round'; $pen.EndCap = 'Round'
        if ($t.Icon -eq 'offline') {
            $base = $cy + (S 9)
            foreach ($wave in 18, 11) { $rad = S $wave; $g.DrawArc($pen, ($cx - $rad), ($base - $rad), (2 * $rad), (2 * $rad), 225, 90) }
            $dot = S 3; $brush = New-Object System.Drawing.SolidBrush($Warning)
            $g.FillEllipse($brush, ($cx - $dot), ($base - $dot), (2 * $dot), (2 * $dot)); $brush.Dispose()
            $slash = New-Object System.Drawing.Pen($Card, [float](S 7)); $slash.StartCap = 'Round'; $slash.EndCap = 'Round'
            $g.DrawLine($slash, ($cx - (S 17)), ($cy - (S 15)), ($cx + (S 17)), ($cy + (S 17))); $slash.Dispose()
            $g.DrawLine($pen, ($cx - (S 17)), ($cy - (S 15)), ($cx + (S 17)), ($cy + (S 17)))
        } else {
            $g.DrawLine($pen, $cx, ($cy - (S 14)), $cx, ($cy + (S 4)))
            $g.DrawLine($pen, $cx, ($cy + (S 13)), $cx, ($cy + (S 13)))
        }
        $pen.Dispose()
    })
    $heading = Add-Label $layer $title ($lx + 24) ($ly + 112) ($cw - 48) 34 (Font 16 'Bold') $Ink; $heading.TextAlign = 'MiddleCenter'
    $words = Add-Label $layer $text ($lx + 36) ($ly + 150) ($cw - 72) 72 (Font 10.5) $Muted; $words.TextAlign = 'TopCenter'
    $bw = 180; $gap = 14; $n = @($buttons).Count
    $bx = $lx + ($cw - ($n * $bw + ($n - 1) * $gap)) / 2
    for ($i = 0; $i -lt $n; $i++) {
        $spec = @($buttons)[$i]
        $button = Add-Button $layer $spec[0] ($bx + $i * ($bw + $gap)) ($ly + 230) $bw $spec[1]
        $button.BackColor = $Card                              # it sits on the card, not the layer
        $button.Tag.Action = $spec[2]
        # not here: removing the overlay inside its own button's click can crash WinForms;
        # Step-Animations does it on the next tick
        $button.Add_Click({ $script:OverlayAction = @{ Act = $this.Tag.Action } })
    }
    $form.Controls.Add($layer)
    $layer.BringToFront()
    $script:Overlay = $layer
}
function Hide-Overlay {
    if ($script:Overlay) {
        $o = $script:Overlay; $script:Overlay = $null
        $o.Parent.Controls.Remove($o)
        if ($o.Tag.Picture) { $o.Tag.Picture.Dispose() }
        $o.Dispose()
    }
}

# ------------------------------------------------------------------ the internet
function Test-Online {
    # quick: no network at all is known at once; otherwise one small request to PyPI
    try { if (-not [System.Net.NetworkInformation.NetworkInterface]::GetIsNetworkAvailable()) { return $false } } catch { }
    try {
        Invoke-WebRequest -Uri 'https://pypi.org/simple/pip/' -Method Head -TimeoutSec 6 -UseBasicParsing | Out-Null
        return $true
    } catch { return $false }
}

function Step-Animations($dt) {
    if ($script:OverlayAction) {                  # an overlay button was pressed
        $act = $script:OverlayAction.Act; $script:OverlayAction = $null
        Hide-Overlay
        if ($act) { & $act }
    }
    foreach ($c in $script:UiAnimated) {
        $t = $c.Tag
        switch ($t.Kind) {
            'bar' {
                $gap = $t.Target - $t.Shown
                if ([math]::Abs($gap) -gt 0.05) { $t.Shown += $gap * [math]::Min([double]1, $dt * 5); $c.Invalidate() }
                elseif ($t.Shown -ne $t.Target) { $t.Shown = $t.Target; $c.Invalidate() }
                if ($t.Busy) { $t.Shine += $dt * 0.55; $c.Invalidate() }
            }
            'carousel' { if ($t.T -lt 1) { $t.T = [math]::Min([double]1, $t.T + $dt / 0.5); $c.Invalidate() } }
            'stepper' { if ($t.States -contains 'now') { $t.Phase += $dt * 1.1; $c.Invalidate() } }
            'check' {
                $goal = if ($c.Checked) { 1.0 } else { 0.0 }
                if ($t.T -ne $goal) {
                    $step = $dt / 0.18                                   # a fifth of a second
                    $t.T = if ($goal -gt $t.T) { [math]::Min([double]1, $t.T + $step) } else { [math]::Max([double]0, $t.T - $step) }
                    $c.Invalidate()
                }
            }
        }
    }
}

function Add-Brand($form, $version) {
    # the left column: the orb, the name, the version; returns the panel (steps go under it)
    $column = New-Object System.Windows.Forms.Panel
    $column.Location = P 0 0; $column.Size = Z 280 580; $column.BackColor = $Side
    $form.Controls.Add($column)
    $pic = New-Object System.Windows.Forms.PictureBox
    $pic.Image = Load-Image (Join-Path $Root 'assets\jarvis.png')
    $pic.SizeMode = 'Zoom'; $pic.Location = P 92 40; $pic.Size = Z 96 96; $pic.BackColor = $Side
    $column.Controls.Add($pic)
    $name = Add-Label $column 'Jarvis' 0 146 280 44 (Font 22 'Bold') $Ink; $name.TextAlign = 'MiddleCenter'
    $what = Add-Label $column 'Local voice assistant' 0 190 280 22 (Font 10) $Muted; $what.TextAlign = 'MiddleCenter'
    $ver = Add-Label $column $version 0 212 280 20 (Font 9) $Faint; $ver.TextAlign = 'MiddleCenter'
    $rule = New-Object System.Windows.Forms.Panel
    $rule.Location = P 40 246; $rule.Size = Z 200 1; $rule.BackColor = $Line
    $column.Controls.Add($rule)
    return $column
}

function New-Window($title) {
    $form = New-Object System.Windows.Forms.Form
    $form.Text = $title
    $form.ClientSize = Z 860 580
    $form.FormBorderStyle = 'FixedSingle'
    $form.MaximizeBox = $false
    $form.StartPosition = 'CenterScreen'
    $form.BackColor = $Bg; $form.ForeColor = $Ink; $form.Font = Font 10
    $icon = Join-Path $Root 'assets\jarvis.ico'
    if (Test-Path $icon) {
        try { $form.Icon = New-Object System.Drawing.Icon((New-Object System.IO.MemoryStream(, [System.IO.File]::ReadAllBytes($icon)))) } catch { }
    }
    Smooth $form
    return $form
}

function New-Page($form) {
    $p = New-Object System.Windows.Forms.Panel
    $p.Location = P 320 0; $p.Size = Z 520 580; $p.BackColor = $Bg; $p.Visible = $false
    $form.Controls.Add($p)
    return $p
}

function Read-Version {
    try {
        $init = Get-Content -Raw -LiteralPath (Join-Path $Root 'agent\__init__.py')
        if ($init -match '__version__\s*=\s*"([^"]+)"') { return 'v' + $Matches[1] }
    } catch { }
    return ''
}
