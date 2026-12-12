; Inno Setup script for TabStudio (per-user install, no admin rights).
; Build (after scripts\build.ps1):  ISCC.exe packaging\installer.iss
; Optional: place MicrosoftEdgeWebview2Setup.exe (Evergreen standalone bootstrapper) in
; packaging\assets\ before building so the installer can install WebView2 offline.
#define AppName "TabStudio"
#define AppVersion "0.1.0"
#define AppExe "TabStudio.exe"
#define SourceDir "..\dist\TabStudio"
#define WebView2Setup "assets\MicrosoftEdgeWebview2Setup.exe"

[Setup]
AppId={{6B0B2B0E-4B8E-4E0B-9A3C-7B7D3C5C9A11}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=TabStudio
DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName={#AppName}
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=TabStudio-Setup-{#AppVersion}
UninstallDisplayIcon={app}\{#AppExe}
Compression=lzma2/ultra64
SolidCompression=yes
DiskSpanning=no
WizardStyle=modern
DisableProgramGroupPage=yes

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Shortcuts:"

[Files]
; vcruntime140_threads.dll is already inside dist\TabStudio\_internal (copied by the PyInstaller spec).
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
#ifexist "assets\MicrosoftEdgeWebview2Setup.exe"
Source: "{#WebView2Setup}"; DestDir: "{tmp}"; Flags: deleteafterinstall; Check: not IsWebView2Installed
#endif

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
#ifexist "assets\MicrosoftEdgeWebview2Setup.exe"
Filename: "{tmp}\MicrosoftEdgeWebview2Setup.exe"; Parameters: "/silent /install"; StatusMsg: "Installing Microsoft Edge WebView2 Runtime..."; Flags: waituntilterminated; Check: not IsWebView2Installed
#endif
Filename: "{app}\{#AppExe}"; Description: "Launch {#AppName}"; Flags: nowait postinstall skipifsilent

[Code]
const
  WebView2Key = 'SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';

function IsWebView2Installed: Boolean;
var
  Version: String;
begin
  Result :=
    (RegQueryStringValue(HKLM, 'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', Version) or
     RegQueryStringValue(HKLM, WebView2Key, 'pv', Version) or
     RegQueryStringValue(HKCU, WebView2Key, 'pv', Version)) and
    (Version <> '') and (Version <> '0.0.0.0');
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    DataDir := ExpandConstant('{localappdata}\TabStudio');
    if DirExists(DataDir) then
      if MsgBox('Also delete your song library and settings?' + #13#10 + DataDir + #13#10#13#10 +
                'Choose No to keep them (recommended).', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
        DelTree(DataDir, True, True, True);
  end;
end;
