param([switch]$Yes)

$ErrorActionPreference = "Stop"

$dir = Join-Path $env:USERPROFILE "Toz-Agent"
$bin = Join-Path $env:USERPROFILE "bin"
$cmdPath = Join-Path $bin "toz.cmd"
$desktopShortcut = Join-Path ([Environment]::GetFolderPath("Desktop")) "Toz Agent.lnk"
$startShortcut = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Toz Agent.lnk"
$uninstallKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\TozAgent"

# Helper function to check if directory is writable
function Test-Writable($path) {
    if (-not (Test-Path $path)) { return $false }
    try {
        $testFile = Join-Path $path "testwrite-$([Guid]::NewGuid()).txt"
        Set-Content -Path $testFile -Value "test" -ErrorAction Stop
        Remove-Item -Path $testFile -ErrorAction SilentlyContinue
        return $true
    } catch {
        return $false
    }
}

# Validate paths before proceeding
$exists = @()
if (Test-Path $dir) { $exists += "dir" }
if (Test-Path $cmdPath) { $exists += "cmd" }
if (Test-Path $desktopShortcut) { $exists += "desktop" }
if (Test-Path $startShortcut) { $exists += "start" }
if (Test-Path $uninstallKey) { $exists += "uninstall" }

if ($exists.Count -eq 0) {
    Write-Host "Toz is not installed."
    exit 0
}

if (-not $Yes) {
    $answer = Read-Host "Remove Toz and all its data in $dir? [y/N]"
    if ($answer -notmatch "^(y|yes)$") {
        Write-Host "Cancelled."
        exit 0
    }
}

Get-CimInstance Win32_Process |
    Where-Object { $_.Name -like "python*" -and $_.CommandLine -and $_.CommandLine -like "*$dir*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Sleep -Seconds 1

foreach ($path in @($cmdPath, $desktopShortcut, $startShortcut)) {
    if (Test-Path $path) {
        Remove-Item -Force $path
    }
}

if (Test-Path $uninstallKey) {
    Remove-Item -Path $uninstallKey -Recurse -Force
}

if (Test-Path $dir) {
    Remove-Item -Recurse -Force $dir
}

if (Test-Path $bin) {
    if (-not (Get-ChildItem -Force $bin)) {
        Remove-Item -Force $bin
        $envReg = "HKCU:\Environment"
        $userPath = (Get-ItemProperty -Path $envReg -Name Path -ErrorAction SilentlyContinue).Path
        if ($userPath) {
            $normBin = $bin.TrimEnd("\")
            $parts = $userPath.Split(";") | Where-Object { $_.Trim() -ne "" -and $_.Trim().TrimEnd("\") -ine $normBin }
            Set-ItemProperty -Path $envReg -Name Path -Value ($parts -join ";")
        }
    }
}

Write-Host "Toz is uninstalled."
