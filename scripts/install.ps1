param(
    [switch] $VoiceNim,
    [switch] $VoiceLocal,
    [switch] $VoiceAll,
    [string] $TorchBackend = "",
    [string] $PackagePath = "",
    [switch] $InitializeConfig,
    [switch] $CreateDesktopShortcut,
    [switch] $CreateStartMenuShortcut,
    [switch] $StartAfterInstall,
    [switch] $DryRun,
    [switch] $Help,
    [Parameter(ValueFromRemainingArguments = $true)]
    [object[]] $RemainingArgs = @()
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$RepoGitUrl = "git+https://github.com/Alishahryar1/free-claude-code.git"
$PackageName = "free-claude-code"
$PythonVersion = "3.14.0"
$MinUvVersion = "0.11.0"
$UvInstallUrl = "https://astral.sh/uv/install.ps1"

function Show-Usage {
    @"
Usage: install.ps1 [options]

Installs Claude Code and Codex if missing, installs or updates uv, Python 3.14.0, and CrewForge.

Options:
  -VoiceNim              Install NVIDIA NIM voice transcription support.
  -VoiceLocal            Install local Whisper voice transcription support.
  -VoiceAll              Install all voice transcription backends.
  -TorchBackend VALUE    Use a uv PyTorch backend, such as cu130. Requires local voice.
  -PackagePath VALUE     Install from a local source checkout instead of GitHub.
  -InitializeConfig      Create ~/.fcc/.env from the checkout template when missing.
  -CreateDesktopShortcut Create a desktop shortcut for the local START_CREWFORGE.bat.
  -CreateStartMenuShortcut Create a Start Menu shortcut for the local START_CREWFORGE.bat.
  -StartAfterInstall     Start fcc-server after installation completes.
  -DryRun                Print commands without running them.
  -Help                  Show this help text.
"@
}

function Write-Step {
    param([string] $Message)

    Write-Host ""
    Write-Host "==> $Message"
}

function Format-Argument {
    param([string] $Value)

    if ($Value -match '^[A-Za-z0-9_./:@%+=,\[\]-]+$') {
        return $Value
    }

    return "'" + ($Value -replace "'", "''") + "'"
}

function Invoke-InstallCommand {
    param(
        [string] $FilePath,
        [string[]] $Arguments = @()
    )

    $parts = @($FilePath) + $Arguments
    $commandText = ($parts | ForEach-Object { Format-Argument ([string] $_) }) -join " "
    Write-Host "+ $commandText"

    if (-not $DryRun) {
        & $FilePath @Arguments
        $exitCode = if ($null -eq $LASTEXITCODE) { 0 } else { $LASTEXITCODE }
        if ($exitCode -ne 0) {
            throw "Command failed with exit code ${exitCode}: $commandText"
        }
    }
}

function Invoke-UvInstaller {
    Write-Host "+ irm $UvInstallUrl | iex"

    if (-not $DryRun) {
        Invoke-RestMethod $UvInstallUrl | Invoke-Expression
    }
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

function Add-UvToPath {
    Add-PathEntry (Join-Path $HOME ".local\bin")
    Add-PathEntry (Join-Path $HOME ".cargo\bin")
}

function Resolve-PackagePath {
    param([string] $PathValue)

    if ([string]::IsNullOrWhiteSpace($PathValue)) {
        return ""
    }

    $resolved = Resolve-Path -LiteralPath $PathValue -ErrorAction Stop
    if (-not (Test-Path -LiteralPath $resolved.ProviderPath -PathType Container)) {
        throw "-PackagePath must point to a local project directory."
    }

    return $resolved.ProviderPath
}

function Convert-PathToFileUri {
    param([string] $PathValue)

    return ([Uri] ([IO.DirectoryInfo] $PathValue).FullName).AbsoluteUri
}

function Assert-CommandAvailable {
    param([string] $Name)

    if ((-not $DryRun) -and (-not (Get-Command $Name -ErrorAction SilentlyContinue))) {
        throw "$Name is required. Install it first, then rerun this installer."
    }
}

function Invoke-ProbeCommand {
    param(
        [string] $FilePath,
        [string[]] $Arguments = @()
    )

    $previousErrorActionPreference = $ErrorActionPreference
    $ErrorActionPreference = "Continue"

    try {
        $output = & $FilePath @Arguments 2>$null
        return [pscustomobject] @{
            ExitCode = $LASTEXITCODE
            Output = ($output | Out-String)
        }
    }
    catch {
        return [pscustomobject] @{
            ExitCode = 1
            Output = ""
        }
    }
    finally {
        $ErrorActionPreference = $previousErrorActionPreference
    }
}

function Convert-UvVersionOutput {
    param([string] $Output)

    if ([string]::IsNullOrWhiteSpace($Output)) {
        return ""
    }

    if ($Output -match '(?m)(?:^|\s)(?:uv\s+)?(?<version>\d+\.\d+\.\d+(?:[-+][0-9A-Za-z][0-9A-Za-z.-]*)?)\b') {
        return $Matches["version"]
    }

    return ""
}

function Get-InstalledUvVersion {
    $version = ""

    $selfVersionProbe = Invoke-ProbeCommand -FilePath "uv" -Arguments @("self", "version", "--short")
    if ($selfVersionProbe.ExitCode -eq 0) {
        $version = Convert-UvVersionOutput $selfVersionProbe.Output
    }

    if ([string]::IsNullOrWhiteSpace($version)) {
        $versionProbe = Invoke-ProbeCommand -FilePath "uv" -Arguments @("--version")
        if ($versionProbe.ExitCode -eq 0) {
            $version = Convert-UvVersionOutput $versionProbe.Output
        }
    }

    if ([string]::IsNullOrWhiteSpace($version)) {
        throw "Unable to determine uv version."
    }

    return $version
}

function Test-UvVersionAtLeast {
    param(
        [string] $Version,
        [string] $Minimum
    )

    $normalizedVersion = Convert-UvVersionOutput $Version
    $normalizedMinimum = Convert-UvVersionOutput $Minimum
    if ([string]::IsNullOrWhiteSpace($normalizedVersion) -or [string]::IsNullOrWhiteSpace($normalizedMinimum)) {
        throw "Unable to compare uv versions."
    }

    $normalizedVersion = $normalizedVersion -replace '[-+].*$', ''
    $normalizedMinimum = $normalizedMinimum -replace '[-+].*$', ''
    return ([version] $normalizedVersion) -ge ([version] $normalizedMinimum)
}

function Test-UvVersionSatisfiesMinimum {
    $version = Get-InstalledUvVersion
    return Test-UvVersionAtLeast -Version $version -Minimum $MinUvVersion
}

function Assert-MinUvVersion {
    if ($DryRun) {
        return
    }

    $version = Get-InstalledUvVersion
    if (-not (Test-UvVersionAtLeast -Version $version -Minimum $MinUvVersion)) {
        throw "uv $MinUvVersion or newer is required; found uv $version. Upgrade uv with its installer or package manager, then rerun this installer."
    }
}

function Test-UvSelfUpdateSupported {
    $probe = Invoke-ProbeCommand -FilePath "uv" -Arguments @("self", "update", "--dry-run")
    return $probe.ExitCode -eq 0
}

function Test-UvInstalledByScoop {
    if (-not (Get-Command scoop -ErrorAction SilentlyContinue)) {
        return $false
    }

    $probe = Invoke-ProbeCommand -FilePath "scoop" -Arguments @("list", "uv")
    return ($probe.ExitCode -eq 0) -and ($probe.Output -match '(^|\s)uv(\s|$)')
}

function Test-UvInstalledByWinget {
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
        return $false
    }

    $probe = Invoke-ProbeCommand -FilePath "winget" -Arguments @("list", "--id", "astral-sh.uv", "-e")
    return ($probe.ExitCode -eq 0) -and ($probe.Output -match 'astral-sh\.uv')
}

function Test-UvInstalledByPipx {
    if (-not (Get-Command pipx -ErrorAction SilentlyContinue)) {
        return $false
    }

    $probe = Invoke-ProbeCommand -FilePath "pipx" -Arguments @("list")
    return ($probe.ExitCode -eq 0) -and ($probe.Output -match '(?m)\bpackage uv\b')
}

function Test-UvInstalledInActiveVirtualenv {
    if ([string]::IsNullOrWhiteSpace($env:VIRTUAL_ENV)) {
        return $false
    }

    $uvCommand = Get-Command uv -ErrorAction SilentlyContinue
    if (-not $uvCommand) {
        return $false
    }

    $uvPath = [IO.Path]::GetFullPath($uvCommand.Source)
    $venvPath = ([IO.Path]::GetFullPath($env:VIRTUAL_ENV)).TrimEnd(
        [IO.Path]::DirectorySeparatorChar,
        [IO.Path]::AltDirectorySeparatorChar
    )
    $nativePrefix = "$venvPath$([IO.Path]::DirectorySeparatorChar)"
    $alternatePrefix = "$venvPath$([IO.Path]::AltDirectorySeparatorChar)"

    return $uvPath.StartsWith($nativePrefix, [StringComparison]::OrdinalIgnoreCase) -or
        $uvPath.StartsWith($alternatePrefix, [StringComparison]::OrdinalIgnoreCase)
}

function Update-ExistingUv {
    if (Test-UvSelfUpdateSupported) {
        Invoke-InstallCommand -FilePath "uv" -Arguments @("self", "update")
        return
    }

    if (Test-UvInstalledByScoop) {
        Invoke-InstallCommand -FilePath "scoop" -Arguments @("update", "uv")
        return
    }

    if (Test-UvInstalledByWinget) {
        Invoke-InstallCommand -FilePath "winget" -Arguments @(
            "upgrade",
            "--id",
            "astral-sh.uv",
            "-e",
            "--accept-package-agreements",
            "--accept-source-agreements"
        )
        return
    }

    if (Test-UvInstalledByPipx) {
        Invoke-InstallCommand -FilePath "pipx" -Arguments @("upgrade", "uv")
        return
    }

    if (Test-UvInstalledInActiveVirtualenv) {
        Invoke-InstallCommand -FilePath "python" -Arguments @("-m", "pip", "install", "--upgrade", "uv")
        return
    }

    if (Test-UvVersionSatisfiesMinimum) {
        Write-Host "uv is already installed and satisfies >=$MinUvVersion; skipping automatic uv update because the install source was not detected."
        return
    }

    $version = "unknown"
    try {
        $version = Get-InstalledUvVersion
    }
    catch {
        $version = "unknown"
    }
    throw "uv $MinUvVersion or newer is required; found uv $version. The existing uv install source was not detected. Upgrade uv manually with the package manager that installed it, then rerun this installer."
}

function Install-ClaudeIfMissing {
    if (Get-Command claude -ErrorAction SilentlyContinue) {
        Write-Host "Claude Code already found on PATH; skipping install."
        return
    }

    Assert-CommandAvailable "npm"
    Write-Host "Claude Code is missing; installing @anthropic-ai/claude-code with npm. This can take a few minutes."
    Invoke-InstallCommand -FilePath "npm" -Arguments @("install", "-g", "@anthropic-ai/claude-code")
}

function Install-CodexIfMissing {
    if (Get-Command codex -ErrorAction SilentlyContinue) {
        Write-Host "Codex already found on PATH; skipping install."
        return
    }

    Assert-CommandAvailable "npm"
    Write-Host "Codex is missing; installing @openai/codex with npm. This can take a few minutes."
    Invoke-InstallCommand -FilePath "npm" -Arguments @("install", "-g", "@openai/codex")
}

function Install-OrUpdateUv {
    Add-UvToPath

    if (Get-Command uv -ErrorAction SilentlyContinue) {
        Update-ExistingUv
        Assert-MinUvVersion
        return
    }

    Invoke-UvInstaller
    Add-UvToPath

    if ((-not $DryRun) -and (-not (Get-Command uv -ErrorAction SilentlyContinue))) {
        throw "uv was installed, but it is not available on PATH. Open a new terminal or add uv's bin directory to PATH."
    }

    Assert-MinUvVersion
}

function Get-PackageSpec {
    $includeNim = $VoiceNim
    $includeLocal = $VoiceLocal

    if ($VoiceAll) {
        $includeNim = $true
        $includeLocal = $true
    }

    if ((-not [string]::IsNullOrWhiteSpace($TorchBackend)) -and (-not $includeLocal)) {
        throw "-TorchBackend requires -VoiceLocal or -VoiceAll."
    }

    $extras = @()
    if ($includeNim) {
        $extras += "voice"
    }
    if ($includeLocal) {
        $extras += "voice_local"
    }

    $packageNameWithExtras = $PackageName
    if ($extras.Count -gt 0) {
        $packageNameWithExtras = "{0}[{1}]" -f $PackageName, ($extras -join ",")
    }

    if (-not [string]::IsNullOrWhiteSpace($PackagePath)) {
        $packageUri = Convert-PathToFileUri (Resolve-PackagePath $PackagePath)
        return "$packageNameWithExtras @ $packageUri"
    }

    if ($includeNim -and $includeLocal) {
        return "free-claude-code[voice,voice_local] @ $RepoGitUrl"
    }

    if ($includeNim) {
        return "free-claude-code[voice] @ $RepoGitUrl"
    }

    if ($includeLocal) {
        return "free-claude-code[voice_local] @ $RepoGitUrl"
    }

    return $RepoGitUrl
}

function Get-LocalSourceRoot {
    if (-not [string]::IsNullOrWhiteSpace($PackagePath)) {
        return Resolve-PackagePath $PackagePath
    }

    if ([string]::IsNullOrWhiteSpace($PSScriptRoot)) {
        return ""
    }

    $candidate = Split-Path -Parent $PSScriptRoot
    if (Test-Path -LiteralPath (Join-Path $candidate ".env.example") -PathType Leaf) {
        return $candidate
    }

    return ""
}

function Initialize-FreeClaudeCodeConfig {
    $sourceRoot = Get-LocalSourceRoot
    if ([string]::IsNullOrWhiteSpace($sourceRoot)) {
        Write-Host "Local source template was not found; skipping config initialization."
        return
    }

    $templatePath = Join-Path $sourceRoot ".env.example"
    if (-not (Test-Path -LiteralPath $templatePath -PathType Leaf)) {
        Write-Host "Config template was not found at $templatePath; skipping config initialization."
        return
    }

    $configDir = Join-Path $HOME ".fcc"
    $envFile = Join-Path $configDir ".env"
    if (Test-Path -LiteralPath $envFile -PathType Leaf) {
        Write-Host "Config already exists at $envFile; leaving it unchanged."
        return
    }

    Write-Host "+ create $envFile from $templatePath"
    if ($DryRun) {
        return
    }

    New-Item -ItemType Directory -Force -Path $configDir | Out-Null
    Copy-Item -LiteralPath $templatePath -Destination $envFile
}

function New-WindowsShortcut {
    param(
        [string] $ShortcutPath,
        [string] $TargetPath,
        [string] $WorkingDirectory
    )

    Write-Host "+ create shortcut $ShortcutPath -> $TargetPath"
    if ($DryRun) {
        return
    }

    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $ShortcutPath) | Out-Null
    try {
        $shell = New-Object -ComObject WScript.Shell
        $shortcut = $shell.CreateShortcut($ShortcutPath)
        $shortcut.TargetPath = $TargetPath
        $shortcut.WorkingDirectory = $WorkingDirectory
        $shortcut.Description = "Start CrewForge local proxy and Admin UI"
        $shortcut.Save()
    }
    catch {
        Write-Warning "Shortcut could not be created: $($_.Exception.Message)"
    }
}

function Get-ShortcutTarget {
    $sourceRoot = Get-LocalSourceRoot
    if ([string]::IsNullOrWhiteSpace($sourceRoot)) {
        Write-Host "Local source checkout was not found; skipping shortcut."
        return $null
    }

    $targetPath = Join-Path $sourceRoot "START_CREWFORGE.bat"
    if (-not (Test-Path -LiteralPath $targetPath -PathType Leaf)) {
        Write-Host "START_CREWFORGE.bat was not found; skipping shortcut."
        return $null
    }

    return [pscustomobject] @{
        SourceRoot = $sourceRoot
        TargetPath = $targetPath
    }
}

function New-DesktopShortcut {
    $target = Get-ShortcutTarget
    if ($null -eq $target) {
        return
    }

    $desktop = [Environment]::GetFolderPath("Desktop")
    if ([string]::IsNullOrWhiteSpace($desktop)) {
        $desktop = Join-Path $HOME "Desktop"
    }

    $shortcutPath = Join-Path $desktop "CrewForge.lnk"
    New-WindowsShortcut -ShortcutPath $shortcutPath -TargetPath $target.TargetPath -WorkingDirectory $target.SourceRoot
}

function New-StartMenuShortcut {
    $target = Get-ShortcutTarget
    if ($null -eq $target) {
        return
    }

    $startMenu = [Environment]::GetFolderPath("StartMenu")
    if ([string]::IsNullOrWhiteSpace($startMenu)) {
        $startMenu = Join-Path $HOME "AppData\Roaming\Microsoft\Windows\Start Menu"
    }

    $shortcutPath = Join-Path $startMenu "Programs\CrewForge.lnk"
    New-WindowsShortcut -ShortcutPath $shortcutPath -TargetPath $target.TargetPath -WorkingDirectory $target.SourceRoot
}

function Install-FreeClaudeCode {
    $packageSpec = Get-PackageSpec
    $toolArgs = @("tool", "install", "--force")

    if (-not [string]::IsNullOrWhiteSpace($TorchBackend)) {
        $toolArgs += @("--torch-backend", $TorchBackend)
    }

    $toolArgs += $packageSpec
    Invoke-InstallCommand -FilePath "uv" -Arguments $toolArgs
}

if ($Help) {
    Show-Usage
    return
}

if ($RemainingArgs.Count -gt 0) {
    Show-Usage
    throw "Unknown option: $($RemainingArgs -join ' ')"
}

if ((-not [string]::IsNullOrWhiteSpace($TorchBackend)) -and (-not ($VoiceLocal -or $VoiceAll))) {
    throw "-TorchBackend requires -VoiceLocal or -VoiceAll."
}

Write-Step "Installing Claude Code if missing"
Install-ClaudeIfMissing

Write-Step "Installing Codex if missing"
Install-CodexIfMissing

Write-Step "Installing uv if missing, updating if present"
Install-OrUpdateUv

Write-Step "Installing Python $PythonVersion"
Invoke-InstallCommand -FilePath "uv" -Arguments @("python", "install", $PythonVersion)

Write-Step "Installing or updating Free Claude Code"
Install-FreeClaudeCode

if ($InitializeConfig) {
    Write-Step "Initializing local config"
    Initialize-FreeClaudeCodeConfig
}

if ($CreateDesktopShortcut) {
    Write-Step "Creating desktop shortcut"
    New-DesktopShortcut
}

if ($CreateStartMenuShortcut) {
    Write-Step "Creating Start Menu shortcut"
    New-StartMenuShortcut
}

Write-Host ""
Write-Host "CrewForge is installed. Start it with: CREWFORGE.bat, START_CREWFORGE.bat, or fcc-server"
Write-Host "Run Claude Code with: fcc-claude"
Write-Host "Run Codex with: fcc-codex"
if ($CreateDesktopShortcut) {
    Write-Host "Desktop shortcut: CrewForge"
}
if ($CreateStartMenuShortcut) {
    Write-Host "Start Menu shortcut: CrewForge"
}

if ($StartAfterInstall) {
    Write-Step "Starting CrewForge"
    Write-Host "+ fcc-server"
    if (-not $DryRun) {
        & fcc-server
    }
}
