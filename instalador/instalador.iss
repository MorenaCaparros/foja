; Instalador para la PC del estudio. Lo compila scripts\armar_instalador.py.
; Instala solo para la persona que lo ejecuta, sin permisos de administrador
; (únicamente los pide para habilitar el acceso desde otras computadoras).

#define Nombre "Estudio Jurídico"
; Tiene que coincidir con config/instalacion.py
#define Puerto "8350"
#define Regla "Estudio Juridico (acceso de la oficina)"

[Setup]
AppId={{7B0E6C1D-4F5A-4B8E-9C2A-1E6D3A9F5B27}
AppName={#Nombre}
AppVersion={#Version}
DefaultDirName={localappdata}\Programs\EstudioJuridico
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputBaseFilename=Instalar-EstudioJuridico-{#Version}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "escritorio"; Description: "Crear un acceso en el escritorio"
Name: "inicio"; Description: "Encender el sistema solo al entrar a Windows (en la computadora que guarda los datos)"
Name: "red"; Description: "Permitir que entren las otras computadoras de la oficina (pide permiso de administrador)"; Flags: unchecked

[InstallDelete]
; Al actualizar no tienen que quedar archivos de la versión anterior. Los datos están aparte.
Type: filesandordirs; Name: "{app}\app"
Type: filesandordirs; Name: "{app}\python"
Type: files; Name: "{userstartup}\{#Nombre} (encendido).lnk"

[Files]
Source: "{#Origen}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\{#Nombre}\{#Nombre}"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\app\manage.py"" abrir"; WorkingDir: "{app}"
Name: "{autoprograms}\{#Nombre}\Apagar el sistema"; Filename: "{app}\Apagar el sistema.cmd"; WorkingDir: "{app}"
Name: "{autoprograms}\{#Nombre}\Instrucciones"; Filename: "{app}\LEEME.txt"
Name: "{autodesktop}\{#Nombre}"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\app\manage.py"" abrir"; WorkingDir: "{app}"; Tasks: escritorio
Name: "{userstartup}\{#Nombre} (encendido)"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\app\manage.py"" servir"; WorkingDir: "{app}"; Tasks: inicio

[Run]
Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\app\manage.py"" abrir"; WorkingDir: "{app}"; Description: "Abrir el sistema ahora"; Flags: postinstall nowait skipifsilent

[UninstallDelete]
; Archivos que se crean al usar el programa. Los datos NO se tocan.
Type: filesandordirs; Name: "{app}\app"
Type: filesandordirs; Name: "{app}\python"
Type: files; Name: "{app}\regla-de-red.txt"

[Code]
function Sistema(Orden: String): Boolean;
var
  Codigo: Integer;
begin
  Result := Exec(ExpandConstant('{app}\python\python.exe'),
    '-B "' + ExpandConstant('{app}\app\manage.py') + '" ' + Orden,
    ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, Codigo) and (Codigo = 0);
end;

function Instalado: Boolean;
begin
  Result := FileExists(ExpandConstant('{app}\app\manage.py'))
    and FileExists(ExpandConstant('{app}\python\python.exe'));
end;

function Firewall(Argumentos: String): Boolean;
var
  Codigo: Integer;
begin
  Result := ShellExec('runas', ExpandConstant('{sys}\netsh.exe'),
    'advfirewall firewall ' + Argumentos, '', SW_HIDE, ewWaitUntilTerminated, Codigo)
    and (Codigo = 0);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if Instalado then
    if not Sistema('detener') then
      Result := 'No se pudo apagar el sistema. Reiniciá la computadora y volvé a instalar.';
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Red, Marca: String;
begin
  if CurStep <> ssPostInstall then
    exit;
  if WizardIsTaskSelected('red') then Red := 'si' else Red := 'no';
  WizardForm.StatusLabel.Caption := 'Preparando los datos...';
  if not Sistema('preparar_instalacion --red ' + Red) then
    SuppressibleMsgBox('El programa se copió, pero no se pudo preparar. El detalle está en '
      + ExpandConstant('{localappdata}\EstudioJuridico\registro'), mbError, MB_OK, IDOK);
  Marca := ExpandConstant('{app}\regla-de-red.txt');
  if (Red = 'si') and not FileExists(Marca) then
  begin
    { Solo redes marcadas como privadas y solo equipos de la misma red. }
    if Firewall('add rule name="{#Regla}" dir=in action=allow protocol=TCP localport={#Puerto} profile=private remoteip=localsubnet') then
      SaveStringToFile(Marca, 'Hay una regla de firewall: {#Regla}', False)
    else
      SuppressibleMsgBox('No se pudo habilitar el acceso desde otras computadoras. '
        + 'Volvé a ejecutar el instalador y aceptá el permiso de administrador.',
        mbError, MB_OK, IDOK);
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
  begin
    if Instalado then
      Sistema('detener');
    if FileExists(ExpandConstant('{app}\regla-de-red.txt')) then
      Firewall('delete rule name="{#Regla}"');
  end;
  if CurUninstallStep = usPostUninstall then
    SuppressibleMsgBox('Se quitó el programa. Los datos y los backups se conservan en '
      + ExpandConstant('{localappdata}\EstudioJuridico'), mbInformation, MB_OK, IDOK);
end;
