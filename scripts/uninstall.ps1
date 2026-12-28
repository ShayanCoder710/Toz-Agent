param([switch]$Yes)

$ErrorActionPreference = "Stop"

$dir = Join-Path $env:USERPROFILE "Toz-Agent"
$bin = Join-Path $env:USERPROFILE "bin"
$cmdPath = Join-Path $bin "toz.cmd"
$shortcut = Join-Path ([Environment]::GetFolderPath("Desktop")) "Toz Agent.lnk"

if (-not (Test-Path $dir) -and -not (Test-Path $cmdPath) -and -not (Test-Path $shortcut)) {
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

foreach ($path in @($cmdPath, $shortcut)) {
    if (Test-Path $path) {
        Remove-Item -Force $path
    }
}

if (Test-Path $dir) {
    Remove-Item -Recurse -Force $dir
}

if (Test-Path $bin) {
    if (-not (Get-ChildItem -Force $bin)) {
        Remove-Item -Force $bin
        $userPath = [Environment]::GetEnvironmentVariable("Path", "User")
        if ($userPath) {
            $parts = $userPath.Split(";") | Where-Object { $_ -and ($_ -ne $bin) }
            [Environment]::SetEnvironmentVariable("Path", ($parts -join ";"), "User")
        }
    }
}

Write-Host "Toz is uninstalled."
