<#
.SYNOPSIS
    Configure and launch the S3NeoProject AI stack on Windows (PowerShell 5.1+ / 7+).

.EXAMPLE
    .\setup.ps1 -Backend ollama -DownloadModel
    .\setup.ps1 -Backend llamacpp -DownloadModel -Gpu
    .\setup.ps1 -Backend llama.cpp -Model my-model.gguf -NoStart
#>
[CmdletBinding()]
param(
    [Alias("b")]
    [string]$Backend = "ollama",

    [Alias("m")]
    [string]$Model = "",

    [switch]$DownloadModel,
    [switch]$Gpu,
    [switch]$NoStart,

    [Alias("h")]
    [switch]$Help
)

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ScriptDir

$DefaultLlamaCppGguf = "Hermes-3-Llama-3.1-8B.Q4_K_M.gguf"
$DefaultLlamaCppUrl = "https://huggingface.co/NousResearch/Hermes-3-Llama-3.1-8B-GGUF/resolve/main/Hermes-3-Llama-3.1-8B.Q4_K_M.gguf"

function Show-Usage {
    @"
Usage: .\setup.ps1 [OPTIONS]

Configure and launch the S3NeoProject AI stack with either Ollama or llama.cpp.

Options:
  -Backend, -b <ollama|llamacpp>    LLM backend to use (default: ollama; also accepts llama.cpp)
  -Model, -m <name_or_gguf>         Model name for Ollama or GGUF filename for llama.cpp
  -DownloadModel                    Download/pull the model during setup
  -Gpu                              Enable NVIDIA GPU passthrough (docker-compose.gpu.yml)
  -NoStart                          Generate .env and prepare directories without starting Docker
  -Help, -h                         Show this help message

Examples:
  .\setup.ps1 -Backend ollama -DownloadModel
  .\setup.ps1 -Backend ollama -DownloadModel -Gpu
  .\setup.ps1 -Backend llamacpp -DownloadModel -Gpu
  .\setup.ps1 -Backend llama.cpp -Model my-model.gguf
"@
}

if ($Help) {
    Show-Usage
    exit 0
}

# Normalize backend name
$BackendLower = $Backend.Trim().ToLowerInvariant()
switch ($BackendLower) {
    "ollama" {
        $LlmBackend = "ollama"
        $ComposeProfiles = "ollama"
    }
    { $_ -in @("llamacpp", "llama.cpp", "llama-cpp") } {
        $LlmBackend = "llamacpp"
        $ComposeProfiles = "llamacpp"
    }
    default {
        Write-Error "Unsupported backend '$Backend'. Choose 'ollama' or 'llamacpp'."
        Show-Usage
        exit 1
    }
}

$EnvPath = Join-Path $ScriptDir ".env"
$EnvExamplePath = Join-Path $ScriptDir ".env.example"
$Utf8NoBom = New-Object System.Text.UTF8Encoding($false)

if (-not (Test-Path $EnvPath)) {
    if (-not (Test-Path $EnvExamplePath)) {
        Write-Error "Missing .env.example in $ScriptDir"
        exit 1
    }
    $ExampleContent = [System.IO.File]::ReadAllText($EnvExamplePath) -replace "`r`n", "`n"
    [System.IO.File]::WriteAllText($EnvPath, $ExampleContent, $Utf8NoBom)
    Write-Host "[*] Created .env from .env.example"
}

function Set-EnvVar {
    param(
        [string]$Key,
        [string]$Value
    )
    $Raw = [System.IO.File]::ReadAllText($EnvPath) -replace "`r`n", "`n"
    $Lines = $Raw -split "`n"
    $Found = $false
    for ($i = 0; $i -lt $Lines.Count; $i++) {
        if ($Lines[$i] -match "^$([regex]::Escape($Key))=") {
            $Lines[$i] = "$Key=$Value"
            $Found = $true
            break
        }
    }
    if (-not $Found) {
        if ($Lines.Count -gt 0 -and $Lines[-1] -eq "") {
            $Lines[$Lines.Count - 1] = "$Key=$Value"
            $Lines += ""
        } else {
            $Lines += "$Key=$Value"
        }
    }
    $Updated = ($Lines -join "`n")
    if (-not $Updated.EndsWith("`n")) {
        $Updated += "`n"
    }
    [System.IO.File]::WriteAllText($EnvPath, $Updated, $Utf8NoBom)
}

function Get-EnvVar {
    param([string]$Key)
    $Lines = ([System.IO.File]::ReadAllText($EnvPath) -replace "`r`n", "`n") -split "`n"
    foreach ($Line in $Lines) {
        if ($Line -match "^$([regex]::Escape($Key))=(.*)$") {
            return $Matches[1].Trim()
        }
    }
    return ""
}

Set-EnvVar -Key "LLM_BACKEND" -Value $LlmBackend
Set-EnvVar -Key "COMPOSE_PROFILES" -Value $ComposeProfiles

if (-not [string]::IsNullOrWhiteSpace($Model)) {
    if ($LlmBackend -eq "ollama") {
        Set-EnvVar -Key "OLLAMA_MODEL" -Value $Model
    } else {
        Set-EnvVar -Key "LLAMACPP_GGUF_FILE" -Value $Model
    }
}

Write-Host "[*] Configured LLM_BACKEND=$LlmBackend (COMPOSE_PROFILES=$ComposeProfiles)"

if ($LlmBackend -eq "llamacpp") {
    $ModelsDir = Join-Path $ScriptDir "models"
    if (-not (Test-Path $ModelsDir)) {
        New-Item -ItemType Directory -Path $ModelsDir | Out-Null
    }

    $GgufFile = if (-not [string]::IsNullOrWhiteSpace($Model)) { $Model } else { Get-EnvVar -Key "LLAMACPP_GGUF_FILE" }
    if ([string]::IsNullOrWhiteSpace($GgufFile)) {
        $GgufFile = $DefaultLlamaCppGguf
    }
    $GgufPath = Join-Path $ModelsDir $GgufFile

    if (-not (Test-Path $GgufPath)) {
        if ($DownloadModel) {
            if ($GgufFile -eq $DefaultLlamaCppGguf) {
                Write-Host "[*] Downloading $GgufFile into .\models\..."
                if (Get-Command curl.exe -ErrorAction SilentlyContinue) {
                    & curl.exe -fL $DefaultLlamaCppUrl -o $GgufPath
                    if ($LASTEXITCODE -ne 0) {
                        Write-Error "Failed to download $GgufFile."
                        exit 1
                    }
                } else {
                    Invoke-WebRequest -Uri $DefaultLlamaCppUrl -OutFile $GgufPath -UseBasicParsing
                }
            } else {
                Write-Error "Automatic download is only configured for default model '$DefaultLlamaCppGguf'. Please place '$GgufFile' into .\models\ manually."
                exit 1
            }
        } else {
            Write-Host "[!] Model file '$GgufPath' not found."
            Write-Host "    Place your .gguf model at '$GgufPath' or re-run with -DownloadModel."
        }
    } else {
        Write-Host "[*] Found llama.cpp model at $GgufPath"
    }
}

if ($NoStart) {
    Write-Host "[+] Setup complete (-NoStart specified)."
    exit 0
}

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Write-Error "Docker CLI not found in PATH. Install Docker Desktop for Windows and ensure it is running."
    exit 1
}

$ComposeArgs = @("compose", "-f", "docker-compose.yml")
if ($Gpu) {
    $ComposeArgs += @("-f", "docker-compose.gpu.yml")
    Write-Host "[*] NVIDIA GPU passthrough enabled (docker-compose.gpu.yml)"
}
$ComposeArgs += @("--profile", $ComposeProfiles, "up", "-d", "--build")

Write-Host "[*] Starting Docker Compose stack (profile: $ComposeProfiles)..."
& docker @ComposeArgs
if ($LASTEXITCODE -ne 0) {
    Write-Error "docker compose failed (exit code $LASTEXITCODE). Ensure Docker Desktop is running."
    exit $LASTEXITCODE
}

if ($LlmBackend -eq "ollama" -and $DownloadModel) {
    Write-Host "[*] Pulling hermes3:8b and creating s3neo-hermes in Ollama..."
    & docker exec s3neo-ollama ollama pull hermes3:8b
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    & docker cp (Join-Path $ScriptDir "server\Modelfile.hermes") s3neo-ollama:/tmp/Modelfile.hermes
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    & docker exec s3neo-ollama ollama create s3neo-hermes -f /tmp/Modelfile.hermes
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

Write-Host "[+] S3NeoProject is running with $LlmBackend!"
Write-Host "    Next: plug in your S3 Neo over USB and run .\android\provision_s3neo.ps1"
