#ifndef AppVersion
  #define AppVersion "0.12.0"
#endif

[Setup]
AppId={{9A6E5B5D-2E91-4D42-9B9A-0C4C9A8B1F72}
AppName=VS Code MCP Bridge
AppVersion={#AppVersion}
AppPublisher=F0xyN0xy
AppPublisherURL=https://github.com/F0xyN0xy/VSCode-MCP-Bridge
AppSupportURL=https://github.com/F0xyN0xy/VSCode-MCP-Bridge/issues
AppUpdatesURL=https://github.com/F0xyN0xy/VSCode-MCP-Bridge/releases/latest
DefaultDirName={localappdata}\Programs\VSCodeMCPBridge
DefaultGroupName=VS Code MCP Bridge
DisableProgramGroupPage=yes
UninstallDisplayIcon={app}\app\VSCodeMCPBridge.exe
LicenseFile=..\LICENSE
SetupIconFile=..\assets\app.ico
OutputDir=..\dist\installer
OutputBaseFilename=VSCodeMCPBridge-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible or arm64
ArchitecturesInstallIn64BitMode=x64compatible or arm64
CloseApplications=yes
RestartApplications=no
SetupLogging=yes
Uninstallable=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: unchecked

[Files]
Source: "bootstrap.ps1"; DestDir: "{tmp}"; Flags: dontcopy
#ifdef LocalPackage
Source: "..\dist\installer\VSCodeMCPBridge-local.zip"; DestDir: "{tmp}"; Flags: dontcopy
Source: "..\dist\installer\VSCodeMCPBridge-local.zip.sha256"; DestDir: "{tmp}"; Flags: dontcopy
#endif

[Icons]
Name: "{autoprograms}\VS Code MCP Bridge"; Filename: "{app}\app\VSCodeMCPBridge.exe"; WorkingDir: "{app}\app"
Name: "{autodesktop}\VS Code MCP Bridge"; Filename: "{app}\app\VSCodeMCPBridge.exe"; WorkingDir: "{app}\app"; Tasks: desktopicon

[Run]
Filename: "{app}\app\VSCodeMCPBridge.exe"; Description: "Launch VS Code MCP Bridge"; WorkingDir: "{app}\app"; Flags: postinstall nowait skipifsilent

[UninstallRun]
Filename: "{sys}\reg.exe"; Parameters: "delete ""HKCU\Software\Microsoft\Windows\CurrentVersion\Run"" /v VSCodeMCPBridge /f"; Flags: runhidden; RunOnceId: "RemoveVSCodeMCPBridgeStartup"

[UninstallDelete]
Type: filesandordirs; Name: "{app}\app"

[Code]
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
  ScriptPath: String;
  Parameters: String;
begin
  Result := '';
  ExtractTemporaryFile('bootstrap.ps1');
  ScriptPath := ExpandConstant('{tmp}\bootstrap.ps1');
  Parameters :=
    '-NoProfile -NonInteractive -ExecutionPolicy Bypass -File ' + AddQuotes(ScriptPath) +
    ' -InstallDirectory ' + AddQuotes(ExpandConstant('{app}\app'));
#ifdef LocalPackage
  ExtractTemporaryFile('VSCodeMCPBridge-local.zip');
  ExtractTemporaryFile('VSCodeMCPBridge-local.zip.sha256');
  Parameters := Parameters +
    ' -PackagePath ' + AddQuotes(ExpandConstant('{tmp}\VSCodeMCPBridge-local.zip')) +
    ' -PackageChecksumPath ' + AddQuotes(ExpandConstant('{tmp}\VSCodeMCPBridge-local.zip.sha256')) +
    ' -PackageArchitecture {#LocalPackageArchitecture}';
#endif

  if not Exec(
    ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
    Parameters, '', SW_HIDE, ewWaitUntilTerminated, ResultCode) then
  begin
    Result := 'Could not start Windows PowerShell to install the matching package.';
    exit;
  end;

  if ResultCode <> 0 then
    Result := 'The download or installation failed. Review %TEMP%\VSCodeMCPBridge-install-error.log and %TEMP%\VSCodeMCPBridge-install.log, then try again.';
end;
