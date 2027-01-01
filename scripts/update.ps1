$ErrorActionPreference = "Stop"

$dir = Join-Path $env:USERPROFILE "Toz-Agent"
$python = Join-Path $dir ".venv\Scripts\python.exe"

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

if (-not (Test-Path (Join-Path $dir ".git")) -or -not (Test-Path $python) -or -not (Test-Writable $dir)) {
    Write-Host "Toz is not installed properly. Install it first:"
    Write-Host "irm https://raw.githubusercontent.com/ShayanCoder710/Toz-Agent/main/scripts/install.ps1 | iex"
    exit 1
}

git -C $dir fetch origin
if ($LASTEXITCODE -ne 0) {
    Write-Host "Could not reach the repository."
    exit 1
}
$localChanges = git -C $dir status --porcelain
if ($LASTEXITCODE -eq 0 -and $localChanges) {
    $stash = "toz-update-" + (Get-Date -Format "yyyyMMdd-HHmmss")
    Write-Host "Saving your local changes in git stash '$stash'..."
    git -C $dir stash push --include-untracked --message $stash
    Write-Host "Your changes are safe. Restore them later with: git -C `"$dir`" stash pop"
}
git -C $dir reset --hard origin/main
if ($LASTEXITCODE -ne 0) {
    Write-Host "Could not update the repository."
    exit 1
}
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

Write-Host "Toz is updated. Restart the app to use the new version."
