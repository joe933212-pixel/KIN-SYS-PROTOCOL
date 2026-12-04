#define AppName "KIN-SYS Protocol"
#define AppVersion "0.2.0"
#define AppPublisher "Joel Kagoro · Kin Tech (U) Ltd"
#define AppExeName "KIN-SYS.exe"
#ifndef PayloadDir
  #define PayloadDir "build\payload"
#endif

[Setup]
AppId={{B7E2C6B0-5A41-4E42-9D5C-6F2B1A0E0C24}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
AppCopyright=Copyright © 2026 Joel Kagoro
DefaultDirName={localappdata}\Programs\KIN-SYS
DefaultGroupName=KIN-SYS Protocol
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesInstallIn64BitMode=x64
ArchitecturesAllowed=x64
OutputDir=build\installer
OutputBaseFilename=KIN-SYS-Setup-Windows-x64
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\{#AppExeName}
SetupLogging=yes
CloseApplications=force
RestartApplications=no
Uninstallable=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: unchecked

[Files]
Source: "{#PayloadDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#PayloadDir}\webview2-standalone.exe"; DestDir: "{tmp}"; Flags: deleteafterinstall

[Icons]
Name: "{group}\KIN-SYS Protocol"; Filename: "{app}\{#AppExeName}"
Name: "{autodesktop}\KIN-SYS Protocol"; Filename: "{app}\{#AppExeName}"; Tasks: desktopicon

[Run]
Filename: "{tmp}\webview2-standalone.exe"; Parameters: "/silent /install"; StatusMsg: "Installing Microsoft WebView2 runtime…"; Flags: runhidden waituntilterminated
Filename: "{app}\{#AppExeName}"; Description: "Launch KIN-SYS Protocol"; Flags: postinstall nowait skipifsilent

[UninstallDelete]
; User data is intentionally preserved under LocalAppData\KIN-SYS.

[Code]
function InitializeSetup(): Boolean;
begin
  if not IsWin64 then
  begin
    MsgBox('KIN-SYS Desktop requires 64-bit Windows.', mbError, MB_OK);
    Result := False;
    Exit;
  end;
  Result := True;
end;
