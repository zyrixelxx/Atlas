#define Version Trim(FileRead(FileOpen("..\VERSION")))

[Setup]
AppId=LocalAssistant.Desktop
AppName=Atlas
AppVersion={#Version}
DefaultDirName={localappdata}\Programs\LocalAssistant
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
OutputDir=..\dist
OutputBaseFilename=Atlas-{#Version}-Setup
Compression=zip/5
SolidCompression=no
WizardStyle=modern
AllowNoIcons=yes
DisableProgramGroupPage=no
DefaultGroupName=Atlas
UninstallDisplayIcon={app}\runtime\pythonw.exe
[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "ru"; MessagesFile: "compiler:Languages\Russian.isl"
[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; Flags: unchecked
[Files]
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\docs\THIRD_PARTY.md"; DestDir: "{app}\docs"; Flags: ignoreversion
Source: "..\docs\dependencies.md"; DestDir: "{app}\docs"; Flags: ignoreversion
Source: "..\docs\PRIVACY*.md"; DestDir: "{app}\docs"; Flags: ignoreversion
Source: "..\main.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\VERSION"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\app\*.py"; DestDir: "{app}\app"; Flags: ignoreversion recursesubdirs
Source: "..\core\*.py"; DestDir: "{app}\core"; Flags: ignoreversion recursesubdirs
Source: "..\ui\*.html"; DestDir: "{app}\ui"; Flags: ignoreversion
Source: "..\ui\*.css"; DestDir: "{app}\ui"; Flags: ignoreversion
Source: "..\ui\*.js"; DestDir: "{app}\ui"; Flags: ignoreversion recursesubdirs
Source: "{#Py}\pythonw.exe"; DestDir: "{app}\runtime"; Flags: ignoreversion
Source: "{#Py}\python.exe"; DestDir: "{app}\runtime"; Flags: ignoreversion
Source: "{#Py}\*.dll"; DestDir: "{app}\runtime"; Flags: ignoreversion
Source: "{#Py}\LICENSE.txt"; DestDir: "{app}\runtime"; Flags: ignoreversion
Source: "{#Py}\DLLs\*"; DestDir: "{app}\runtime\DLLs"; Excludes: "_test*.pyd,_ctypes_test.pyd,_tkinter.pyd,tcl86t.dll,tk86t.dll,*.pdb"; Flags: ignoreversion recursesubdirs
Source: "{#Py}\Lib\*"; DestDir: "{app}\runtime\Lib"; Excludes: "site-packages,__pycache__,test,tests,ensurepip,idlelib,turtledemo,tkinter,venv,*.pyc"; Flags: ignoreversion recursesubdirs
Source: "..\.venv\Lib\site-packages\*"; DestDir: "{app}\runtime\Lib\site-packages"; Excludes: "__pycache__,*.pyc,*.whl,flac-linux-*,flac-mac,tests,*.pdb,*.pyi,pip,pip-*.dist-info,direct_url.json"; Flags: ignoreversion recursesubdirs
[Icons]
Name: "{group}\Atlas"; Filename: "{app}\runtime\pythonw.exe"; Parameters: "-E -s -B main.py"; WorkingDir: "{app}"
Name: "{autodesktop}\Atlas"; Filename: "{app}\runtime\pythonw.exe"; Parameters: "-E -s -B main.py"; WorkingDir: "{app}"; Tasks: desktopicon
[Run]
Filename: "{app}\runtime\pythonw.exe"; Parameters: "-E -s -B main.py"; WorkingDir: "{app}"; Flags: nowait postinstall skipifsilent
