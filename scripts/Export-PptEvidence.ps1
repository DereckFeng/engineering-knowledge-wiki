#requires -Version 7.0
[CmdletBinding()]
param(
    [Parameter(Mandatory)]
    [string[]]$Path,
    [Parameter(Mandatory)]
    [string]$Output,
    [ValidateRange(1, 10000)]
    [int[]]$RenderSlide,
    [switch]$RenderAll,
    [ValidateRange(800, 2500)]
    [int]$RenderWidth = 1440
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Add-TextLines {
    param($Lines, [string]$Value)
    foreach ($line in ($Value -split '[\r\n\v\f]')) {
        $clean = ($line -replace '[\x00-\x08\x0E-\x1F]', '').Trim()
        if ($clean) { $Lines.Add($clean) }
    }
}

function Read-SlideShape {
    param($Shape, $Lines, $Visuals)
    $type = [int]$Shape.Type
    # 旧版文件可能把图片包装为占位符，按占位符内部类型识别。
    if ($type -eq 14) { $type = [int]$Shape.PlaceholderFormat.ContainedType }
    if ($type -eq 6) {
        foreach ($child in $Shape.GroupItems) { Read-SlideShape $child $Lines $Visuals }
        return
    }
    if ($Shape.HasTable -eq -1) {
        $table = $Shape.Table
        for ($row = 1; $row -le $table.Rows.Count; $row++) {
            $cells = for ($column = 1; $column -le $table.Columns.Count; $column++) {
                $table.Cell($row, $column).Shape.TextFrame.TextRange.Text -replace '[\r\n\v\f]+', ' '
            }
            Add-TextLines $Lines ($cells -join ' | ')
        }
        return
    }
    # 仅记录插图和嵌入对象的存在，不访问外部链接或运行嵌入对象。
    if ($type -in @(3, 7, 10, 11, 13, 15, 16, 21, 24, 26, 28, 29)) {
        $Visuals.Add($type)
    }
    if ($Shape.HasTextFrame -eq -1 -and $Shape.TextFrame.HasText -eq -1) {
        Add-TextLines $Lines $Shape.TextFrame.TextRange.Text
    }
}

$files = @(foreach ($item in $Path) {
    $file = Get-Item -LiteralPath $item
    if ($file.PSIsContainer -or $file.Extension -notin @('.ppt', '.pptx')) {
        throw "Expected a .ppt or .pptx file: $item"
    }
    $file
})
if ($RenderSlide -and $files.Count -ne 1) { throw 'Rendering requires exactly one input file.' }
if ($RenderSlide -and $RenderAll) { throw 'Use either -RenderSlide or -RenderAll.' }
if (@($files.BaseName | Sort-Object -Unique).Count -ne $files.Count) { throw 'Input base names must be unique.' }
$destination = (New-Item -Path $Output -ItemType Directory -Force).FullName
$existingPowerPoint = @(Get-Process -Name POWERPNT -ErrorAction SilentlyContinue).Count -gt 0
$powerPoint = New-Object -ComObject PowerPoint.Application
$automationSecurity = $powerPoint.AutomationSecurity
try {
    $powerPoint.AutomationSecurity = 3
    foreach ($file in $files) {
        $digest = (Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
        $presentation = $powerPoint.Presentations.Open($file.FullName, -1, 0, 0)
        try {
            $records = foreach ($slide in $presentation.Slides) {
                $lines = [Collections.Generic.List[string]]::new()
                $visuals = [Collections.Generic.List[int]]::new()
                foreach ($shape in $slide.Shapes) { Read-SlideShape $shape $lines $visuals }
                [ordered]@{ page = [int]$slide.SlideIndex; lines = @($lines.ToArray()); visual_types = @($visuals.ToArray()) }
            }
            $pagesToRender = if ($RenderAll) { 1..$presentation.Slides.Count } else { $RenderSlide }
            foreach ($page in $pagesToRender) {
                $image = Join-Path $destination ('{0}-{1:0000}.png' -f $file.BaseName, $page)
                $presentation.Slides.Item($page).Export($image, 'PNG', $RenderWidth)
            }
        } finally {
            $presentation.Close()
        }
        $record = [ordered]@{
            schema = 1; file = $file.Name; sha256 = $digest; slides = @($records)
        }
        $outputFile = Join-Path $destination "$($file.BaseName).json"
        $temporary = Join-Path $destination ([IO.Path]::GetRandomFileName())
        try {
            [IO.File]::WriteAllText($temporary, ($record | ConvertTo-Json -Depth 6), [Text.UTF8Encoding]::new($false))
            [IO.File]::Move($temporary, $outputFile, $true)
        } finally {
            if ([IO.File]::Exists($temporary)) { [IO.File]::Delete($temporary) }
        }
        "{0}: {1} slides" -f $file.Name, $record.slides.Count
    }
} finally {
    try { $powerPoint.AutomationSecurity = $automationSecurity }
    finally {
        if (-not $existingPowerPoint -and $powerPoint.Presentations.Count -eq 0) { $powerPoint.Quit() }
        [void][Runtime.InteropServices.Marshal]::ReleaseComObject($powerPoint)
    }
}
