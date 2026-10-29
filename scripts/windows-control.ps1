# Sourced by PS1.ps1. End users never have to run this file.
# Docker Compose cp writes normal copy-progress messages to stderr.
# Windows PowerShell 5.1 with ErrorActionPreference=Stop can mistake those
# successful messages for terminating NativeCommandError failures.
# Run the copy inside cmd.exe, suppress progress, and check both exit code
# and file contents. This works when paths contain spaces.
function Copy-PS1FromContainer([string]$source, [string]$destination) {
    if (-not $source -or -not $destination) { return $false }
    $cmdLine = 'docker compose -f compose.lan.yml cp "' + $source + '" "' + $destination + '" 1>NUL 2>NUL'
    try {
        & cmd.exe /D /C $cmdLine | Out-Null
        if ($LASTEXITCODE -ne 0) { return $false }
        if (-not (Test-Path -LiteralPath $destination -PathType Leaf)) { return $false }
        return ((Get-Item -LiteralPath $destination).Length -gt 0)
    } catch { return $false }
}


# Probe the real Windows host-to-Docker TLS path, not just the internal API.
# Docker can say "Started" even when the Caddy container has exited or is
# restarting. Run curl through Start-Process so Windows PowerShell 5.1 does not
# terminate on expected curl stderr. -k is used only to distinguish a broken
# TLS handshake from an untrusted *local* root; normal browser access still
# requires the legitimate CA from this instance.
# Docker commands can emit expected stderr while probing. Capture through
# Start-Process and inspect JSON, rather than allowing PowerShell 5.1 to abort.
function Get-PS1LinuxTlsStatus([string]$ip, [string]$target, [int]$port) {
    $result = [PSCustomObject]@{ Ok=$false; Code=''; Error=''; ExitCode=-1; TLS=$false }
    $tag=[guid]::NewGuid().ToString('N')
    $stdout=Join-Path $env:TEMP ("ps1-linux-$tag.out")
    $stderr=Join-Path $env:TEMP ("ps1-linux-$tag.err")
    $argsText="compose -f compose.lan.yml exec -T api python -m backend.https_probe --ip $ip --target $target --port $port"
    try {
        $proc=Start-Process -FilePath 'docker.exe' -ArgumentList $argsText -Wait -NoNewWindow -PassThru -RedirectStandardOutput $stdout -RedirectStandardError $stderr -ErrorAction Stop
        $result.ExitCode=$proc.ExitCode
        if (Test-Path $stdout) {
            $raw=(Get-Content -LiteralPath $stdout -Raw -ErrorAction SilentlyContinue).Trim()
            if ($raw) {
                $obj=$raw | ConvertFrom-Json
                $result.Ok=([bool]$obj.ok)
                $result.Code=[string]$obj.http_status
                $result.TLS=[bool]$obj.tls
                if ($obj.error) { $result.Error=[string]$obj.error }
            }
        }
        if (-not $result.Ok -and -not $result.Error -and (Test-Path $stderr)) {
            $result.Error=(Get-Content -LiteralPath $stderr -Raw -ErrorAction SilentlyContinue).Trim()
        }
    } catch { $result.Error=$_.Exception.Message }
    finally { Remove-Item -LiteralPath $stdout,$stderr -Force -ErrorAction SilentlyContinue }
    return $result
}

# Windows curl uses Schannel, which can reject a local certificate or fail
# independently of the Caddy server. It must not be our only HTTPS check.
function Get-PS1WindowsTlsStatus([string]$address, [int]$port) {
    $result = [PSCustomObject]@{ Ok=$false; Code=''; Error=''; ExitCode=-1 }
    $tag=[guid]::NewGuid().ToString('N')
    $stdout=Join-Path $env:TEMP ("ps1-win-$tag.out")
    $stderr=Join-Path $env:TEMP ("ps1-win-$tag.err")
    $curlArgs='--noproxy "*" --insecure --silent --show-error --connect-timeout 4 --max-time 9 --output NUL --write-out "%{http_code}" "https://' + $address + ':' + $port + '/"'
    try {
        $proc=Start-Process -FilePath 'curl.exe' -ArgumentList $curlArgs -Wait -NoNewWindow -PassThru -RedirectStandardOutput $stdout -RedirectStandardError $stderr -ErrorAction Stop
        $result.ExitCode=$proc.ExitCode
        if (Test-Path $stdout) { $result.Code=(Get-Content -LiteralPath $stdout -Raw -ErrorAction SilentlyContinue).Trim() }
        if (Test-Path $stderr) { $result.Error=(Get-Content -LiteralPath $stderr -Raw -ErrorAction SilentlyContinue).Trim() }
        $result.Ok=($result.ExitCode -eq 0 -and $result.Code -eq '200')
    } catch { $result.Error=$_.Exception.Message }
    finally { Remove-Item -LiteralPath $stdout,$stderr -Force -ErrorAction SilentlyContinue }
    return $result
}

function Show-PS1WebFailureDetails([string]$address) {
    Write-Host ''
    Write-Host 'TLS not ready. Browser launch held to avoid misleading errors.' -ForegroundColor Yellow
    Write-Host "Selected LAN address: $address"
    Write-Host 'Actual running containers:' -ForegroundColor Yellow
    try { & cmd.exe /D /C 'docker compose -f compose.lan.yml ps' } catch {}
    Write-Host 'Actual Caddy container log tail (not the config validation output):' -ForegroundColor Yellow
    try { & cmd.exe /D /C 'docker compose -f compose.lan.yml logs --no-color --tail 60 web' } catch {}
    Write-Host 'Keep the existing images, database and model volume. Rerun PS1.bat after a repair.'
}

function Wait-PS1InternalTls([string]$address) {
    Write-Host 'Probing HTTPS inside Docker with independent Linux TLS...' -ForegroundColor Cyan
    for ($attempt=0; $attempt -lt 15; $attempt++) {
        $r=Get-PS1LinuxTlsStatus $address 'web' 443
        if ($r.Ok) {
            Write-Host ('Caddy HTTPS valid inside Docker: ' + $r.Code) -ForegroundColor Green
            return $true
        }
        if ($attempt -lt 14) { Start-Sleep -Seconds 2 }
    }
    Write-Host ('Internal HTTPS failed: ' + $r.Error + ' (' + $r.Code + ')') -ForegroundColor Red
    Show-PS1WebFailureDetails $address
    return $false
}

function Wait-PS1HostTls([string]$address) {
    Write-Host "Checking published HTTPS on https://${address}:8443 ..." -ForegroundColor Cyan
    # This probe reaches the Windows-published port from the Linux container,
    # bypassing Schannel. Port 8443 avoids possible Windows port 443 collisions.
    $hostCheck=Get-PS1LinuxTlsStatus $address 'host.docker.internal' 8443
    if ($hostCheck.Ok) { Write-Host 'Host port 8443 passed Linux TLS probe.' -ForegroundColor Green }
    else { Write-Host ('Host-gateway probe: ' + $hostCheck.Error + ' ' + $hostCheck.Code) -ForegroundColor Yellow }
    # After we have installed our exact local CA into the CurrentUser store,
    # retry host-native TLS. If Schannel still fails, Linux test distinguishes
    # Schannel problems from a broken Caddy certificate.
    $winCheck=Get-PS1WindowsTlsStatus $address 8443
    if ($winCheck.Ok) {
        Write-Host 'Windows HTTPS handshake passed on port 8443.' -ForegroundColor Green
        return $true
    }
    Write-Host ('Windows curl reported: ' + $winCheck.Error) -ForegroundColor Yellow
    if ($hostCheck.Ok) {
        Write-Host 'The Linux HTTPS probe succeeded, but Windows Schannel failed.' -ForegroundColor Yellow
        Write-Host 'Trying the browser is reasonable now that the local CA is trusted. If it fails, send the TLS_DIAGNOSTICS.txt output.' -ForegroundColor Yellow
        return $true
    }
    Show-PS1WebFailureDetails $address
    return $false
}

function Save-PS1TlsDiagnostics([string]$address) {
    $dest=Join-Path $script:PS1Root 'TLS_DIAGNOSTICS.txt'
    $internal=Get-PS1LinuxTlsStatus $address 'web' 443
    $gateway=Get-PS1LinuxTlsStatus $address 'host.docker.internal' 8443
    $windows=Get-PS1WindowsTlsStatus $address 8443
    @(
        'PS1 TLS DIAGNOSTICS (no credentials)',
        ('Selected LAN IP: ' + $address),
        ('Internal Caddy: OK=' + $internal.Ok + ' TLS=' + $internal.TLS + ' Status=' + $internal.Code + ' Error=' + $internal.Error),
        ('Published 8443 via Linux: OK=' + $gateway.Ok + ' TLS=' + $gateway.TLS + ' Status=' + $gateway.Code + ' Error=' + $gateway.Error),
        ('Windows Schannel: OK=' + $windows.Ok + ' Exit=' + $windows.ExitCode + ' HTTP=' + $windows.Code + ' Error=' + $windows.Error),
        'The Caddy validate command is not evidence of a running server shutdown.'
    ) | Set-Content -LiteralPath $dest -Encoding UTF8
    Write-Host ("Saved diagnostic summary: " + $dest)
}

function Get-PS1Health {
    try {
        $out = & docker compose -f compose.lan.yml exec -T api python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/api/health',timeout=3).read().decode())" 2>$null
        if ($LASTEXITCODE -eq 0) { return ($out | Out-String | ConvertFrom-Json) }
    } catch {}
    return $null
}
function Wait-PS1Health {
    Write-Host "`nChecking server API (speech models may still be downloading)..." -ForegroundColor Cyan
    for ($i=0; $i -lt 50; $i++) {
        $h = Get-PS1Health
        if ($null -ne $h -and $h.ok) {
            Write-Host "API healthy. Speech worker status: $($h.ai_status)" -ForegroundColor Green
            return
        }
        Start-Sleep -Seconds 2
    }
    Write-Host 'API has not become healthy yet; see logs in the control menu.' -ForegroundColor Yellow
}
function Run-PS1Benchmark {
    Write-Host "`nPS1: 120-FLEURS-phrase, 2-call browser benchmark" -ForegroundColor Cyan
    $h = Get-PS1Health
    if ($null -eq $h -or $h.ai_status -ne 'ready') {
        Write-Host 'AI not ready. Check worker logs until ai_status=ready, then rerun the menu option.' -ForegroundColor Yellow
        return
    }
    New-Item -ItemType Directory -Path 'results' -Force | Out-Null
    New-Item -ItemType Directory -Path 'benchmark-fixtures' -Force | Out-Null
    Write-Host 'The first run automatically downloads a browser container and the FLEURS samples.'
    & docker compose -f compose.lan.yml --profile benchmark run --rm --build benchmark
    if ($LASTEXITCODE -ne 0) {
        Write-Host 'Benchmark failed/incomplete. No latency pass is claimed. Inspect logs and JSONL.' -ForegroundColor Yellow
        return
    }
    $summary = Join-Path $script:PS1Root 'results\browser_trace_summary.json'
    Write-Host "Trace and summary saved in $script:PS1Root\results" -ForegroundColor Green
    if (Test-Path $summary) { Get-Content $summary | Write-Host }
}
function Export-PS1Diagnostics {
    Write-Host "`nSaving service logs, SQLite and available benchmark traces..." -ForegroundColor Cyan
    $dest = Join-Path $script:PS1Root ('results\support_' + (Get-Date -Format 'yyyyMMdd_HHmmss'))
    New-Item -ItemType Directory -Force -Path $dest | Out-Null
    & docker compose -f compose.lan.yml logs --no-color --tail 600 2>&1 | Out-File -Encoding UTF8 (Join-Path $dest 'service-logs.txt')
    try {
        & docker compose -f compose.lan.yml exec -T api python -c "import sqlite3; sqlite3.connect('/data/ps1.sqlite').backup(sqlite3.connect('/data/ps1-export.sqlite'))" | Out-Null
        if ($LASTEXITCODE -eq 0) {
            if (-not (Copy-PS1FromContainer 'api:/data/ps1-export.sqlite' (Join-Path $dest 'ps1.sqlite'))) {
                Write-Host 'SQLite copy unavailable; remaining diagnostic logs were saved.' -ForegroundColor Yellow
            }
        }
    } catch { Write-Host 'SQLite backup unavailable; logs were still saved.' -ForegroundColor Yellow }
    foreach ($name in @('browser_trace.jsonl', 'browser_trace_summary.json')) {
        $src = Join-Path 'results' $name
        if (Test-Path $src) { Copy-Item $src -Destination $dest }
    }
    $file = "$dest.zip"
    Compress-Archive -Path "$dest\*" -DestinationPath $file -Force
    Write-Host "Saved $file" -ForegroundColor Green
    Write-Host 'Contains potentially sensitive call/session data. Review before sharing.' -ForegroundColor Yellow
}
function Stop-PS1 {
    & docker compose -f compose.lan.yml down
    if ($LASTEXITCODE -ne 0) { throw 'Could not stop server.' }
    Write-Host 'Server stopped. Recorded metrics and downloaded models remain saved.' -ForegroundColor Green
}
function Show-PS1Health {
    $h = Get-PS1Health
    if ($null -eq $h) { Write-Host 'API not healthy yet.' -ForegroundColor Yellow }
    else { $h | ConvertTo-Json | Write-Host }
    & docker compose -f compose.lan.yml ps
}
function Show-PS1Urls([string]$ip) {
    Write-Host "`nLaptop call application: https://${ip}:8443" -ForegroundColor Green
    Write-Host "Android phone setup:    http://${ip}:8080" -ForegroundColor Green
    Write-Host 'On Android, visit setup page, download YOUR laptop CA, trust it in Settings, then open HTTPS call app.'
    Write-Host 'A Windows command cannot silently install a trusted certificate on Android.' -ForegroundColor Yellow
}
function Show-PS1Menu([string]$ip) {
    while ($true) {
        Write-Host "`n========== PS1 SINGLE-COMMAND CONTROL ========== " -ForegroundColor Cyan
        Write-Host '1  Open call in laptop browser'
        Write-Host '2  Run full automated 120-phrase, 2-call benchmark'
        Write-Host '3  Check current API + AI model health'
        Write-Host '4  Save complete latency/logs/SQLite diagnostics ZIP'
        Write-Host '5  View server logs'
        Write-Host '6  Show Android setup address'
        Write-Host '7  Stop PS1 server (do not delete data)'
        Write-Host '0  Close menu but leave server running'
        $choice = Read-Host 'Select'
        switch ($choice) {
            '1' { Start-Process "https://${ip}:8443" }
            '2' { Run-PS1Benchmark }
            '3' { Show-PS1Health }
            '4' { Export-PS1Diagnostics }
            '5' { & docker compose -f compose.lan.yml logs --no-color --tail 120 web api worker livekit }
            '6' { Show-PS1Urls $ip }
            '7' { Stop-PS1; return }
            '0' { Write-Host 'PS1 stays running until you stop it.'; return }
            default { Write-Host 'Choose 0 through 7.' }
        }
    }
}
