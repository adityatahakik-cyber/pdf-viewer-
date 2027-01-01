; Windows installer for PDF_Viewer, built with Inno Setup 6 (free).
; The GitHub Actions workflow compiles this automatically after PyInstaller
; has produced dist\PDF_Viewer.exe. To build it by hand instead: install Inno
; Setup, then run  iscc installer.iss  from this folder.
#define AppName "PDF_Viewer"
#define AppVersion "1.0.0"
#define AppPublisher "MECH"
#define AppExe "PDF_Viewer.exe"

[Setup]
AppId={{6C2B1E5A-6A43-4C7E-9C6B-2F1D3E0A9B11}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
VersionInfoVersion={#AppVersion}
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
OutputDir=dist
OutputBaseFilename=PDF_Viewer_Setup
SetupIconFile=resources\app.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
Compression=lzma2/max
SolidCompression=yes
ChangesAssociations=yes
; Installs for everyone by default; the user can choose "just me" instead,
; which needs no administrator password.
PrivilegesRequired=admin
PrivilegesRequiredOverridesAllowed=dialog
WizardStyle=modern
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a shortcut on the desktop"; GroupDescription: "Shortcuts:"
Name: "assoc"; Description: "Add {#AppName} to the ""Open with"" list for PDF files"; GroupDescription: "File types:"

[Files]
; A folder build: the exe plus its _internal folder. Installing the whole
; tree is what lets the app start without unpacking itself each time.
Source: "dist\PDF_Viewer\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "README.txt"; DestDir: "{app}"; Flags: ignoreversion isreadme

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{group}\Uninstall {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Registry]
; Register the program so Windows offers it under "Open with", without
; stealing the .pdf association from whatever the user already uses.
Root: HKA; Subkey: "Software\Classes\PDF_Viewer.Document"; ValueType: string; ValueData: "PDF Document"; Flags: uninsdeletekey; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\PDF_Viewer.Document\DefaultIcon"; ValueType: string; ValueData: "{app}\{#AppExe},0"; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\PDF_Viewer.Document\shell\open\command"; ValueType: string; ValueData: """{app}\{#AppExe}"" ""%1"""; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\.pdf\OpenWithProgids"; ValueType: string; ValueName: "PDF_Viewer.Document"; ValueData: ""; Flags: uninsdeletevalue; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\Applications\{#AppExe}\shell\open\command"; ValueType: string; ValueData: """{app}\{#AppExe}"" ""%1"""; Flags: uninsdeletekey; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\Applications\{#AppExe}\SupportedTypes"; ValueType: string; ValueName: ".pdf"; ValueData: ""; Tasks: assoc

[Run]
Filename: "{app}\{#AppExe}"; Description: "Start {#AppName} now"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; The settings folder is left alone on purpose, so reinstalling keeps your
; preferences, signatures and bookmarks.
Type: dirifempty; Name: "{app}"
