; Instalador único de Windows x64 para Don-Key Hub + DonKeyUpdaterService (Inno Setup 6).
; Solicita permisos de administrador UNA sola vez para instalar la app y registrar el servicio.
; Después, los usuarios estándar instalan y actualizan plugins desde Don-Key Hub sin clave.

#ifndef AppVersion
  #define AppVersion "1.0.7"
#endif
#ifndef AppDir
  #define AppDir "..\publish\app"
#endif
#ifndef ServiceDir
  #define ServiceDir "..\publish\service"
#endif
#ifndef OutputDir
  #define OutputDir "..\dist"
#endif

[Setup]
AppId={{8E3C11A2-7B4F-4E2A-9D1C-44A2B1C39900}
AppName=Don-Key Hub
AppVersion={#AppVersion}
AppVerName=Don-Key Hub {#AppVersion}
AppPublisher=Don-Key Audio (Manuel Camargo)
AppPublisherURL=https://github.com/manueljcamargop/Don-Key-Hub
DefaultDirName={commonpf64}\Don-Key\Don-Key Hub
DefaultGroupName=Don-Key Audio
DisableDirPage=yes
DirExistsWarning=no
UsePreviousAppDir=no
DisableProgramGroupPage=yes
DisableReadyPage=no
LicenseFile=..\LICENSE
SetupIconFile=..\src\DonKeyHub.App\Assets\app.ico
OutputDir={#OutputDir}
OutputBaseFilename=Don-Key Hub {#AppVersion} (Windows x64) Instalador
Compression=lzma2
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=admin
WizardStyle=modern
UninstallDisplayName=Don-Key Hub {#AppVersion}
UninstallDisplayIcon={app}\Don-Key Hub.exe
UninstallFilesDir={commonpf64}\Don-Key\Don-Key Hub
VersionInfoCompany=Don-Key Audio
VersionInfoDescription=Instalador de Don-Key Hub y DonKeyUpdaterService
VersionInfoProductName=Don-Key Hub
VersionInfoProductVersion={#AppVersion}

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "{#AppDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#ServiceDir}\*"; DestDir: "{app}\service"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Don-Key Audio\Don-Key Hub"; Filename: "{app}\Don-Key Hub.exe"
Name: "{autodesktop}\Don-Key Hub"; Filename: "{app}\Don-Key Hub.exe"; Tasks: desktopicon

[Run]
Filename: "{sys}\sc.exe"; Parameters: "create DonKeyUpdaterService binPath= ""{app}\service\DonKeyUpdaterService.exe"" start= auto DisplayName= ""Don-Key Updater Service"""; Flags: runhidden waituntilterminated
Filename: "{sys}\sc.exe"; Parameters: "description DonKeyUpdaterService ""Instala y actualiza plugins VST3 de Don-Key Audio verificando firma/hash SHA-256 desde GitHub."""; Flags: runhidden waituntilterminated
Filename: "{sys}\sc.exe"; Parameters: "start DonKeyUpdaterService"; Flags: runhidden waituntilterminated
Filename: "{app}\Don-Key Hub.exe"; Description: "Abrir Don-Key Hub"; Flags: nowait postinstall skipifsilent runasoriginaluser

[UninstallRun]
Filename: "{sys}\sc.exe"; Parameters: "stop DonKeyUpdaterService"; Flags: runhidden waituntilterminated; RunOnceId: "StopDonKeyService"
Filename: "{sys}\sc.exe"; Parameters: "delete DonKeyUpdaterService"; Flags: runhidden waituntilterminated; RunOnceId: "DeleteDonKeyService"

[Code]
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
begin
  Result := '';
  Exec(ExpandConstant('{sys}\sc.exe'), 'stop DonKeyUpdaterService', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Exec(ExpandConstant('{sys}\sc.exe'), 'delete DonKeyUpdaterService', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
end;
