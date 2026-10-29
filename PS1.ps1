param([ValidateSet('start','test','export','logs','status','stop')][string]$Action='start')
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$script:PS1Root = $PSScriptRoot
. "$PSScriptRoot\scripts\windows-control.ps1"
Write-Host "`nPS1 LIVE INTERPRETER - WINDOWS LAN START" -ForegroundColor Cyan
Write-Host 'Docker is auto-started if installed; the launcher may install Docker through winget if missing.'
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    $cli = Join-Path $env:ProgramFiles 'Docker\Docker\resources\bin'
    if (Test-Path (Join-Path $cli 'docker.exe')) { $env:PATH += ';' + $cli }
}
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Write-Host 'Installing Docker Desktop through Windows Package Manager (one-time)...' -ForegroundColor Yellow
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
        throw 'Docker Desktop absent; winget not available. Install Docker Desktop once then run PS1.bat again.'
    }
    & winget install -e --id Docker.DockerDesktop --accept-package-agreements --accept-source-agreements
    if ($LASTEXITCODE -ne 0) { throw 'Docker installation failed. Check the displayed Windows instructions and rerun PS1.bat.' }
    $env:PATH += ';' + (Join-Path $env:ProgramFiles 'Docker\Docker\resources\bin')
}
# Run health probes through cmd.exe to prevent Windows PowerShell 5.1 from
# promoting Docker's temporary stderr connection errors to terminating errors.
# On the first installation the CLI is present before Docker's daemon exists.
function Test-PS1DockerEngine {
    try {
        & cmd.exe /D /C 'docker info 1>NUL 2>NUL' | Out-Null
        return ($LASTEXITCODE -eq 0)
    } catch { return $false }
}
function Test-PS1DockerCompose {
    try {
        & cmd.exe /D /C 'docker compose version 1>NUL 2>NUL' | Out-Null
        return ($LASTEXITCODE -eq 0)
    } catch { return $false }
}
if (-not (Get-Command docker.exe -ErrorAction SilentlyContinue)) {
    throw 'Docker was installed, but docker.exe cannot yet be found. Close and reopen the terminal, or restart Windows if requested, then rerun PS1.bat.'
}
if (-not (Test-PS1DockerEngine)) {
    $desktop = Join-Path $env:ProgramFiles 'Docker\Docker\Docker Desktop.exe'
    if (Test-Path $desktop) {
        Write-Host 'Starting Docker Desktop and waiting for the Linux engine...' -ForegroundColor Yellow
        try {
            # Starting an already-running Docker Desktop is safe; it opens its UI.
            Start-Process -FilePath $desktop -ErrorAction Stop | Out-Null
        } catch {
            Write-Host ('Docker Desktop could not be opened: ' + $_.Exception.Message) -ForegroundColor Yellow
        }
    } else {
        Write-Host ('Docker Desktop executable not found at: ' + $desktop) -ForegroundColor Yellow
    }
    $dockerReady = $false
    for ($i=0; $i -lt 120; $i++) {
        if (Test-PS1DockerEngine) { $dockerReady=$true; break }
        if (($i % 10) -eq 0) {
            Write-Host 'Still waiting for Docker Engine. Approve any Docker Desktop or WSL prompts if shown...' -ForegroundColor DarkYellow
        }
        Start-Sleep -Seconds 2
    }
    if (-not $dockerReady) {
        Write-Host ''
        Write-Host 'Docker Desktop is installed, but its engine has not started.' -ForegroundColor Yellow
        Write-Host 'Check the Docker Desktop window. Accept its license/onboarding prompts, and ensure it is using Linux containers.'
        Write-Host 'If it requests WSL 2, virtualization changes, or a Windows restart, complete that Windows step first.'
        Write-Host 'Then run exactly the SAME PS1.bat again. No reinstall or extra PS1 command is required.'
        throw 'Docker Engine is not ready. The PS1 application was not started.'
    }
}
Write-Host 'Docker Engine is running.' -ForegroundColor Green
if (-not (Test-PS1DockerCompose)) {
    throw 'Docker Engine is running but the Docker Compose plugin is unavailable. In Docker Desktop settings ensure the Linux engine is enabled, then rerun PS1.bat.'
}

$choices = @(Get-NetIPConfiguration | Where-Object {
    $_.IPv4Address -and $_.IPv4DefaultGateway -and $_.NetAdapter.Status -eq 'Up' -and
    $_.NetAdapter.InterfaceDescription -notmatch 'Hyper-V|WSL|VirtualBox|Docker|VMware|Tailscale'
} | ForEach-Object { [PSCustomObject]@{ Name=$_.InterfaceAlias; IP=$_.IPv4Address[0].IPAddress } })
if ($choices.Count -eq 0) { throw 'No active physical adapter IPv4 address with gateway found. Join Wi-Fi first.' }
$wifi = @($choices | Where-Object { $_.Name -match '(?i)wi-?fi|wlan|wireless' })
if ($wifi.Count -gt 0) { $choices = $wifi }
$choice = 0
if ($choices.Count -gt 1) {
    Write-Host "`nMultiple adapters found (pick same network as phone):"
    for ($i=0; $i -lt $choices.Count; $i++) { Write-Host "[$i] $($choices[$i].Name): $($choices[$i].IP)" }
    $entered = Read-Host 'Enter adapter index (usually Wi-Fi; default 0)'
    if ($entered -ne '') { $choice = [int]$entered }
    if ($choice -lt 0 -or $choice -ge $choices.Count) { throw 'Invalid adapter index' }
}
$ip = $choices[$choice].IP
Write-Host "Using adapter: $($choices[$choice].Name) / $ip (phone must be on a reachable LAN)"
$env:PS1_LAN_IP = $ip

if (-not (Test-Path '.env')) {
    function New-Secret([int]$bytes) {
        $b = New-Object byte[] $bytes
        $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
        $rng.GetBytes($b); $rng.Dispose()
        return ([Convert]::ToBase64String($b)).TrimEnd('=').Replace('+','-').Replace('/','_')
    }
    $key = 'PS1' + (New-Secret 12).Replace('-','A').Replace('_','B')
    $secret = New-Secret 36
    $worker = New-Secret 36
    @("LIVEKIT_API_KEY=$key","LIVEKIT_API_SECRET=$secret","INTERNAL_WORKER_KEY=$worker","PS1_DOMAIN=localhost") | Set-Content '.env' -Encoding ASCII
    Write-Host 'Created unique local server keys in .env (never share that file).'
}
# Persist LAN IP so the log/stop launchers and later docker compose calls work.
$envData = Get-Content '.env' -Raw
if ($envData -match '(?m)^PS1_LAN_IP=') {
    $envData = $envData -replace '(?m)^PS1_LAN_IP=.*$', "PS1_LAN_IP=$ip"
} else {
    $envData = $envData.TrimEnd() + "`nPS1_LAN_IP=$ip`n"
}
Set-Content '.env' -Value $envData.TrimEnd() -Encoding ASCII
if ($Action -eq 'stop') { Stop-PS1; exit 0 }
if ($Action -eq 'status') { Show-PS1Health; exit 0 }
if ($Action -eq 'logs') { & docker compose -f compose.lan.yml logs --no-color --tail 200; exit 0 }
if ($Action -eq 'export') { Export-PS1Diagnostics; exit 0 }
# Windows requires approval to change firewall policies; request UAC once.
$rule = Get-NetFirewallRule -DisplayName 'PS1 Live Interpreter LAN HTTPS' -ErrorAction SilentlyContinue
$correctFirewallPort = $false
if ($rule) {
    $portRule = @($rule | Get-NetFirewallPortFilter | Where-Object { $_.LocalPort -eq '8443' })
    $correctFirewallPort = ($portRule.Count -gt 0)
}
if (-not $correctFirewallPort) {
    try {
        Write-Host 'Requesting one-time Windows approval for LAN firewall ports...' -ForegroundColor Yellow
        $helper=Join-Path $PSScriptRoot 'ALLOW_LAN_FIREWALL_ADMIN.ps1'
        $child = Start-Process powershell.exe -ArgumentList @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', ('"' + $helper + '"')) -Wait -Verb RunAs -PassThru
        if ($child.ExitCode -ne 0) { Write-Host 'Firewall permission not granted; mobile access may be blocked.' -ForegroundColor Yellow }
    } catch { Write-Host 'Firewall rules skipped; mobile access may be blocked.' -ForegroundColor Yellow }
}
Write-Host "`nBuilding and starting the server at https://${ip}:8443 ..." -ForegroundColor Yellow
docker compose -f compose.lan.yml up -d --build
if ($LASTEXITCODE -ne 0) { throw 'Docker Compose failed. Use docker compose -f compose.lan.yml logs to diagnose.' }

# Linux-side handshake ensures Caddy has provisioned its internal CA before
# attempting to copy the certificate and add it to Windows CurrentUser trust.
if (-not (Wait-PS1InternalTls $ip)) {
    Save-PS1TlsDiagnostics $ip
    Wait-PS1Health
    Show-PS1Urls $ip
    Show-PS1Menu $ip
    exit 0
}

$certFile = Join-Path $PSScriptRoot 'ps1-local-ca.crt'
Write-Host 'Waiting for local HTTPS certificate creation...'
if (Test-Path $certFile) { Remove-Item $certFile -Force }
$copied = $false
for ($try=0; $try -lt 45; $try++) {
    if (Copy-PS1FromContainer 'web:/data/caddy/pki/authorities/local/root.crt' $certFile) {
        $copied = $true
        break
    }
    Start-Sleep -Seconds 2
}
if ($copied) {
    try {
        $newCert = New-Object System.Security.Cryptography.X509Certificates.X509Certificate2($certFile)
        $known = @(Get-ChildItem 'Cert:\CurrentUser\Root' | Where-Object { $_.Thumbprint -eq $newCert.Thumbprint }).Count -gt 0
        if (-not $known) {
            Import-Certificate -FilePath $certFile -CertStoreLocation 'Cert:\CurrentUser\Root' | Out-Null
            Write-Host 'Trusted the local HTTPS authority for this Windows account.' -ForegroundColor Green
        }
    } catch {
        Write-Host 'Import certificate manually for Windows HTTPS: ' $certFile -ForegroundColor Yellow
    }
} else { Write-Host 'HTTPS certificate was not created yet. Check Caddy logs from menu option 5; you can rerun PS1.bat without rebuilding Docker images.' -ForegroundColor Yellow }

# Probe again only after installing this exact CA; native Schannel probe alone
# has been observed returning 0x80090304 on Windows in this environment.
$httpsOk = Wait-PS1HostTls $ip
Save-PS1TlsDiagnostics $ip
Wait-PS1Health
Show-PS1Urls $ip
if (-not $httpsOk) {
    Show-PS1Menu $ip
    exit 0
}
if ($Action -eq 'test') { Run-PS1Benchmark; exit 0 }
try { Start-Process "https://${ip}:8443" } catch { Write-Host 'Open the laptop URL manually.' }
Show-PS1Menu $ip
