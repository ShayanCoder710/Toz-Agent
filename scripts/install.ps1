$ErrorActionPreference = "Stop"

$repo = "https://github.com/ShayanCoder710/Toz-Agent.git"
$dir = Join-Path $env:USERPROFILE "Toz-Agent"

if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    throw "git is required. Please install git first."
}

$python = $null
foreach ($candidate in @("python", "py")) {
    if (Get-Command $candidate -ErrorAction SilentlyContinue) {
        $python = $candidate
        break
    }
}
if (-not $python) {
    throw "python is required. Please install Python 3.10 or newer."
}

if (Test-Path (Join-Path $dir ".git")) {
    try { git -C "$dir" pull --ff-only } catch { Write-Host "Warning: could not update the repository. Continuing with the current files." }
} elseif (Test-Path $dir) {
    throw "$dir already exists and is not a git repository. Move it away and run again."
} else {
    git clone $repo "$dir"
}

Set-Location $dir
& $python -m venv .venv
& ".\.venv\Scripts\python.exe" -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) {
    & ".\.venv\Scripts\python.exe" -m pip install --index-url https://pypi.org/simple --upgrade pip
}
& ".\.venv\Scripts\python.exe" -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) {
    Write-Host "The configured package index failed. Trying pypi.org..."
    & ".\.venv\Scripts\python.exe" -m pip install --index-url https://pypi.org/simple -r requirements.txt
}

$bin = Join-Path $env:USERPROFILE "bin"
New-Item -ItemType Directory -Force -Path $bin | Out-Null
$cmdPath = Join-Path $bin "toz.cmd"
$lines = "@echo off", "cd /d `"$dir`"", "`"$dir\.venv\Scripts\pythonw.exe`" launcher.py"
$lines -join "`r`n" | Set-Content -Encoding ASCII $cmdPath

$userPath = [Environment]::GetEnvironmentVariable("Path", "User")
if ($userPath -notlike "*$bin*") {
    [Environment]::SetEnvironmentVariable("Path", "$userPath;$bin", "User")
}

$desktop = [Environment]::GetFolderPath("Desktop")
$shortcut = Join-Path $desktop "Toz Agent.lnk"
$shell = New-Object -ComObject WScript.Shell
$link = $shell.CreateShortcut($shortcut)
$link.TargetPath = Join-Path $dir ".venv\Scripts\pythonw.exe"
$link.Arguments = "launcher.py"
$link.WorkingDirectory = $dir
$link.IconLocation = Join-Path $dir "static\images\icon.ico"
$link.Save()

Write-Host ""
Write-Host "Toz is installed."
Write-Host "Open Toz Agent from the Desktop or run: toz"