[CmdletBinding()]
param(
    [string]$InstallDir = "E:\DeterminFlow\DeterminFlow",
    [string]$SourceBackend = "",
    [ValidateRange(0, 20)]
    [int]$KeepBackups = 5,
    [switch]$Launch,
    [switch]$AllowStaleBuild,
    [switch]$ValidateOnly
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$RepoRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot "..\.."))
if (-not $SourceBackend) {
    $SourceBackend = Join-Path $RepoRoot "desktop\runtime\backend"
}

function Resolve-ExistingPath([string]$Path, [string]$Label) {
    if (-not (Test-Path -LiteralPath $Path)) {
        throw "$Label does not exist: $Path"
    }
    return (Resolve-Path -LiteralPath $Path).Path
}

function Assert-ChildPath([string]$Path, [string]$Parent, [string]$Label) {
    $FullPath = [System.IO.Path]::GetFullPath($Path)
    $FullParent = [System.IO.Path]::GetFullPath($Parent).TrimEnd("\") + "\"
    if (-not $FullPath.StartsWith($FullParent, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "$Label escaped its expected parent: $FullPath"
    }
}

function Invoke-DirectoryCopy([string]$Source, [string]$Destination) {
    $Output = @(
        & robocopy.exe $Source $Destination /E /COPY:DAT /DCOPY:DAT /R:2 /W:1 /XJ /NFL /NDL /NJH /NJS /NP 2>&1
    )
    $ExitCode = $LASTEXITCODE
    if ($ExitCode -ge 8) {
        $Details = $Output -join [Environment]::NewLine
        throw "Failed to stage backend with robocopy (exit code $ExitCode).$([Environment]::NewLine)$Details"
    }
}

function Remove-DirectoryTree([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path)) {
        return
    }

    # Windows PowerShell 5.1 Remove-Item cannot traverse paths longer than MAX_PATH.
    $EmptyDir = Join-Path ([System.IO.Path]::GetTempPath()) ("determinflow-empty-" + [guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Path $EmptyDir | Out-Null
    try {
        $Output = @(
            & robocopy.exe $EmptyDir $Path /MIR /R:2 /W:1 /XJ /NFL /NDL /NJH /NJS /NP 2>&1
        )
        $ExitCode = $LASTEXITCODE
        if ($ExitCode -ge 8) {
            $Details = $Output -join [Environment]::NewLine
            throw "Failed to empty directory with robocopy (exit code $ExitCode): $Path$([Environment]::NewLine)$Details"
        }
        Remove-Item -LiteralPath $Path -Force
    }
    finally {
        if (Test-Path -LiteralPath $EmptyDir) {
            Remove-Item -LiteralPath $EmptyDir -Force
        }
    }
}

function Get-NewestFile([string[]]$Paths) {
    return Get-ChildItem -LiteralPath $Paths -Recurse -File -ErrorAction SilentlyContinue |
        Where-Object {
            $_.FullName -notmatch '[\\/]__pycache__[\\/]' -and
            $_.Extension -notin @('.pyc', '.pyo')
        } |
        Sort-Object LastWriteTimeUtc -Descending |
        Select-Object -First 1
}

function Assert-BuildIsCurrent([string]$BackendDir) {
    if ($AllowStaleBuild) {
        return
    }

    $BackendExe = Get-Item -LiteralPath (Join-Path $BackendDir "determinflow-backend.exe")
    $BackendInputs = Get-NewestFile @(
        (Join-Path $RepoRoot "src"),
        (Join-Path $RepoRoot "desktop\python"),
        (Join-Path $RepoRoot "desktop\pyinstaller")
    )
    if ($BackendInputs -and $BackendInputs.LastWriteTimeUtc -gt $BackendExe.LastWriteTimeUtc) {
        throw "Backend build is stale. Newer input: $($BackendInputs.FullName). Rebuild before installing, or pass -AllowStaleBuild."
    }

    $WebDist = Join-Path $RepoRoot "web\dist\index.html"
    if (-not (Test-Path -LiteralPath $WebDist)) {
        throw "Web build is missing: $WebDist"
    }
    $NewestWebSource = Get-NewestFile @((Join-Path $RepoRoot "web\src"))
    $WebIndex = Get-Item -LiteralPath $WebDist
    if ($NewestWebSource -and $NewestWebSource.LastWriteTimeUtc -gt $WebIndex.LastWriteTimeUtc) {
        throw "Web build is stale. Newer input: $($NewestWebSource.FullName). Run npm run build before rebuilding the backend."
    }
}

function Assert-ApplicationStopped {
    $Running = @(
        Get-Process -Name "DeterminFlow", "determinflow-backend" -ErrorAction SilentlyContinue
    )
    if ($Running.Count -gt 0) {
        $Details = $Running | ForEach-Object { "$($_.ProcessName) (PID $($_.Id))" }
        throw "Close DeterminFlow before installing. Running: $($Details -join ', ')"
    }
}

$SourceBackend = Resolve-ExistingPath $SourceBackend "Source backend"
$InstallDir = Resolve-ExistingPath $InstallDir "Install directory"
$AppExe = Join-Path $InstallDir "DeterminFlow.exe"
$RuntimeDir = Join-Path $InstallDir "resources\runtime"
$TargetBackend = Join-Path $RuntimeDir "backend"
$SourceExe = Join-Path $SourceBackend "determinflow-backend.exe"
$SourceWeb = Join-Path $SourceBackend "_internal\web\dist\index.html"

if (-not (Test-Path -LiteralPath $AppExe -PathType Leaf)) {
    throw "DeterminFlow.exe was not found: $AppExe"
}
$RuntimeDir = Resolve-ExistingPath $RuntimeDir "Installed runtime directory"
$TargetBackend = Resolve-ExistingPath $TargetBackend "Installed backend"
if (-not (Test-Path -LiteralPath $SourceExe -PathType Leaf)) {
    throw "Source backend executable is missing: $SourceExe"
}
if (-not (Test-Path -LiteralPath $SourceWeb -PathType Leaf)) {
    throw "Source backend does not contain the built web UI: $SourceWeb"
}
if (-not (Test-Path -LiteralPath (Join-Path $TargetBackend "determinflow-backend.exe") -PathType Leaf)) {
    throw "Installed backend executable is missing: $TargetBackend"
}

Assert-ChildPath $TargetBackend $RuntimeDir "Installed backend"
Assert-BuildIsCurrent $SourceBackend
Assert-ApplicationStopped

if ($ValidateOnly) {
    Write-Host "Validation completed."
    Write-Host "Source backend: $SourceBackend"
    Write-Host "Install target: $TargetBackend"
    return
}

$Stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$Nonce = [guid]::NewGuid().ToString("N").Substring(0, 8)
$Staging = Join-Path $RuntimeDir "backend.installing-$Stamp-$Nonce"
$Backup = Join-Path $RuntimeDir "backend.bak-local-$Stamp-$Nonce"
$Failed = Join-Path $RuntimeDir "backend.failed-$Stamp-$Nonce"
Assert-ChildPath $Staging $RuntimeDir "Staging directory"
Assert-ChildPath $Backup $RuntimeDir "Backup directory"
Assert-ChildPath $Failed $RuntimeDir "Failed directory"

$BackupCreated = $false
$Activated = $false
try {
    Write-Host "Staging backend..."
    Invoke-DirectoryCopy $SourceBackend $Staging

    $StagedExe = Join-Path $Staging "determinflow-backend.exe"
    $StagedWeb = Join-Path $Staging "_internal\web\dist\index.html"
    if (-not (Test-Path -LiteralPath $StagedExe -PathType Leaf) -or
        -not (Test-Path -LiteralPath $StagedWeb -PathType Leaf)) {
        throw "Staged backend is incomplete."
    }
    $SourceHash = (Get-FileHash -LiteralPath $SourceExe -Algorithm SHA256).Hash
    $StagedHash = (Get-FileHash -LiteralPath $StagedExe -Algorithm SHA256).Hash
    if ($SourceHash -ne $StagedHash) {
        throw "Staged backend hash verification failed."
    }

    Write-Host "Backing up installed backend to $Backup"
    Move-Item -LiteralPath $TargetBackend -Destination $Backup
    $BackupCreated = $true

    Write-Host "Activating new backend..."
    Move-Item -LiteralPath $Staging -Destination $TargetBackend
    $Activated = $true

    $InstalledHash = (Get-FileHash -LiteralPath (Join-Path $TargetBackend "determinflow-backend.exe") -Algorithm SHA256).Hash
    if ($InstalledHash -ne $SourceHash) {
        throw "Installed backend hash verification failed."
    }
}
catch {
    $Failure = $_
    if ($Activated -and
        (Test-Path -LiteralPath $TargetBackend) -and
        $BackupCreated -and
        (Test-Path -LiteralPath $Backup)) {
        Write-Warning "Install verification failed; isolating the failed backend and restoring the previous version."
        Move-Item -LiteralPath $TargetBackend -Destination $Failed
        Move-Item -LiteralPath $Backup -Destination $TargetBackend
        $BackupCreated = $false
    }
    elseif (-not (Test-Path -LiteralPath $TargetBackend) -and
        $BackupCreated -and
        (Test-Path -LiteralPath $Backup)) {
        Write-Warning "Install failed; restoring previous backend."
        Move-Item -LiteralPath $Backup -Destination $TargetBackend
        $BackupCreated = $false
    }
    if (Test-Path -LiteralPath $Staging) {
        try {
            Remove-DirectoryTree $Staging
        }
        catch {
            Write-Warning "Could not remove the staging directory: $($_.Exception.Message)"
        }
    }
    throw $Failure
}

if ($KeepBackups -gt 0) {
    $OldBackups = @(
        Get-ChildItem -LiteralPath $RuntimeDir -Directory -Filter "backend.bak-local-*" |
            Sort-Object Name -Descending |
            Select-Object -Skip $KeepBackups
    )
    foreach ($OldBackup in $OldBackups) {
        Assert-ChildPath $OldBackup.FullName $RuntimeDir "Old backup"
        try {
            Remove-DirectoryTree $OldBackup.FullName
        }
        catch {
            Write-Warning "Could not remove old backup $($OldBackup.FullName): $($_.Exception.Message)"
        }
    }
}

Write-Host "Install completed."
Write-Host "Active backend: $TargetBackend"
Write-Host "Backup: $Backup"

if ($Launch) {
    Write-Host "Starting DeterminFlow..."
    Start-Process -FilePath $AppExe
}
