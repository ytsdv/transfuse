; Transfuse unsigned per-user Windows x64 installer (Inno Setup 6).
; Build via scripts/build-windows-installer.ps1, which sets the three env vars below.

#define AppVersion GetEnv("TRANSFUSE_INSTALLER_VERSION")
#define SourceDir GetEnv("TRANSFUSE_INSTALLER_SOURCE")
#define OutputDir GetEnv("TRANSFUSE_INSTALLER_OUTPUT")

[Setup]
AppId={{6D1F7F2A-9C4B-4E7B-8A3D-5E2C1B0A9F41}
AppName=Transfuse
AppVersion={#AppVersion}
AppVerName=Transfuse {#AppVersion}
AppPublisher=transfuse
AppPublisherURL=https://github.com/ytsdv/transfuse
AppSupportURL=https://github.com/ytsdv/transfuse
AppUpdatesURL=https://github.com/ytsdv/transfuse
DefaultDirName={localappdata}\transfuse\bin
DefaultGroupName=Transfuse
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#OutputDir}
OutputBaseFilename=transfuse-{#AppVersion}-windows-x64-setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayName=Transfuse
UninstallDisplayIcon={app}\transfuse-gui.exe
ChangesEnvironment=yes
CloseApplications=yes
SetupLogging=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Files]
Source: "{#SourceDir}\transfuse.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#SourceDir}\transfuse-gui.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#SourceDir}\vcruntime140.dll"; DestDir: "{app}"; Flags: ignoreversion skipifsourcedoesntexist
Source: "{#SourceDir}\LICENSE"; DestDir: "{app}"; Flags: ignoreversion skipifsourcedoesntexist
Source: "{#SourceDir}\licenses\*"; DestDir: "{app}\licenses"; Flags: ignoreversion

[Icons]
Name: "{userprograms}\Transfuse"; Filename: "{app}\transfuse-gui.exe"; WorkingDir: "{app}"; IconFilename: "{app}\transfuse-gui.exe"; IconIndex: 0; Comment: "Cross-machine sync for AI coding agent skills and AGENTS.md"

[Registry]
Root: HKCU; Subkey: "Environment"; ValueType: expandsz; ValueName: "Path"; ValueData: "{code:GetPathWithApp}"; Check: NeedsAddPath('{app}')

[Run]
Filename: "{app}\transfuse.exe"; Parameters: "daemon install"; Flags: runhidden waituntilterminated ignoreerrors
Filename: "{app}\transfuse-gui.exe"; Description: "{cm:LaunchProgram,Transfuse}"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{app}\transfuse.exe"; Parameters: "daemon uninstall"; Flags: runhidden waituntilterminated ignoreerrors; RunOnceId: "TransfuseDaemonUninstall"
Filename: "{app}\transfuse.exe"; Parameters: "daemon stop"; Flags: runhidden waituntilterminated ignoreerrors; RunOnceId: "TransfuseDaemonStopUninstall"

[Code]
const
  EnvironmentKey = 'Environment';

function NormalizePath(const Path: string): string;
begin
  Result := Trim(Path);
  while (Length(Result) > 1) and (Result[Length(Result)] = '\') do
    Delete(Result, Length(Result), 1);
end;

function GetPathWithApp(Param: string): string;
var
  OrigPath: string;
begin
  if RegQueryStringValue(HKCU, EnvironmentKey, 'Path', OrigPath) and (Trim(OrigPath) <> '') then
    Result := OrigPath + ';' + ExpandConstant('{app}')
  else
    Result := ExpandConstant('{app}');
end;

function NeedsAddPath(const Path: string): Boolean;
var
  OrigPath: string;
  Parts: TStringList;
  I: Integer;
  Target: string;
begin
  Result := True;
  Target := NormalizePath(ExpandConstant(Path));
  if not RegQueryStringValue(HKCU, EnvironmentKey, 'Path', OrigPath) then
    Exit;
  Parts := TStringList.Create;
  try
    Parts.Delimiter := ';';
    Parts.StrictDelimiter := True;
    Parts.DelimitedText := OrigPath;
    for I := 0 to Parts.Count - 1 do
    begin
      if (Trim(Parts[I]) <> '') and (CompareText(NormalizePath(Parts[I]), Target) = 0) then
      begin
        Result := False;
        Exit;
      end;
    end;
  finally
    Parts.Free;
  end;
end;

procedure RemoveFromUserPath(const Path: string);
var
  OrigPath: string;
  NewPath: string;
  Parts: TStringList;
  I: Integer;
  Target: string;
begin
  Target := NormalizePath(ExpandConstant(Path));
  if not RegQueryStringValue(HKCU, EnvironmentKey, 'Path', OrigPath) then
    Exit;
  Parts := TStringList.Create;
  try
    Parts.Delimiter := ';';
    Parts.StrictDelimiter := True;
    Parts.DelimitedText := OrigPath;
    for I := 0 to Parts.Count - 1 do
    begin
      if (Trim(Parts[I]) <> '') and (CompareText(NormalizePath(Parts[I]), Target) <> 0) then
      begin
        if NewPath <> '' then
          NewPath := NewPath + ';';
        NewPath := NewPath + Trim(Parts[I]);
      end;
    end;
  finally
    Parts.Free;
  end;
  if NewPath = '' then
    RegDeleteValue(HKCU, EnvironmentKey, 'Path')
  else
    RegWriteExpandStringValue(HKCU, EnvironmentKey, 'Path', NewPath);
end;

procedure StopTransfuseDaemon();
var
  CliExe: string;
  ResultCode: Integer;
begin
  CliExe := ExpandConstant('{app}\transfuse.exe');
  if FileExists(CliExe) then
  begin
    Exec(CliExe, 'daemon stop', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
    Sleep(300);
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  StopTransfuseDaemon();
  Result := '';
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
  begin
    StopTransfuseDaemon();
    RemoveFromUserPath(ExpandConstant('{app}'));
  end;
end;
