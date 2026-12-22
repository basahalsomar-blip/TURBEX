; TURBEX installer (Inno Setup 6). Built by packaging\build_release.py, which passes:
;   /DAppVersion=1.2.3  /DRepo=owner/name  /DSourceDir=<PyInstaller output>  /DOutDir=<output folder>
; Result: <OutDir>\Setup.exe

#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif
#ifndef Repo
  #define Repo "basahalsomar-blip/TURBEX"
#endif
#ifndef SourceDir
  #define SourceDir "..\dist\TURBEX"
#endif
#ifndef OutDir
  #define OutDir "..\dist"
#endif
#define AppName "TURBEX"
#define AppExe "TURBEX.exe"
#define AppUserModelID "TURBEX.UniversalGameLauncher"

[Setup]
AppId={{6E0C2B7A-5D7E-4C1B-9A4F-7B7C1D2E9A10}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=TURBEX
AppPublisherURL=https://github.com/{#Repo}
AppSupportURL=https://github.com/{#Repo}/issues
AppUpdatesURL=https://github.com/{#Repo}/releases
AppComments=ONE LIBRARY. EVERY GAME.
VersionInfoVersion={#AppVersion}
VersionInfoProductName={#AppName}
VersionInfoDescription={#AppName} Setup
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
UninstallDisplayName={#AppName}
UninstallDisplayIcon={app}\{#AppExe}
OutputDir={#OutDir}
OutputBaseFilename=Setup
SetupIconFile=..\assets\turbex.ico
WizardImageFile=..\assets\wizard.bmp
WizardSmallImageFile=..\assets\wizard_small.bmp
WizardStyle=modern
Compression=lzma2/max
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
; Program Files by default; the user may choose "only for me" (no admin) in the first dialog.
PrivilegesRequired=admin
PrivilegesRequiredOverridesAllowed=dialog commandline
ShowLanguageDialog=yes
LanguageDetectionMethod=uilanguage
; detect a running TURBEX (the app creates this mutex) and close it through Restart Manager
AppMutex=TURBEXRunningMutex
CloseApplications=yes
RestartApplications=no
ChangesAssociations=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "arabic"; MessagesFile: "compiler:Languages\Arabic.isl"

[CustomMessages]
english.DeleteUserData=Do you also want to delete your TURBEX library, play statistics and settings?%n%n(Your games are not affected.)
arabic.DeleteUserData=هل تريد أيضاً حذف مكتبة TURBEX وإحصائيات اللعب والإعدادات؟%n%n(ألعابك لن تتأثر.)
english.StartWithWindows=Start TURBEX with Windows
arabic.StartWithWindows=تشغيل TURBEX مع Windows

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "autostart"; Description: "{cm:StartWithWindows}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; remove files of the previous version so updates never mix old and new libraries
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"; AppUserModelID: "{#AppUserModelID}"; Comment: "ONE LIBRARY. EVERY GAME."
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; AppUserModelID: "{#AppUserModelID}"; Tasks: desktopicon

[Registry]
; language chosen in this installer -> used by TURBEX on its first start
Root: HKCU; Subkey: "Software\TURBEX"; ValueType: string; ValueName: "Language"; ValueData: "{language}"; Flags: uninsdeletekey
; lets Win+R / Start search open "turbex"
Root: HKA; Subkey: "Software\Microsoft\Windows\CurrentVersion\App Paths\{#AppExe}"; ValueType: string; ValueName: ""; ValueData: "{app}\{#AppExe}"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Microsoft\Windows\CurrentVersion\App Paths\{#AppExe}"; ValueType: string; ValueName: "Path"; ValueData: "{app}"
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "TURBEX"; ValueData: """{app}\{#AppExe}"" --minimized"; Tasks: autostart; Flags: uninsdeletevalue

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent
; silent update started from inside TURBEX: start the new version when done
Filename: "{app}\{#AppExe}"; Flags: nowait; Check: IsUpdate

[UninstallRun]
Filename: "{sys}\reg.exe"; Parameters: "delete HKCU\Software\Microsoft\Windows\CurrentVersion\Run /v TURBEX /f"; Flags: runhidden; RunOnceId: "RemoveAutostart"

[UninstallDelete]
Type: filesandordirs; Name: "{app}"

[Code]
function IsUpdate: Boolean;
begin
  Result := ExpandConstant('{param:UPDATE|0}') = '1';
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    DataDir := ExpandConstant('{userappdata}\TURBEX');
    if DirExists(DataDir) and (not UninstallSilent) then
      if MsgBox(CustomMessage('DeleteUserData'), mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
        DelTree(DataDir, True, True, True);
  end;
end;
