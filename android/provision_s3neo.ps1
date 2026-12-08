<#
.SYNOPSIS
    Provision a USB-connected Samsung Galaxy S3 Neo (GT-I9301I) from Windows PowerShell.

.EXAMPLE
    .\android\provision_s3neo.ps1
    .\android\provision_s3neo.ps1 -ServerPort 8000 -OpenVoiceUIPort 5001
#>
[CmdletBinding()]
param(
    [int]$ServerPort = 0,
    [int]$OpenVoiceUIPort = 0
)

$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$EnvPath = Join-Path $RepoRoot ".env"

function Get-EnvPort {
    param(
        [string]$Key,
        [int]$DefaultPort
    )
    if (Test-Path $EnvPath) {
        $Lines = ([System.IO.File]::ReadAllText($EnvPath) -replace "`r`n", "`n") -split "`n"
        foreach ($Line in $Lines) {
            if ($Line -match "^$([regex]::Escape($Key))=(\d+)\s*$") {
                return [int]$Matches[1]
            }
        }
    }
    return $DefaultPort
}

if ($ServerPort -le 0) {
    $ServerPort = Get-EnvPort -Key "SERVER_PORT" -DefaultPort 8000
}
if ($OpenVoiceUIPort -le 0) {
    $OpenVoiceUIPort = Get-EnvPort -Key "OPENVOICEUI_PORT" -DefaultPort 5001
}

if (-not (Get-Command adb -ErrorAction SilentlyContinue)) {
    Write-Error @"
'adb' was not found in PATH.
Install Android Platform Tools on Windows with:
  winget install Google.PlatformTools
Then restart PowerShell and re-run this script.
"@
    exit 1
}

Write-Host "[*] Checking ADB connection to Samsung Galaxy S3 Neo (GT-I9301I)..."
& adb wait-for-device
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "[*] Setting up ADB reverse port forwarding (tcp:$ServerPort and tcp:$OpenVoiceUIPort)..."
& adb reverse "tcp:$ServerPort" "tcp:$ServerPort"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

& adb reverse "tcp:$OpenVoiceUIPort" "tcp:$OpenVoiceUIPort"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "[*] Keeping screen awake while plugged into USB..."
& adb shell svc power stayon usb
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

try {
    $Health = Invoke-WebRequest -Uri "http://127.0.0.1:$ServerPort/health" -UseBasicParsing -TimeoutSec 3
    if ($Health.StatusCode -eq 200) {
        Write-Host "[*] Host server is healthy on http://127.0.0.1:$ServerPort"
    }
} catch {
    Write-Warning "Host server did not respond yet on http://127.0.0.1:$ServerPort/health. On first boot, Whisper may still be downloading (check: docker logs -f s3neo-voice-server)."
}

$TargetUrl = "http://127.0.0.1:$ServerPort"
Write-Host "[*] Launching AI Companion Face ($TargetUrl)..."
& adb shell am start -a android.intent.action.VIEW -d $TargetUrl
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "[+] S3 Neo provisioned! Tap the screen to talk to Hermes."
