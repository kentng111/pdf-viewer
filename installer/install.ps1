# PDF1 simple installer (current user only, no admin needed)
#   install / update : install.bat    (overwrites; settings in %APPDATA%\pdf-viewer are kept)
#   uninstall        : uninstall.bat  (settings kept; add -RemoveSettings to delete them too)
param([switch]$Uninstall, [switch]$RemoveSettings)
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$dest = Join-Path $env:LOCALAPPDATA "Programs\PDF1"
$lnk  = Join-Path ([Environment]::GetFolderPath("Programs")) "PDF1.lnk"

function Stop-App {
  Get-Process PDF1 -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$dest\*" } | ForEach-Object {
    Write-Host "起動中の PDF1 を終了します..."
    $_.CloseMainWindow() | Out-Null; Start-Sleep 2
    if (!$_.HasExited) { $_.Kill(); Start-Sleep 1 }
  }
}

if ($Uninstall) {
  Stop-App
  if (Test-Path $dest) { Remove-Item $dest -Recurse -Force }
  if (Test-Path $lnk) { Remove-Item $lnk -Force }
  Remove-Item "HKCU:\Software\Classes\PdfViewer.Document" -Recurse -ErrorAction SilentlyContinue
  Remove-Item "HKCU:\Software\Classes\CLSID\{6B3A1F52-8D0C-4E7A-9C41-5A2E7D90B3C8}" -Recurse -ErrorAction SilentlyContinue
  Remove-Item "HKCU:\Software\Classes\.pdf\OpenWithProgids" -Include "PdfViewer.Document" -ErrorAction SilentlyContinue
  if ($RemoveSettings) { Remove-Item (Join-Path $env:APPDATA "pdf-viewer") -Recurse -Force -ErrorAction SilentlyContinue }
  Write-Host "アンインストールしました。"
  exit 0
}

$src = Join-Path $here "PDF1"
if (!(Test-Path (Join-Path $src "PDF1.exe"))) {
  throw "PDF1 フォルダが見つかりません。zip を展開したフォルダで実行してください。"
}
$new = (Get-Item (Join-Path $src "PDF1.exe")).VersionInfo.ProductVersion
$old = $null
if (Test-Path "$dest\PDF1.exe") { $old = (Get-Item "$dest\PDF1.exe").VersionInfo.ProductVersion }
Stop-App
if (Test-Path $dest) { Remove-Item $dest -Recurse -Force }   # 古いファイルが残らないよう入れ替える
New-Item -ItemType Directory -Force $dest | Out-Null
Copy-Item "$src\*" $dest -Recurse -Force
$sh = New-Object -ComObject WScript.Shell
$s = $sh.CreateShortcut($lnk)
$s.TargetPath = "$dest\PDF1.exe"; $s.WorkingDirectory = $dest; $s.Save()
if ($old) { Write-Host "更新しました: $old -> $new" } else { Write-Host "インストールしました: $new" }
Write-Host "場所: $dest"
Write-Host "スタートメニューに PDF1 を追加しました。"
Write-Host "右クリックの「プログラムから開く」に出すには、PDF1 の 設定 -> Windows との連携 から登録してください。"
