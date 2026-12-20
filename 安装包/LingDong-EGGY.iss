; 灵动岛 · Windows 顶部硬件监控 —— 安装包脚本
; 用 Inno Setup 6 编译：ISCC.exe LingDong-EGGY.iss

#define AppName "灵动岛"
#define AppVer "3.8.2"
#define AppExe "灵动岛.exe"
#define Publisher "Pidan UI 项目组"
#define DevURL "https://eggyui.mysxl.cn"
#define OpenURL "https://openpidanui.myasxl.cn"
#define RepoURL "https://github.com/xiaolan-dan/lindong-eggy"

[Setup]
AppId={{8F3C2A61-5C7E-4B9D-9E44-6C1A2F0B7D31}
AppName={#AppName}
AppVersion={#AppVer}
AppVerName={#AppName} {#AppVer}
AppPublisher={#Publisher}
AppPublisherURL={#DevURL}
AppSupportURL={#OpenURL}
AppUpdatesURL={#RepoURL}/releases
VersionInfoVersion=3.8.2.0
VersionInfoCompany={#Publisher}
VersionInfoDescription={#AppName} 安装程序
VersionInfoProductName={#AppName}
DefaultDirName={code:GetDefaultDir}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=D:\LINDONG-EGGY\dist
OutputBaseFilename=LingDong-EGGY-v{#AppVer}-Setup
SetupIconFile=D:\LINDONG-EGGY\安装包\app.ico
UninstallDisplayIcon={app}\app.ico
UninstallDisplayName={#AppName} {#AppVer}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ShowLanguageDialog=auto
CloseApplications=yes
RestartApplications=no
AllowNoIcons=yes
MinVersion=10.0

[Languages]
Name: "chs"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"
Name: "en";  MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "D:\LINDONG-EGGY\dist\灵动岛.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "D:\LINDONG-EGGY\安装包\app.ico";   DestDir: "{app}"; Flags: ignoreversion
Source: "D:\LINDONG-EGGY\README.md";        DestDir: "{app}"; Flags: ignoreversion isreadme
Source: "D:\LINDONG-EGGY\LICENSE";          DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"; IconFilename: "{app}\app.ico"; Comment: "顶部胶囊硬件监控"
Name: "{group}\卸载 {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; IconFilename: "{app}\app.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}"

[Code]
{ 优先装到 D 盘（这台机器 C 盘空间紧张），D 盘不可用时退回用户目录 }
function GetDefaultDir(Param: String): String;
begin
  if DirExists('D:\') then
    Result := 'D:\Apps\LingDong-EGGY'
  else
    Result := ExpandConstant('{localappdata}\Programs\LingDong-EGGY');
end;

{ 卸载后询问是否连带删除配置与日志 }
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  cfg: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    cfg := ExpandConstant('{localappdata}\LINDONG-EGGY');
    if DirExists(cfg) then
      if MsgBox('是否同时删除配置与日志？' + #13#10 + #13#10 +
                cfg + #13#10 + #13#10 +
                '选择「否」会保留主题、材质、显示项等设置，重新装回来时仍然生效。',
                mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
        DelTree(cfg, True, True, True);
  end;
end;

{ 装完前确认目标 exe 没被占用：交给 Inno 的 CloseApplications（Restart Manager）
  自动处理，被占用时会提示用户先退出灵动岛再继续 }