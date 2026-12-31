; The Windows installer. Run it through build.py, which makes the files it needs.
#define Name "Tarang"
#define Version "2.0.0"

[Setup]
AppId=TarangVoiceAssistant
AppName={#Name}
AppVersion={#Version}
AppPublisher=Tarang
AppPublisherURL=https://github.com/tanmayai23/tarang
; For the current user only, so no administrator password is needed
PrivilegesRequired=lowest
DefaultDirName={autopf}\{#Name}
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
LicenseFile=..\LICENSE
SetupIconFile=..\Frontend\bars.ico
UninstallDisplayIcon={app}\Tarang.exe
UninstallDisplayName={#Name}
WizardStyle=modern
Compression=lzma2
SolidCompression=yes
OutputBaseFilename={#Name}Setup
; The lock from Backend/desktop.py: asks to quit the app before its files are replaced or removed
AppMutex=Local\HeyDudeVoiceAssistant

[Tasks]
Name: desktopicon; Description: "{cm:CreateDesktopIcon}"

[InstallDelete]
; Files of an older version
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#Work}\app\Tarang\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "{#Work}\settings.env"; DestDir: "{localappdata}\HeyDude"; DestName: ".env"; Flags: onlyifdoesntexist uninsneveruninstall

[Icons]
Name: "{autoprograms}\{#Name}"; Filename: "{app}\Tarang.exe"
Name: "{autoprograms}\{#Name} settings file (AI key)"; Filename: "{sys}\notepad.exe"; Parameters: """{localappdata}\HeyDude\.env"""
Name: "{autodesktop}\{#Name}"; Filename: "{app}\Tarang.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Tarang.exe"; Description: "{cm:LaunchProgram,{#Name}}"; Flags: nowait postinstall skipifsilent

[Code]
const
  RunKey = 'Software\Microsoft\Windows\CurrentVersion\Run';

{ Remove "Start with Windows", unless it belongs to a copy run from source. Notes, chats and settings stay. }
procedure CurUninstallStepChanged(Step: TUninstallStep);
var
  Command: String;
begin
  if (Step = usUninstall) and RegQueryStringValue(HKCU, RunKey, 'HeyDude', Command)
     and (Pos(Lowercase(ExpandConstant('{app}\Tarang.exe')), Lowercase(Command)) > 0) then
    RegDeleteValue(HKCU, RunKey, 'HeyDude');
end;
