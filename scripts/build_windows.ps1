# Builds dist\ZZZ-Disc-Scanner-<version>-win64.zip. Needs Python 3.11+ (tested with 3.12, 64-bit).
param([switch]$SkipTests)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot)
$python = '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) {
    python -m venv .venv
    & $python -m pip install -q -e '.[dev]'
    if ($LASTEXITCODE) { throw 'pip install failed' }
}
if (-not $SkipTests) {
    & $python -m pytest -q -n 6
    if ($LASTEXITCODE) { throw 'Tests failed' }
}
$version = & $python -c 'import zzz_inventory_scanner as z; print(z.__version__)'
& $python -m PyInstaller --noconfirm --clean --log-level WARN --onedir --windowed --name ZZZDiscScanner `
    --distpath build\app --workpath build\work --specpath build `
    --collect-data rapidocr_onnxruntime --collect-data zzz_inventory_scanner `
    --add-binary "$PWD\src\zzz_inventory_scanner\bin\ViGEmClient.dll;zzz_inventory_scanner\bin" `
    --icon "$PWD\src\zzz_inventory_scanner\ui\icon.ico" --exclude-module tkinter `
    --exclude-module pytest --exclude-module matplotlib scripts\launcher.py
if ($LASTEXITCODE) { throw 'PyInstaller failed' }
$app = 'build\app\ZZZDiscScanner'
# Never used here: video files, a second copy of the text engine, and the AVIF format.
Remove-Item "$app\_internal\cv2\opencv_videoio_ffmpeg*.dll", "$app\_internal\onnxruntime\capi\onnxruntime.dll", `
    "$app\_internal\PIL\_avif*.pyd"
$check = Start-Process "$app\ZZZDiscScanner.exe" '--read-image', "`"$PWD\tests\fixtures\card_astral_6_one_line.png`"" -Wait -PassThru
if ($check.ExitCode) { throw 'The packaged app cannot read a disc' }
Remove-Item -Recurse "$app\scans"
Copy-Item README.md, LICENSE, CHANGELOG.md, THIRD_PARTY_NOTICES.md $app
& $python scripts\collect_licenses.py "$app\licenses"
if ($LASTEXITCODE) { throw 'Collecting licences failed' }
New-Item -ItemType Directory -Force dist | Out-Null
$zip = "dist\ZZZ-Disc-Scanner-$version-win64.zip"
Compress-Archive -Path $app -DestinationPath $zip -Force
"$((Get-FileHash $zip -Algorithm SHA256).Hash.ToLower())  $(Split-Path $zip -Leaf)`n" | Out-File "$zip.sha256" -Encoding ascii -NoNewline
Get-Item $zip | Select-Object FullName, Length
