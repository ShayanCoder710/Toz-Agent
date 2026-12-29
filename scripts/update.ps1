$ErrorActionPreference = "Stop"

$dir = Join-Path $env:USERPROFILE "Toz-Agent"
$python = Join-Path $dir ".venv\Scripts\python.exe"

if (-not (Test-Path (Join-Path $dir ".git")) -or -not (Test-Path $python)) {
    Write-Host "Toz is not installed. Install it first:"
    Write-Host "irm https://raw.githubusercontent.com/ShayanCoder710/Toz-Agent/main/scripts/install.ps1 | iex"
    exit 1
}

git -C $dir pull --ff-only
Set-Location $dir

& $python -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) {
    & $python -m pip install --index-url https://pypi.org/simple --upgrade pip
}
& $python -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) {
    Write-Host "The configured package index failed. Trying pypi.org..."
    & $python -m pip install --index-url https://pypi.org/simple -r requirements.txt
}

$bin = Join-Path $env:USERPROFILE "bin"
New-Item -ItemType Directory -Force -Path $bin | Out-Null
$cmdPath = Join-Path $bin "toz.cmd"
$template = Get-Content (Join-Path $dir "scripts\toz.cmd") -Raw -Encoding UTF8
($template -replace "__DIR__", $dir) | Set-Content -Encoding ASCII $cmdPath

$userPath = [Environment]::GetEnvironmentVariable("Path", "User")
if ($userPath -notlike "*$bin*") {
    $newPath = if ($userPath) { "$userPath;$bin" } else { $bin }
    [Environment]::SetEnvironmentVariable("Path", $newPath, "User")
}

Write-Host "Toz is updated. Restart the app to use the new version."
