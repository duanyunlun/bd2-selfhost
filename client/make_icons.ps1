# 生成两个桌面快捷方式用的图标：官服（蓝）/ 自建服（绿）
#
#   pwsh client\make_icons.ps1
#
# 输出 client\assets\official.ico / private.ico（256x256 PNG-in-ICO）
Add-Type -AssemblyName System.Drawing

$outDir = Join-Path $PSScriptRoot 'assets'
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

function New-RoundIcon {
  param(
    [string]$Name,
    [System.Drawing.Color]$Bg,
    [System.Drawing.Color]$Border,
    [string]$Text,
    [string]$Preview
  )
  $size = 256
  $bmp = New-Object System.Drawing.Bitmap $size, $size
  $g = [System.Drawing.Graphics]::FromImage($bmp)
  $g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
  $g.TextRenderingHint = [System.Drawing.Text.TextRenderingHint]::AntiAliasGridFit
  $g.Clear([System.Drawing.Color]::Transparent)

  $pad = 8
  $r = 52
  $rect = New-Object System.Drawing.RectangleF $pad, $pad, ($size - 2 * $pad), ($size - 2 * $pad)
  $path = New-Object System.Drawing.Drawing2D.GraphicsPath
  $d = $r * 2
  $path.AddArc($rect.X, $rect.Y, $d, $d, 180, 90)
  $path.AddArc($rect.Right - $d, $rect.Y, $d, $d, 270, 90)
  $path.AddArc($rect.Right - $d, $rect.Bottom - $d, $d, $d, 0, 90)
  $path.AddArc($rect.X, $rect.Bottom - $d, $d, $d, 90, 90)
  $path.CloseFigure()

  $brush = New-Object System.Drawing.SolidBrush $Bg
  $g.FillPath($brush, $path)
  $pen = New-Object System.Drawing.Pen $Border, 6
  $g.DrawPath($pen, $path)

  $font = New-Object System.Drawing.Font 'Microsoft YaHei', 132, ([System.Drawing.FontStyle]::Bold), ([System.Drawing.GraphicsUnit]::Pixel)
  $fmt = New-Object System.Drawing.StringFormat
  $fmt.Alignment = [System.Drawing.StringAlignment]::Center
  $fmt.LineAlignment = [System.Drawing.StringAlignment]::Center
  $textRect = New-Object System.Drawing.RectangleF 0, 6, $size, $size
  $g.DrawString($Text, $font, [System.Drawing.Brushes]::White, $textRect, $fmt)

  $pngPath = Join-Path $outDir ($Name + '.png')
  $bmp.Save($pngPath, [System.Drawing.Imaging.ImageFormat]::Png)

  # PNG-in-ICO（Vista+ 支持；256 用 0 表示）
  $png = [System.IO.File]::ReadAllBytes($pngPath)
  $ms = New-Object System.IO.MemoryStream
  $bw = New-Object System.IO.BinaryWriter $ms
  $bw.Write([uint16]0); $bw.Write([uint16]1); $bw.Write([uint16]1)
  $bw.Write([byte]0); $bw.Write([byte]0)      # 宽/高 0 = 256
  $bw.Write([byte]0); $bw.Write([byte]0)      # 调色板/保留
  $bw.Write([uint16]1); $bw.Write([uint16]32) # planes / bpp
  $bw.Write([uint32]$png.Length); $bw.Write([uint32]22)
  $bw.Write($png)
  $bw.Flush()
  $icoPath = Join-Path $outDir ($Name + '.ico')
  [System.IO.File]::WriteAllBytes($icoPath, $ms.ToArray())

  $bw.Dispose(); $ms.Dispose(); $g.Dispose(); $bmp.Dispose()
  Write-Host ("  {0}  ({1} bytes)" -f $icoPath, (Get-Item $icoPath).Length)
}

Write-Host '生成图标:'
New-RoundIcon -Name 'official' -Text '官' `
  -Bg ([System.Drawing.Color]::FromArgb(255, 30, 90, 168)) `
  -Border ([System.Drawing.Color]::FromArgb(255, 150, 200, 255))
New-RoundIcon -Name 'private' -Text '自' `
  -Bg ([System.Drawing.Color]::FromArgb(255, 28, 122, 76)) `
  -Border ([System.Drawing.Color]::FromArgb(255, 150, 235, 190))
