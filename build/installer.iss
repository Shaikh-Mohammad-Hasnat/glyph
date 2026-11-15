; Compile with: ISCC.exe build\installer.iss   ->  dist\GlyphSetup.exe
#define AppVer "0.5.1"

[Setup]
AppId={{6E7C2B4A-3F1D-4C8E-9A51-0B7D2E4F9C13}
AppName=Glyph
AppVersion={#AppVer}
AppPublisher=Glyph
DefaultDirName={localappdata}\Programs\Glyph
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=GlyphSetup
SetupIconFile=glyph.ico
UninstallDisplayIcon={app}\Glyph.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Files]
Source: "..\dist\Glyph\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{userprograms}\Glyph"; Filename: "{app}\Glyph.exe"
Name: "{userdesktop}\Glyph"; Filename: "{app}\Glyph.exe"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "Glyph"; ValueData: """{app}\Glyph.exe"" --tray"; Flags: uninsdeletevalue

[Run]
Filename: "{app}\Glyph.exe"; Description: "Start Glyph now"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "taskkill"; Parameters: "/IM Glyph.exe /F"; Flags: runhidden; RunOnceId: "KillGlyph"

[UninstallDelete]
Type: filesandordirs; Name: "{userappdata}\Glyph"
