$ErrorActionPreference = 'Stop'
Set-Location "$PSScriptRoot\..\.."
$installer = Get-Item 'dist/*-Windows-x64-Setup.exe'
$dest = Join-Path $env:RUNNER_TEMP 'X Download Test'
$argsSilent = '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP-'
$setup = Start-Process -FilePath $installer.FullName -ArgumentList "$argsSilent /DIR=`"$dest`"" -Wait -PassThru
if ($setup.ExitCode -ne 0) { throw 'Installation failed' }
$exe = Join-Path $dest 'X Video Downloader.exe'
if (!(Test-Path "$dest\_internal\watermark_worker.py")) { throw 'Missing worker' }
$app = Start-Process -FilePath $exe -PassThru
try {
    for ($i = 0; $i -lt 60; $i++) {
        Start-Sleep -Milliseconds 500
        $app.Refresh()
        if ($app.HasExited) { throw "Early exit: $($app.ExitCode)" }
        if ($app.MainWindowHandle -ne 0) { break }
    }
    $version = python -c "import x_video_downloader as x; print(x.__version__)"
    if ($app.MainWindowHandle -eq 0 -or !$app.MainWindowTitle.Contains($version)) {
        throw 'Expected versioned main window did not open'
    }
    Write-Host "Launched $($app.MainWindowTitle)"
} finally {
    if (!$app.HasExited) {
        $null = $app.CloseMainWindow()
        if (!$app.WaitForExit(5000)) { $app.Kill() }
    }
}
$clip = Join-Path $env:RUNNER_TEMP 'demo.mp4'
ffmpeg -v error -f lavfi -i color=size=64x64:duration=1 -metadata:s:v handler_name=X-Qaptuur -c:v mpeg4 -y $clip
if ($LASTEXITCODE) { throw 'Fixture failed' }
$out = Join-Path $env:RUNNER_TEMP 'output'
$clean = Start-Process $exe -ArgumentList "--local `"$clip`" --clean -o `"$out`"" -Wait -PassThru
if ($clean.ExitCode -or !(Test-Path "$out\video-*.mp4")) { throw 'Installed app failed MP4 export' }
$uninstall = Start-Process "$dest\unins000.exe" -ArgumentList $argsSilent -Wait -PassThru
if ($uninstall.ExitCode -or (Test-Path $exe)) { throw 'Uninstall failed' }
Write-Host "Install, launch, export and uninstall passed"
Get-FileHash $installer.FullName -Algorithm SHA256
