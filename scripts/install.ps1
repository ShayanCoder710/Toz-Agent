$ErrorActionPreference = "Stop"

$repo = "https://github.com/ShayanCoder710/Toz-Agent.git"
$dir = Join-Path $env:USERPROFILE "Toz-Agent"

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

# Validate installation directory
if (-not (Test-Path $dir)) {
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
}
if (-not (Test-Path $dir) -or -not (Test-Path $dir -PathType Container)) {
    throw "Failed to create installation directory: $dir"
}
if (-not (Test-Writable $dir)) {
    throw "No write permission for directory: $dir"
}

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
    git -C "$dir" fetch origin
    if ($LASTEXITCODE -eq 0) {
        $localChanges = git -C "$dir" status --porcelain
        if ($LASTEXITCODE -eq 0 -and $localChanges) {
            $stash = "toz-update-" + (Get-Date -Format "yyyyMMdd-HHmmss")
            Write-Host "Saving your local changes in git stash '$stash'..."
            git -C "$dir" stash push --include-untracked --message $stash
        }
        git -C "$dir" reset --hard origin/main
        if ($LASTEXITCODE -ne 0) { Write-Host "Warning: could not update the repository. Continuing with the current files." }
    } else {
        Write-Host "Warning: could not reach the repository. Continuing with the current files."
    }
    $installedPython = Join-Path $dir ".venv\Scripts\python.exe"
    $updateScript = Join-Path $dir "scripts\update.ps1"
    if ((Test-Path $installedPython) -and (Test-Path $updateScript)) {
        & $updateScript
        exit $LASTEXITCODE
    }
} elseif ((Test-Path $dir) -and (Get-ChildItem -Force -Path $dir | Select-Object -First 1)) {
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

# Optional local image stack (Stable Diffusion). Off by default: the agent
# uses the server's image model, so no heavy AI libraries are needed.
# Enable with: $env:TOZ_WITH_IMAGE="1"; irm ... | iex
if ($env:TOZ_WITH_IMAGE -eq "1") {
    Write-Host "Installing the optional local image stack..."
    & ".\.venv\Scripts\python.exe" -m pip install -r requirements-image.txt
    if ($LASTEXITCODE -ne 0) {
        & ".\.venv\Scripts\python.exe" -m pip install --index-url https://pypi.org/simple -r requirements-image.txt
    }
}

$bin = Join-Path $env:USERPROFILE "bin"
New-Item -ItemType Directory -Force -Path $bin | Out-Null
$cmdPath = Join-Path $bin "toz.cmd"
$template = Get-Content (Join-Path $dir "scripts\toz.cmd") -Raw -Encoding UTF8
($template -replace "__DIR__", $dir) | Set-Content -Encoding ASCII $cmdPath

$envReg = "HKCU:\Environment"
$current = (Get-ItemProperty -Path $envReg -Name Path -ErrorAction SilentlyContinue).Path
$entries = @()
if ($current) { $entries = @($current.Split(";") | Where-Object { $_.Trim() -ne "" }) }
$normBin = $bin.TrimEnd("\")
if (-not ($entries | Where-Object { $_.Trim().TrimEnd("\") -ieq $normBin })) {
    $kind = "String"
    try {
        if ((Get-Item -Path $envReg).GetValueKind("Path") -eq "ExpandString") { $kind = "ExpandString" }
    } catch {}
    Set-ItemProperty -Path $envReg -Name Path -Value ((@($entries) + $bin) -join ";") -Type $kind
}
if (-not (($env:Path -split ";") | Where-Object { $_.Trim().TrimEnd("\") -ieq $normBin })) {
    $env:Path = "$($env:Path);$bin"
}
try {
    $sig = '[DllImport("user32.dll", SetLastError = true)] public static extern IntPtr SendMessageTimeout(IntPtr hWnd, uint Msg, UIntPtr wParam, string lParam, uint fuFlags, uint uTimeout, out UIntPtr lpdwResult);'
    Add-Type -MemberDefinition $sig -Name NativeMethods -Namespace Toz -ErrorAction SilentlyContinue
    $result = [UIntPtr]::Zero
    [Toz.NativeMethods]::SendMessageTimeout([IntPtr]0xffff, 0x001A, [UIntPtr]::Zero, "Environment", 2, 5000, [ref]$result) | Out-Null
} catch {}
$savedPath = (Get-ItemProperty -Path $envReg -Name Path -ErrorAction SilentlyContinue).Path
if ($savedPath -and (($savedPath -split ";") | Where-Object { $_.Trim().TrimEnd("\") -ieq $normBin })) {
    Write-Host "Added $bin to your user PATH."
} else {
    Write-Host "Warning: could not add $bin to your user PATH. Add it by hand."
}

$shell = New-Object -ComObject WScript.Shell
$shortcutTargets = @(
    (Join-Path ([Environment]::GetFolderPath("Desktop")) "Toz Agent.lnk"),
    (Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Toz Agent.lnk")
)
foreach ($shortcut in $shortcutTargets) {
    $parent = Split-Path -Parent $shortcut
    if (-not (Test-Path $parent)) {
        New-Item -ItemType Directory -Force -Path $parent | Out-Null
    }
    $link = $shell.CreateShortcut($shortcut)
    $link.TargetPath = Join-Path $dir ".venv\Scripts\pythonw.exe"
    $link.Arguments = "launcher.py"
    $link.WorkingDirectory = $dir
    $link.IconLocation = Join-Path $dir "static\images\icon.ico"
    $link.Description = "Toz Agent"
    $link.Save()
}

$uninstallKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\TozAgent"
New-Item -Path $uninstallKey -Force | Out-Null
Set-ItemProperty -Path $uninstallKey -Name "DisplayName" -Value "Toz Agent"
Set-ItemProperty -Path $uninstallKey -Name "DisplayVersion" -Value "1.0"
Set-ItemProperty -Path $uninstallKey -Name "Publisher" -Value "Toz"
Set-ItemProperty -Path $uninstallKey -Name "InstallLocation" -Value $dir
Set-ItemProperty -Path $uninstallKey -Name "DisplayIcon" -Value (Join-Path $dir "static\images\icon.ico")
Set-ItemProperty -Path $uninstallKey -Name "UninstallString" -Value "powershell -NoProfile -ExecutionPolicy Bypass -File `"$dir\scripts\uninstall.ps1`""
Set-ItemProperty -Path $uninstallKey -Name "QuietUninstallString" -Value "powershell -NoProfile -ExecutionPolicy Bypass -File `"$dir\scripts\uninstall.ps1`" -Yes"
Set-ItemProperty -Path $uninstallKey -Name "NoModify" -Value 1 -Type DWord
Set-ItemProperty -Path $uninstallKey -Name "NoRepair" -Value 1 -Type DWord

Write-Host ""
Write-Host "Toz is installed."
Write-Host "Open Toz Agent from the Start Menu or the Desktop, or run: toz"
Write-Host "Open a new terminal first so the toz command is found."
