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
ffmpeg -v error -f lavfi -i color=size=128x96:duration=6 -f lavfi -i anullsrc -t 6 -vf drawbox=x=16:y=16:w=32:h=16:c=white:t=fill -metadata:s:v handler_name=X-Qaptuur -c:a aac -c:v mpeg4 -y $clip
if ($LASTEXITCODE) { throw 'Fixture failed' }
$out = Join-Path $env:RUNNER_TEMP 'output'
$root = Join-Path $HOME '.local\share\XVideoDownloader\detection'
function Invoke-InstalledTool([string]$arguments) {
    $job = Start-Process $exe -ArgumentList $arguments -Wait -PassThru
    if ($job.ExitCode) {
        Get-ChildItem "$out" -Recurse -Filter '*.txt' -ErrorAction SilentlyContinue | Get-Content -Encoding utf8
        throw "Application returned $($job.ExitCode) for $arguments"
    }
}
$env:PATH = "$env:SystemRoot\system32;$env:SystemRoot"
Invoke-InstalledTool "--local `"$clip`" --repair 10,10,44,28 -o `"$out`""
if (!(Test-Path "$out\*.mp4") -or !(Test-Path "$root\ffmpeg-*\ffprobe.exe") -or (Test-Path "$root\video.jit")) { throw 'Video-only setup or repair failed' }
Write-Host 'Video tools installed on demand and repaired a test video'
Invoke-InstalledTool "--local `"$clip`" --scan -o `"$out`""
if (!(Test-Path "$root\video.jit") -or !(Test-Path "$root\audio.pth") -or !(Test-Path "$root\python-*\.ready")) { throw 'Model setup failed' }
Write-Host 'Installed and ran both detection models'
$env:HTTPS_PROXY = 'http://127.0.0.1:1'
Invoke-InstalledTool '--prepare'
Remove-Item Env:HTTPS_PROXY
Write-Host 'Cached setup completed without network'
$clean = Start-Process $exe -ArgumentList "--local `"$clip`" --clean -o `"$out`"" -Wait -PassThru
if ($clean.ExitCode -or !(Test-Path "$out\video-*.mp4")) { throw 'Installed app failed MP4 export' }
$uninstall = Start-Process "$dest\unins000.exe" -ArgumentList $argsSilent -Wait -PassThru
if ($uninstall.ExitCode -or (Test-Path $exe)) { throw 'Uninstall failed' }
Write-Host "Install, launch, export and uninstall passed"
Get-FileHash $installer.FullName -Algorithm SHA256
