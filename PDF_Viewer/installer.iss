; Optional Windows installer. Install Inno Setup 6 (free), build the exe first
; with build_exe.bat, then open this file in Inno Setup and press Compile.
#define AppName "PDF_Viewer"
#define AppVersion "1.0"
#define AppExe "PDF_Viewer.exe"

[Setup]
AppId={{6C2B1E5A-6A43-4C7E-9C6B-2F1D3E0A9B11}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=MECH
DefaultDirName={autopf}\PDF_Viewer
DefaultGroupName={#AppName}
OutputBaseFilename=PDF_Viewer_Setup
SetupIconFile=resources\app.ico
UninstallDisplayIcon={app}\{#AppExe}
Compression=lzma2
SolidCompression=yes
ChangesAssociations=yes
PrivilegesRequiredOverridesAllowed=dialog
WizardStyle=classic

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"
Name: "assoc"; Description: "Open PDF files with {#AppName}"; GroupDescription: "File types:"

[Files]
Source: "dist\PDF_Viewer\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Registry]
Root: HKA; Subkey: "Software\Classes\PDF_Viewer.Document"; ValueType: string; ValueData: "PDF Document"; Flags: uninsdeletekey; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\PDF_Viewer.Document\DefaultIcon"; ValueType: string; ValueData: "{app}\{#AppExe},0"; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\PDF_Viewer.Document\shell\open\command"; ValueType: string; ValueData: """{app}\{#AppExe}"" ""%1"""; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\.pdf\OpenWithProgids"; ValueType: string; ValueName: "PDF_Viewer.Document"; ValueData: ""; Flags: uninsdeletevalue; Tasks: assoc

[Run]
Filename: "{app}\{#AppExe}"; Description: "Start {#AppName}"; Flags: nowait postinstall skipifsilent
