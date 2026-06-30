param(
    [string] $PackagePath = "",
    [switch] $NoInstall,
    [Parameter(ValueFromRemainingArguments = $true)]
    [object[]] $RemainingArgs = @()
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Write-Step {
    param([string] $Message)

    Write-Host ""
    Write-Host "==> $Message"
}

function Add-PathEntry {
    param([string] $PathEntry)

    if ([string]::IsNullOrWhiteSpace($PathEntry)) {
        return
    }

    $separator = [IO.Path]::PathSeparator
    $entries = @()
    if (-not [string]::IsNullOrEmpty($env:Path)) {
        $entries = $env:Path -split [regex]::Escape([string] $separator)
    }

    if ($entries -notcontains $PathEntry) {
        $env:Path = "$PathEntry$separator$env:Path"
    }
}

function Add-LauncherPaths {
    Add-PathEntry (Join-Path $HOME ".local\bin")
    Add-PathEntry (Join-Path $HOME ".cargo\bin")
}

function Resolve-SourceRoot {
    param([string] $PathValue)

    if (-not [string]::IsNullOrWhiteSpace($PathValue)) {
        $resolved = Resolve-Path -LiteralPath $PathValue -ErrorAction Stop
        if (-not (Test-Path -LiteralPath $resolved.ProviderPath -PathType Container)) {
            throw "-PackagePath must point to the CrewCode folder."
        }
        return $resolved.ProviderPath
    }

    if ([string]::IsNullOrWhiteSpace($PSScriptRoot)) {
        throw "Could not locate the CrewCode folder."
    }

    return Split-Path -Parent $PSScriptRoot
}

function Invoke-CheckedNativeCommand {
    param(
        [string] $FilePath,
        [string[]] $Arguments = @(),
        [string] $WorkingDirectory = ""
    )

    $oldLocation = Get-Location
    try {
        if (-not [string]::IsNullOrWhiteSpace($WorkingDirectory)) {
            Set-Location -LiteralPath $WorkingDirectory
        }
        & $FilePath @Arguments
        $exitCode = if ($null -eq $LASTEXITCODE) { 0 } else { $LASTEXITCODE }
        if ($exitCode -ne 0) {
            throw "$FilePath failed with exit code $exitCode."
        }
    }
    finally {
        Set-Location -LiteralPath $oldLocation
    }
}

function Invoke-Installer {
    param([string] $SourceRoot)

    $installer = Join-Path $SourceRoot "scripts\install.ps1"
    if (-not (Test-Path -LiteralPath $installer -PathType Leaf)) {
        throw "Installer was not found at $installer"
    }

    Write-Step "CrewCode is not installed yet; installing first"
    & $installer -PackagePath $SourceRoot -InitializeConfig -CreateDesktopShortcut -CreateStartMenuShortcut
    $exitCode = if ($null -eq $LASTEXITCODE) { 0 } else { $LASTEXITCODE }
    if ($exitCode -ne 0) {
        throw "CrewCode installer failed with exit code $exitCode."
    }
    Add-LauncherPaths
}

function Start-InstalledCrewCode {
    Write-Step "Starting CrewCode"
    Write-Host "The Admin UI opens in your browser when the server is ready."
    Write-Host "Keep this window open while using Claude Code or Codex."
    Invoke-CheckedNativeCommand -FilePath "fcc-server"
}

function Start-SourceCrewCode {
    param([string] $SourceRoot)

    Write-Step "Starting CrewCode from this folder"
    Write-Host "The Admin UI opens in your browser when the server is ready."
    Write-Host "Keep this window open while using Claude Code or Codex."
    Invoke-CheckedNativeCommand -FilePath "uv" -Arguments @("run", "fcc-server") -WorkingDirectory $SourceRoot
}

if ($RemainingArgs.Count -gt 0) {
    throw "Unknown option: $($RemainingArgs -join ' ')"
}

$sourceRoot = Resolve-SourceRoot $PackagePath
Add-LauncherPaths

if ([string]::IsNullOrWhiteSpace($env:FCC_OPEN_BROWSER)) {
    $env:FCC_OPEN_BROWSER = "true"
}

if (Get-Command fcc-server -ErrorAction SilentlyContinue) {
    Start-InstalledCrewCode
    return
}

if (-not $NoInstall) {
    Invoke-Installer $sourceRoot
    if (Get-Command fcc-server -ErrorAction SilentlyContinue) {
        Start-InstalledCrewCode
        return
    }
}

if (Get-Command uv -ErrorAction SilentlyContinue) {
    Start-SourceCrewCode $sourceRoot
    return
}

throw "CrewCode could not start. Run INSTALL_CREWCODE.bat first, then try again."
