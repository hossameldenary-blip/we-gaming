; WE Gaming - installer for the standalone copy of the app.
; The program keeps its database in <install folder>\data, so it never shares
; anything with the other WE Gaming installs on the machine. The install folder keeps
; its historical "WE Gaming 4" name so existing shop databases never have to move.

#define AppName "WE Gaming"
#define AppVersion "2.5.5 beta"
#define AppPublisher "WE Gaming"
#define AppExeName "WE-Gaming-2.5.5-beta.exe"

[Setup]
AppId={{1C3F69F7-BE83-40C9-8310-962625A5C1A6}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={localappdata}\Programs\WE Gaming 4
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
DisableWelcomePage=no
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\installer
OutputBaseFilename=WE-Gaming-Setup-2.5.5-beta
SetupIconFile=..\WE-Gaming\_internal\hossgaming\assets\icons\we-gaming.ico
UninstallDisplayIcon={app}\{#AppExeName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
WizardImageFile=images\wizard-sidebar.png
WizardSmallImageFile=images\wizard-small.png
WizardImageStretch=yes
CloseApplications=yes

[Languages]
Name: "arabic"; MessagesFile: "compiler:Languages\Arabic.isl"

[Tasks]
Name: "desktopicon"; Description: "إنشاء اختصار على سطح المكتب"; GroupDescription: "اختصارات إضافية:"

[Files]
; the app itself — never a shop's database, backups, receipt logo or personal config
Source: "..\WE-Gaming\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: "*.db,*.db-wal,*.db-shm,*.bak,WE-Gaming.exe,WE-Gaming-sync*.exe,WE-Gaming-2.5.1.exe,WE-Gaming-2.5.2.exe,WE-Gaming-2.5.3-beta.exe,WE-Gaming-2.5.4-beta.exe,WE-Gaming-2.5.5-beta.exe,data\*,data\backups\*"
Source: "..\WE-Gaming\{#AppExeName}"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\database\sync_config.template.json"; DestDir: "{app}\data"; DestName: "sync_config.json"; Flags: onlyifdoesntexist uninsneveruninstall
; The app initializes a fresh database on first launch; ship only blank sync/cloud templates.
Source: "..\database\sync.json"; DestDir: "{app}\data"; Flags: onlyifdoesntexist uninsneveruninstall
Source: "..\database\cloud.json"; DestDir: "{app}\data"; Flags: onlyifdoesntexist uninsneveruninstall

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExeName}"; WorkingDir: "{app}"; IconFilename: "{app}\{#AppExeName}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; WorkingDir: "{app}"; IconFilename: "{app}\{#AppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExeName}"; Description: "تشغيل {#AppName}"; Flags: postinstall nowait skipifsilent
