# Build release files from dist\PDF1 (called by package.bat)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$null = (Get-Content "$root\pdfviewer\__init__.py" -Raw) -match '__version__\s*=\s*"([^"]+)"'
$ver = $Matches[1]
$rel = "$root\dist\release"
$stage = "$rel\_stage\PDF1-$ver"
Remove-Item "$rel\_stage" -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force $stage | Out-Null
Copy-Item "$root\dist\PDF1" "$stage\PDF1" -Recurse
foreach ($f in "install.bat","install.ps1","uninstall.bat","INSTALL.txt") { Copy-Item "$root\installer\$f" $stage }
$zip = "$rel\PDF1-$ver-win64.zip"
Remove-Item $zip -ErrorAction SilentlyContinue
Compress-Archive -Path $stage -DestinationPath $zip
Remove-Item "$rel\_stage" -Recurse -Force
Write-Host "Created: $zip"
(Get-FileHash $zip -Algorithm SHA256).Hash.ToLower() | Set-Content "$zip.sha256" -Encoding ascii   # 自動更新が確かめに使う
Write-Host "Created: $zip.sha256"
$cands = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe", "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe")
$iscc = $cands | Where-Object { Test-Path $_ } | Select-Object -First 1
if ($iscc) {
  & $iscc "/DAppVersion=$ver" "$root\installer\pdf1.iss"
  Write-Host "Created: $rel\PDF1-$ver-setup.exe"
} else {
  Write-Host "(Inno Setup 6 not found: setup.exe skipped. The zip is enough to distribute.)"
}
