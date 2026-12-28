$ErrorActionPreference = "Stop"

$repo = "https://github.com/ShayanCoder710/Toz-Agent.git"
$dir = Join-Path $env:USERPROFILE "Toz-Agent"

if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    throw "git is required. Please install git first."
}
if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    throw "python is required. Please install Python 3.10 or newer."
}

if (Test-Path (Join-Path $dir ".git")) {
    git -C $dir pull --ff-only
} else {
    git clone $repo $dir
}

Set-Location $dir
python -m venv .venv
& ".\.venv\Scripts\python.exe" -m pip install --upgrade pip
& ".\.venv\Scripts\python.exe" -m pip install -r requirements.txt

$bin = Join-Path $env:USERPROFILE "bin"
New-Item -ItemType Directory -Force -Path $bin | Out-Null
$cmdPath = Join-Path $bin "toz.cmd"
$lines = "@echo off", "cd /d `"$dir`"", "`"$dir\.venv\Scripts\python.exe`" app.py"
$lines -join "`r`n" | Set-Content -Encoding ASCII $cmdPath

$userPath = [Environment]::GetEnvironmentVariable("Path", "User")
if ($userPath -notlike "*$bin*") {
    [Environment]::SetEnvironmentVariable("Path", "$userPath;$bin", "User")
}

Write-Host ""
Write-Host "Toz is installed."
Write-Host "Close and reopen PowerShell, then run: toz"
Write-Host "Then open http://127.0.0.1:7171"