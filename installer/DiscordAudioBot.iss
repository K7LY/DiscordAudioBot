#ifndef Payload
  #error "Pass the prepared runtime directory using /DPayload."
#endif

[Setup]
AppId={{BC9E86A8-08A4-4F11-8E92-98F51F4AAC15}
AppName=DiscordAudioBot
AppVersion=0.1.0
DefaultDirName={localappdata}\Programs\DiscordAudioBot
DefaultGroupName=DiscordAudioBot
DisableProgramGroupPage=yes
AllowNoIcons=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64os
ArchitecturesInstallIn64BitMode=x64os
MinVersion=10.0
OutputDir=..\dist
OutputBaseFilename=DiscordAudioBot-Setup
UninstallDisplayIcon={app}\runtime\python\pythonw.exe
WizardStyle=modern
Compression=lzma2/fast
SolidCompression=yes
ArchiveExtraction=full

[Languages]
Name: "japanese"; MessagesFile: "compiler:Languages\Japanese.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
japanese.StartAtSignIn=Windowsサインイン時に自動起動する
english.StartAtSignIn=Start automatically when I sign in to Windows
japanese.OpenSettings=DiscordAudioBotの初期設定を開く
english.OpenSettings=Open DiscordAudioBot setup

[Tasks]
Name: "desktop"; Description: "{cm:CreateDesktopIcon}"
Name: "startup"; Description: "{cm:StartAtSignIn}"; Flags: unchecked

[Files]
Source: "{#Payload}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: "\runtime\python\Scripts\*,*\__pycache__\*,*.pyc"
Source: "https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip"; DestDir: "{app}\runtime\ffmpeg"; DestName: "ffmpeg-9.1-essentials_build.zip"; ExternalSize: 119467219; Hash: "b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd"; Flags: external download extractarchive ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\DiscordAudioBot"; Filename: "{app}\runtime\python\pythonw.exe"; Parameters: "-B ""{app}\bot_control.pyw"" --start"; WorkingDir: "{app}"
Name: "{group}\DiscordAudioBot Setup"; Filename: "{app}\runtime\python\pythonw.exe"; Parameters: "-B ""{app}\Setup.pyw"""; WorkingDir: "{app}"
Name: "{autodesktop}\DiscordAudioBot"; Filename: "{app}\runtime\python\pythonw.exe"; Parameters: "-B ""{app}\bot_control.pyw"" --start"; WorkingDir: "{app}"; Tasks: desktop
Name: "{userstartup}\DiscordAudioBot"; Filename: "{app}\runtime\python\pythonw.exe"; Parameters: "-B ""{app}\bot_control.pyw"" --background --start"; WorkingDir: "{app}"; Tasks: startup

[Run]
Filename: "{app}\runtime\python\pythonw.exe"; Parameters: "-B ""{app}\Setup.pyw"""; WorkingDir: "{app}"; Description: "{cm:OpenSettings}"; Flags: postinstall nowait skipifsilent
