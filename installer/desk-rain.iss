; Inno Setup script for the Windows installer. build.py runs it, passing AppVersion.
; Installs for the current user only, so it never asks for administrator rights.

#ifndef AppVersion
  #error Run installer/build.py, which passes /DAppVersion
#endif

[Setup]
; Identifies the app to Windows across versions: never change it.
AppId={{7D0B6C1E-52B4-4C0B-9C57-3B1F0A6E8D24}
AppName=desk-rain
AppVersion={#AppVersion}
AppPublisher=Wren Hauser
AppPublisherURL=https://github.com/Wren-Hauser/desk-rain
VersionInfoVersion={#AppVersion}
DefaultDirName={autopf}\desk-rain
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DisableProgramGroupPage=yes
DisableDirPage=auto
WizardStyle=modern
SetupIconFile=..\build\generated\desk-rain.ico
UninstallDisplayIcon={app}\desk-rain-gui.exe
OutputDir=..\dist
OutputBaseFilename=desk-rain-{#AppVersion}-setup
Compression=lzma2
SolidCompression=yes
; An upgrade closes the running app, so its files can be replaced.
CloseApplications=force
RestartApplications=no

[Tasks]
Name: startup; Description: "Start desk-rain when I sign in to Windows"; Flags: unchecked
Name: desktopicon; Description: "Create a desktop shortcut"; Flags: unchecked

[InstallDelete]
; Libraries from an older version must not linger next to the new ones.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\desk-rain\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\desk-rain"; Filename: "{app}\desk-rain-gui.exe"
Name: "{autodesktop}\desk-rain"; Filename: "{app}\desk-rain-gui.exe"; Tasks: desktopicon
Name: "{userstartup}\desk-rain"; Filename: "{app}\desk-rain-gui.exe"; Tasks: startup

[Run]
Filename: "{app}\desk-rain-gui.exe"; Description: "Start desk-rain"; Flags: nowait postinstall skipifsilent

[Code]
// Setup closes a running app by itself (CloseApplications), but the uninstaller doesn't, and
// would leave the files in use behind. Matches the full path: other copies are left alone.
procedure CloseRunningApp();
var
  Locator, Service, Processes, Process: Variant;
  Index: Integer;
begin
  try
    Locator := CreateOleObject('WbemScripting.SWbemLocator');
    Service := Locator.ConnectServer('.', 'root\cimv2');
    Processes := Service.ExecQuery(
      'SELECT * FROM Win32_Process WHERE Name = "desk-rain-gui.exe"');
    for Index := 0 to Processes.Count - 1 do
    begin
      Process := Processes.ItemIndex(Index);
      if CompareText(Process.ExecutablePath, ExpandConstant('{app}\desk-rain-gui.exe')) = 0 then
        Process.Terminate();
    end;
    Sleep(500);  // let Windows release the files
  except
    Log('Could not close the running app: ' + GetExceptionMessage);
  end;
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
begin
  if Step = usUninstall then
    CloseRunningApp();
end;
