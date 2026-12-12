; WE Gaming - installer for the standalone copy of the app.
; The program keeps its database in <install folder>\data, so it never shares
; anything with the other WE Gaming installs on the machine. The install folder keeps
; its historical "WE Gaming 4" name so existing shop databases never have to move.
;
; Build the normal installer:  ISCC.exe packaging\WE-Gaming-4.iss
; Build the sandbox installer used only for local verification (separate AppId and
; install folder, so the shop install and its data are never touched):
;   ISCC.exe /DSANDBOX packaging\WE-Gaming-4.iss

#define AppName "WE Gaming"
#define AppVersion "2.6.6"
#define AppPublisher "WE Gaming"
#define AppExeName "WE-Gaming-2.6.6.exe"
#define BuildNo "2.6.6.1211"

#ifdef SANDBOX
  #define AppId "{{7B5D2C1E-6F3A-4E9B-9C2D-3A1F5E7D8B60}"
  #define UninstallKey "{7B5D2C1E-6F3A-4E9B-9C2D-3A1F5E7D8B60}_is1"
  #define DefaultDir "D:\WeGaming 4\_sandbox-install"
  #define OutputBase "WE-Gaming-Setup-SANDBOX"
#else
  #define AppId "{{1C3F69F7-BE83-40C9-8310-962625A5C1A6}"
  #define UninstallKey "{1C3F69F7-BE83-40C9-8310-962625A5C1A6}_is1"
  #define DefaultDir "{localappdata}\Programs\WE Gaming 4"
  #define OutputBase "WE-Gaming-Setup-2.6.6"
#endif

[Setup]
AppId={#AppId}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={#DefaultDir}
DefaultGroupName={#AppName}
DisableWelcomePage=yes
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=no
PrivilegesRequired=lowest
; An update always lands in the folder chosen the first time, so the shop
; database in <install folder>\data is never moved or re-created.
UsePreviousAppDir=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\installer
OutputBaseFilename={#OutputBase}
SetupIconFile=..\WE-Gaming\_internal\hossgaming\assets\icons\we-gaming.ico
UninstallDisplayIcon={app}\{#AppExeName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern dark
WizardSizePercent=130
WizardBackColor=#1E1E1E
WizardImageFile=images\wizard-sidebar.bmp
WizardSmallImageFile=images\wizard-small.bmp
WizardImageStretch=yes
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Components]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; Flags: checkablealone

[Files]
; the app itself — never a shop's database, backups, receipt logo or personal config
Source: "..\WE-Gaming\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: "*.db,*.db-wal,*.db-shm,*.bak,*.log,*.old,WE-Gaming.exe,WE-Gaming-*.exe,data\*,data\backups\*"
Source: "..\WE-Gaming\{#AppExeName}"; DestDir: "{app}"; Flags: ignoreversion
; The cloud connection settings live outside the program, in the program's data folder.
Source: "..\database\sync_config.template.json"; DestDir: "{app}\data"; DestName: "sync_config.json"; Flags: onlyifdoesntexist uninsneveruninstall
; The app initializes a fresh database on first launch; ship only blank sync/cloud templates.
Source: "..\database\sync.json"; DestDir: "{app}\data"; Flags: onlyifdoesntexist uninsneveruninstall
Source: "..\database\cloud.json"; DestDir: "{app}\data"; Flags: onlyifdoesntexist uninsneveruninstall
; app logo shown on the first installer screen
Source: "images\wizard-small.bmp"; Flags: dontcopy noencryption

[InstallDelete]
; An update replaces the old build, so two program versions never sit side by side.
Type: files; Name: "{app}\WE-Gaming-*.exe"

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExeName}"; WorkingDir: "{app}"; IconFilename: "{app}\{#AppExeName}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; WorkingDir: "{app}"; IconFilename: "{app}\{#AppExeName}"; Components: desktopicon

[Run]
; Interactive install: the usual "Launch WE Gaming" checkbox on the last page.
Filename: "{app}\{#AppExeName}"; Description: "Launch {#AppName}"; WorkingDir: "{app}"; Flags: postinstall nowait skipifsilent; Check: AppExeExists
; Silent update from inside the program: always reopen the app after installing.
Filename: "{app}\{#AppExeName}"; Description: "Launch {#AppName}"; WorkingDir: "{app}"; Flags: postinstall nowait; Check: SilentInstall

[Code]
const
  Accent = $00ED802F;       { #2F80ED }
  CardIdle = $00202020;     { #202020 }
  CardActive = $004A3A20;   { #203A4A }
  SideBg = $00161616;       { #161616 }
  TextMain = $00F5F5F5;     { #F5F5F5 }
  TextDim = $00A0A0A0;      { #A0A0A0 }

var
  IntroPage: TWizardPage;
  SidePanel, SideLine: TPanel;
  StepDots: array[0..3] of TNewStaticText;
  StepLabels: array[0..3] of TNewStaticText;
  LogoImage: TBitmapImage;
  TitleLabel, BuildLabel: TNewStaticText;
  CardPanels: array[0..2] of TPanel;
  CardChecks: array[0..2] of TNewStaticText;
  CardAccents: array[0..2] of TPanel;
  CardTitles: array[0..2] of TNewStaticText;
  CardDescs: array[0..2] of TNewStaticText;
  SelectedChoice: Integer;
  ComponentsRequested: Boolean;
  InstalledBefore: Boolean;
  OnIntroPage: Boolean;

function IsAppInstalled: Boolean;
var
  AppPath: String;
begin
  { The app constant is not available yet during InitializeWizard, so probe the
    uninstall registry key instead. }
  Result := RegQueryStringValue(HKCU,
      'Software\Microsoft\Windows\CurrentVersion\Uninstall\{#UninstallKey}',
      'Inno Setup: App Path', AppPath)
    or RegQueryStringValue(HKCU,
      'Software\Microsoft\Windows\CurrentVersion\Uninstall\{#UninstallKey}',
      'InstallLocation', AppPath);
end;

{ Never ask Setup to launch a file that is not on disk: on broken/partial
  installs this used to surface as "Could not call proc." instead of a clear
  error. The path is always expanded here, so the app constant can never leak
  into a [Run] command line. }
function AppExeExists: Boolean;
begin
  Result := FileExists(ExpandConstant('{app}\{#AppExeName}'));
end;

function SilentInstall: Boolean;
begin
  Result := WizardSilent and AppExeExists;
end;

procedure SelectChoice(Index: Integer);
var
  I: Integer;
begin
  SelectedChoice := Index;
  for I := 0 to 2 do
  begin
    if CardPanels[I] <> nil then
    begin
      if I = Index then
      begin
        CardPanels[I].Color := CardActive;
        CardPanels[I].Repaint;
        CardAccents[I].Visible := True;
        CardTitles[I].Font.Color := Accent;
        CardChecks[I].Caption := '◉';
        CardChecks[I].Font.Color := Accent;
      end
      else
      begin
        CardPanels[I].Color := CardIdle;
        CardPanels[I].Repaint;
        CardAccents[I].Visible := False;
        CardTitles[I].Font.Color := TextMain;
        CardChecks[I].Caption := '○';
        CardChecks[I].Font.Color := TextDim;
      end;
    end;
  end;
end;

procedure CardClick(Sender: TObject);
begin
  if Sender = CardPanels[0] then
    SelectChoice(0)
  else if Sender = CardPanels[1] then
    SelectChoice(1)
  else if Sender = CardPanels[2] then
    SelectChoice(2);
end;

procedure DoUninstall;
var
  Uninstaller, Args: String;
  ErrorCode, QuoteEnd: Integer;
begin
  if not RegQueryStringValue(HKCU,
      'Software\Microsoft\Windows\CurrentVersion\Uninstall\{#UninstallKey}',
      'UninstallString', Uninstaller) then
    Uninstaller := ExpandConstant('{app}\unins000.exe');

  { UninstallString is normally quoted; split the executable from any args so
    ShellExec gets a real, fully expanded file path. }
  Args := '';
  if (Length(Uninstaller) > 0) and (Uninstaller[1] = '"') then
  begin
    QuoteEnd := Pos('"', Copy(Uninstaller, 2, Length(Uninstaller) - 1));
    if QuoteEnd > 0 then
    begin
      Args := Trim(Copy(Uninstaller, QuoteEnd + 2, Length(Uninstaller)));
      Uninstaller := Copy(Uninstaller, 2, QuoteEnd - 1);
    end;
  end
  else
  begin
    QuoteEnd := Pos(' ', Uninstaller);
    if QuoteEnd > 0 then
    begin
      Args := Trim(Copy(Uninstaller, QuoteEnd + 1, Length(Uninstaller)));
      Uninstaller := Copy(Uninstaller, 1, QuoteEnd - 1);
    end;
  end;

  if not FileExists(Uninstaller) then
  begin
    MsgBox('The uninstaller could not be found. Please uninstall WE Gaming from Settings > Apps.',
      mbError, MB_OK);
    Exit;
  end;
  if ShellExec('', Uninstaller, Args, '', SW_SHOW, ewNoWait, ErrorCode) then
    WizardForm.Close
  else
    MsgBox('Could not start the uninstaller.', mbError, MB_OK);
end;

procedure IntroKeyDown(Sender: TObject; var Key: Word; Shift: TShiftState);
begin
  if not OnIntroPage then
    Exit;
  if Key = Ord('1') then
    SelectChoice(0)
  else if Key = Ord('2') then
    SelectChoice(1)
  else if (Key = Ord('3')) and InstalledBefore then
    SelectChoice(2);
end;

procedure MakeCard(Index, Top, Height: Integer; const TitleText, DescText: String);
var
  Panel: TPanel;
begin
  Panel := TPanel.Create(IntroPage);
  Panel.Parent := IntroPage.Surface;
  Panel.Left := ScaleX(178);
  Panel.Top := Top;
  Panel.Width := IntroPage.SurfaceWidth - Panel.Left - ScaleX(12);
  Panel.Height := Height;
  Panel.BevelOuter := bvNone;
  Panel.BevelKind := bkNone;
  Panel.ParentBackground := False;
  Panel.Color := CardIdle;
  Panel.OnClick := @CardClick;
  CardPanels[Index] := Panel;

  CardAccents[Index] := TPanel.Create(IntroPage);
  CardAccents[Index].Parent := Panel;
  CardAccents[Index].Left := 0;
  CardAccents[Index].Top := 0;
  CardAccents[Index].Width := ScaleX(3);
  CardAccents[Index].Height := Height;
  CardAccents[Index].BevelOuter := bvNone;
  CardAccents[Index].ParentBackground := False;
  CardAccents[Index].Color := Accent;
  CardAccents[Index].Visible := False;

  CardTitles[Index] := TNewStaticText.Create(IntroPage);
  with CardTitles[Index] do
  begin
    Parent := Panel;
    Left := ScaleX(14);
    Top := ScaleY(8);
    AutoSize := False;
    Width := Panel.Width - ScaleX(60);
    Height := ScaleY(18);
    Caption := TitleText;
    StyleElements := StyleElements - [seFont];
    Font.Size := 10;
    Font.Style := [fsBold];
    Font.Color := TextMain;
    OnClick := @CardClick;
  end;

  CardDescs[Index] := TNewStaticText.Create(IntroPage);
  with CardDescs[Index] do
  begin
    Parent := Panel;
    Left := ScaleX(14);
    Top := ScaleY(28);
    AutoSize := False;
    Width := Panel.Width - ScaleX(24);
    Height := Panel.Height - ScaleY(32);
    Caption := DescText;
    WordWrap := True;
    StyleElements := StyleElements - [seFont];
    Font.Size := 9;
    Font.Color := TextDim;
    OnClick := @CardClick;
  end;

  CardChecks[Index] := TNewStaticText.Create(IntroPage);
  with CardChecks[Index] do
  begin
    Parent := Panel;
    Left := Panel.Width - ScaleX(36);
    Top := ScaleY(8);
    AutoSize := True;
    Caption := '○';
    StyleElements := StyleElements - [seFont];
    Font.Size := 12;
    Font.Color := TextDim;
    OnClick := @CardClick;
  end;
end;

procedure CreateIntroPage;
var
  I, CardTop, CardHeight, Gap: Integer;
begin
  IntroPage := CreateCustomPage(wpWelcome, '', '');
  OnIntroPage := False;

  { left step rail }
  SidePanel := TPanel.Create(IntroPage);
  SidePanel.Parent := IntroPage.Surface;
  SidePanel.Left := 0;
  SidePanel.Top := 0;
  SidePanel.Width := ScaleX(160);
  SidePanel.Height := IntroPage.SurfaceHeight;
  SidePanel.BevelOuter := bvNone;
  SidePanel.ParentBackground := False;
  SidePanel.Color := SideBg;

  SideLine := TPanel.Create(IntroPage);
  SideLine.Parent := IntroPage.Surface;
  SideLine.Left := ScaleX(160);
  SideLine.Top := 0;
  SideLine.Width := ScaleX(1);
  SideLine.Height := IntroPage.SurfaceHeight;
  SideLine.BevelOuter := bvNone;
  SideLine.ParentBackground := False;
  SideLine.Color := $00303030;

  for I := 0 to 3 do
  begin
    StepDots[I] := TNewStaticText.Create(IntroPage);
    StepDots[I].Parent := IntroPage.Surface;
    StepDots[I].Left := ScaleX(18);
    StepDots[I].Top := ScaleY(21 + I * 46);
    StepDots[I].AutoSize := True;
    StepDots[I].Caption := '●';
    StepDots[I].StyleElements := StepDots[I].StyleElements - [seFont];
    StepDots[I].Font.Size := 9;
    StepDots[I].Font.Color := $00505050;

    StepLabels[I] := TNewStaticText.Create(IntroPage);
    StepLabels[I].Parent := IntroPage.Surface;
    StepLabels[I].Left := ScaleX(36);
    StepLabels[I].Top := ScaleY(21 + I * 46);
    StepLabels[I].AutoSize := True;
    StepLabels[I].StyleElements := StepLabels[I].StyleElements - [seFont];
    StepLabels[I].Font.Size := 10;
    StepLabels[I].Font.Color := TextDim;
  end;
  StepLabels[0].Caption := 'Introduction';
  StepLabels[1].Caption := 'Installation Type';
  StepLabels[2].Caption := 'Installation';
  StepLabels[3].Caption := 'Summary';
  { this screen shows the intro; the current step is the installation type choice }
  StepLabels[0].Font.Color := $00808080;
  StepDots[1].Font.Color := Accent;
  StepLabels[1].Font.Color := Accent;
  StepLabels[1].Font.Style := [fsBold];

  { logo, title, build }
  ExtractTemporaryFile('wizard-small.bmp');
  LogoImage := TBitmapImage.Create(IntroPage);
  LogoImage.Parent := IntroPage.Surface;
  LogoImage.Left := ScaleX(178);
  LogoImage.Top := ScaleY(2);
  LogoImage.Width := ScaleX(46);
  LogoImage.Height := ScaleX(46);
  LogoImage.Stretch := True;
  LogoImage.BackColor := clNone;
  LogoImage.Bitmap.LoadFromFile(ExpandConstant('{tmp}\wizard-small.bmp'));

  TitleLabel := TNewStaticText.Create(IntroPage);
  with TitleLabel do
  begin
    Parent := IntroPage.Surface;
    Left := ScaleX(236);
    Top := ScaleY(4);
    AutoSize := True;
    Caption := 'Install WE Gaming';
    StyleElements := StyleElements - [seFont];
    Font.Size := 17;
    Font.Style := [fsBold];
    Font.Color := TextMain;
  end;

  BuildLabel := TNewStaticText.Create(IntroPage);
  with BuildLabel do
  begin
    Parent := IntroPage.Surface;
    Left := ScaleX(238);
    Top := ScaleY(34);
    AutoSize := True;
    Caption := 'Build {#BuildNo}';
    StyleElements := StyleElements - [seFont];
    Font.Size := 9;
    Font.Color := TextDim;
  end;

  InstalledBefore := IsAppInstalled;
  CardTop := ScaleY(62);
  CardHeight := ScaleY(54);
  Gap := ScaleY(6);

  if InstalledBefore then
  begin
    MakeCard(0, CardTop, CardHeight, 'Update to the new version',
      'Your settings and shop data stay exactly as they are.');
    MakeCard(1, CardTop + CardHeight + Gap, CardHeight, 'Change installed components',
      'Choose shortcuts and optional components.');
    MakeCard(2, CardTop + 2 * (CardHeight + Gap), CardHeight, 'Uninstall',
      'Remove the program from this PC. The shop database is kept.');
  end
  else
  begin
    MakeCard(0, CardTop, CardHeight, 'Install WE Gaming',
      'Fresh installation. No data is copied from any other PC.');
    MakeCard(1, CardTop + CardHeight + Gap, CardHeight, 'Choose components',
      'Choose shortcuts and optional components.');
  end;

  SelectChoice(0);
end;

procedure InitializeWizard;
begin
  ComponentsRequested := False;
  if WizardSilent then
    Exit;
  CreateIntroPage;
  WizardForm.KeyPreview := True;
  WizardForm.OnKeyDown := @IntroKeyDown;
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  if WizardSilent then
    Exit;
  OnIntroPage := (CurPageID = IntroPage.ID);
  if OnIntroPage then
  begin
    WizardForm.BackButton.Visible := False;
    WizardForm.PageNameLabel.Visible := False;
    WizardForm.PageDescriptionLabel.Visible := False;
    WizardForm.WizardSmallBitmapImage.Visible := False;
  end
  else
  begin
    WizardForm.BackButton.Visible := True;
    WizardForm.PageNameLabel.Visible := True;
    WizardForm.PageDescriptionLabel.Visible := True;
    WizardForm.WizardSmallBitmapImage.Visible := True;
  end;
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := False;
  if PageID = wpSelectComponents then
    Result := not ComponentsRequested;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if (not WizardSilent) and (CurPageID = IntroPage.ID) then
  begin
    if SelectedChoice = 2 then
    begin
      Result := False;
      if MsgBox('Uninstall WE Gaming and remove the program files from this PC?'#13#10 +
                'The shop database and its backups are kept.',
                mbConfirmation, MB_YESNO) = IDYES then
        DoUninstall;
      Exit;
    end;
    ComponentsRequested := (SelectedChoice = 1);
  end;
end;
