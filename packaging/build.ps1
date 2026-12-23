param([string]$Compiler="ISCC.exe")
$ErrorActionPreference="Stop"
Push-Location "$PSScriptRoot\.."
try {
  & .\run.bat --check
  if ($LASTEXITCODE) {throw "Environment check failed"}
  $base = & .venv\Scripts\python.exe -c "import sys; assert sys.maxsize>2**32;print(sys.base_prefix)"
  if ($LASTEXITCODE) {throw "Use x64 Python 3.12"}
  & $Compiler /Qp "/DPy=$base" packaging\windows.iss
  if ($LASTEXITCODE) {throw "Build failed"}
  $file = "dist\Assistant-$(Get-Content VERSION -First 1)-Setup.exe"
  (Get-FileHash $file).Hash | Set-Content "$file.sha256" -Encoding ascii
} finally { Pop-Location }
