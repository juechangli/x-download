#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../.."
version="$(python -c 'import x_video_downloader as x; print(x.__version__)')"
name="X Video Downloader"
app="dist/$name.app"
mkdir -p build
QT_QPA_PLATFORM=offscreen python packaging/macos/icon.py
iconutil -c icns build/Download.iconset -o build/Download.icns
python -m PyInstaller --noconfirm --windowed --onedir --noupx \
    --name "$name" --osx-bundle-identifier io.github.juechangli.xdownload \
    --icon "$PWD/build/Download.icns" --specpath build \
    --add-data "$PWD/watermark_worker.py:." --add-data "$PWD/detection.lock:." --collect-data certifi --target-arch arm64 "$PWD/x_video_downloader.py"
plist="$app/Contents/Info.plist"
plutil -replace CFBundleShortVersionString -string "$version" "$plist"
plutil -replace CFBundleVersion -string "$version" "$plist"
plutil -replace NSHumanReadableCopyright -string "Copyright 2026 GodLin" "$plist"
plutil -replace CFBundleDisplayName -string "X 视频下载器" "$plist"
codesign --force --sign - "$app"
codesign --verify --strict --deep "$app"
