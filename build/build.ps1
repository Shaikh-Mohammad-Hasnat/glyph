# Builds <Out>\Glyph\Glyph.exe (folder build: fewer antivirus false positives than one-file, no UPX).
param([string]$Out = "dist")
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root
$py = "$root\.venv\Scripts\python.exe"
& $py -m pip install -q pyinstaller
& $py -c "from glyph.app import icon_image; im=icon_image(256); im.save(r'build\glyph.ico', sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])"
& $py -m PyInstaller --noconfirm --clean --windowed --name Glyph --icon "$root\build\glyph.ico" `
    --noupx --add-data "$root\glyph\ui;glyph\ui" --version-file "$root\build\version.txt" `
    --distpath "$root\$Out" --workpath "$root\build\work" --specpath "$root\build" `
    "$root\glyph\__main__.py"
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }
Write-Host "Built: $root\$Out\Glyph\Glyph.exe"
