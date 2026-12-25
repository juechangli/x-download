$ErrorActionPreference = 'Stop'
Set-Location "$PSScriptRoot\..\.."
$version = python -c "import x_video_downloader as x; print(x.__version__)"
if ($LASTEXITCODE -ne 0 -or $version -notmatch '^\d+\.\d+\.\d+$') { throw 'Invalid version' }
$env:QT_QPA_PLATFORM = 'offscreen'
python packaging/macos/icon.py
if ($LASTEXITCODE) { throw 'Icon rendering failed' }
Remove-Item Env:QT_QPA_PLATFORM
python -c "from PySide6.QtGui import QImage; assert QImage('build/Download.iconset/icon_256x256.png').save('build/download.ico')"
if ($LASTEXITCODE) { throw 'Icon conversion failed' }
python -m PyInstaller --noconfirm --clean --windowed --onedir --noupx --name 'X Video Downloader' --icon build/download.ico --add-data 'watermark_worker.py:.' --add-data 'detection.lock:.' --collect-data certifi x_video_downloader.py
if ($LASTEXITCODE) { throw 'PyInstaller failed' }
$compiler = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
if (!(Test-Path $compiler)) { $compiler = (Get-Command ISCC.exe).Source }
& $compiler /Qp "/DAppVersion=$version" packaging/windows/setup.iss
if ($LASTEXITCODE) { throw 'Inno Setup failed' }
