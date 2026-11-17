@echo off
rem Build assets\PdfThumb.dll (Explorer thumbnail handler) with the csc.exe that ships with Windows.
cd /d "%~dp0.."
set CSC=%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe
if not exist "%CSC%" (
  echo csc.exe not found: %CSC%
  exit /b 1
)
"%CSC%" /nologo /target:library /platform:anycpu /optimize+ /out:assets\PdfThumb.dll /r:System.Drawing.dll shellthumb\PdfThumb.cs || exit /b 1
echo Done: assets\PdfThumb.dll
