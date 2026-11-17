; Inno Setup 6 (optional). package.bat uses it only when ISCC.exe is found.
; Keep AppId unchanged: running a newer setup.exe then updates the existing install in place.
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
[Setup]
AppId={{6F3B8C52-9A1D-4E7B-B0C4-5D2E1A7F9C10}
AppName=PDF1
AppVersion={#AppVersion}
DefaultDirName={autopf}\PDF1
DefaultGroupName=PDF1
PrivilegesRequired=lowest
OutputDir=..\dist\release
OutputBaseFilename=PDF1-{#AppVersion}-setup
SetupIconFile=..\assets\app.ico
UninstallDisplayIcon={app}\PDF1.exe
Compression=lzma2
SolidCompression=yes
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
[Languages]
Name: "japanese"; MessagesFile: "compiler:Languages\Japanese.isl"
[Files]
Source: "..\dist\PDF1\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
[Icons]
Name: "{autoprograms}\PDF1"; Filename: "{app}\PDF1.exe"
Name: "{autodesktop}\PDF1"; Filename: "{app}\PDF1.exe"; Tasks: desktopicon
[Tasks]
Name: "desktopicon"; Description: "デスクトップにアイコンを作る"; Flags: unchecked
[Run]
Filename: "{app}\PDF1.exe"; Description: "PDF1 を起動"; Flags: nowait postinstall skipifsilent
