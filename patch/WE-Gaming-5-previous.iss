#define AppName "WE Gaming 5"
#define AppVersion "1.0.0"
#define AppPublisher "WE Gaming"
#define AppExeName "WE-Gaming.exe"

[Setup]
AppId={{D36A7CB7-3E6A-4799-8D78-C3327E76550F}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={localappdata}\Programs\WE Gaming 5
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\release
OutputBaseFilename=WE-Gaming-5-Setup
SetupIconFile=..\app\WE-Gaming\_internal\hossgaming\assets\icons\we-gaming.ico
UninstallDisplayIcon={app}\{#AppExeName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Languages]
Name: "arabic"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "إنشاء اختصار على سطح المكتب"; GroupDescription: "اختصارات إضافية:"
Name: "shopdata"; Description: "نقل بيانات السنتر (الأجهزة / الجلسات / المبيعات / المستخدمين) إلى الجهاز ده"; GroupDescription: "البيانات:"

[Files]
Source: "..\app\WE-Gaming\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: "*.db,*.db-wal,*.db-shm"
Source: "..\database\hossgaming.db"; DestDir: "{localappdata}\HossGaming\data"; Flags: onlyifdoesntexist; Tasks: shopdata

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExeName}"; WorkingDir: "{app}"; IconFilename: "{app}\{#AppExeName}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; WorkingDir: "{app}"; IconFilename: "{app}\{#AppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExeName}"; Description: "تشغيل {#AppName}"; Flags: postinstall nowait skipifsilent
