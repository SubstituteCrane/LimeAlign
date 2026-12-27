; Inno Setup:  iscc /DVersion=1.0-beta8 release\windows.iss   ->  out\LimeAlign-<version>-Windows-Setup.exe
#ifndef Version
  #define Version "dev"
#endif
[Setup]
AppId={{6E0B3C52-6C0B-4B0E-9C61-6D1E3A0F7A51}
AppName=Lime Align
AppVersion={#Version}
DefaultDirName={autopf}\Lime Align
DisableProgramGroupPage=yes
; installs for the current user only: no administrator rights
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\out
OutputBaseFilename=LimeAlign-{#Version}-Windows-Setup
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\LimeAlign.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "ru"; MessagesFile: "compiler:Languages\Russian.isl"
[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
[InstallDelete]
; files of the previous version must not mix with the new ones
Type: filesandordirs; Name: "{app}\_internal"
[Files]
Source: "..\dist\LimeAlign\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
[Icons]
Name: "{autoprograms}\Lime Align"; Filename: "{app}\LimeAlign.exe"
Name: "{autodesktop}\Lime Align"; Filename: "{app}\LimeAlign.exe"; Tasks: desktopicon
[Run]
Filename: "{app}\LimeAlign.exe"; Description: "{cm:LaunchProgram,Lime Align}"; Flags: nowait postinstall skipifsilent
