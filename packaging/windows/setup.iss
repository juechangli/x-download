#ifndef AppVersion
  #error AppVersion is required
#endif

[Setup]
AppId=io.github.juechangli.xdownload
AppName=X Video Downloader
AppVersion={#AppVersion}
VersionInfoVersion={#AppVersion}.0
AppPublisher=GodLin
AppPublisherURL=https://github.com/juechangli/x-download
DefaultDirName={localappdata}\Programs\X Video Downloader
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DisableProgramGroupPage=yes
SetupIconFile=..\..\build\download.ico
UninstallDisplayIcon={app}\X Video Downloader.exe
LicenseFile=..\..\LICENSE
OutputDir=..\..\dist
OutputBaseFilename=x-download-v{#AppVersion}-Windows-x64-Setup
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern

[Tasks]
Name: desktopicon; Description: "{cm:CreateDesktopIcon}"; Flags: unchecked

[Files]
Source: "..\..\dist\X Video Downloader\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\VIDEO_TOOLS.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\macos\THIRD_PARTY.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\licenses\*"; DestDir: "{app}\licenses"; Flags: ignoreversion
Source: "..\macos\detection.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{userprograms}\X Video Downloader"; Filename: "{app}\X Video Downloader.exe"
Name: "{userdesktop}\X Video Downloader"; Filename: "{app}\X Video Downloader.exe"; Tasks: desktopicon
