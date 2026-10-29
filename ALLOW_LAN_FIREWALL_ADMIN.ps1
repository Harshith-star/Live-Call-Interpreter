# Run with admin rights. Only admits local-subnet traffic to the PS1 ports.
# This is not needed if firewall already allows inbound Docker ports.
# Explicitly limited to LocalSubnet - do not expose these ports to the public internet.
#Requires -RunAsAdministrator
$prefix='PS1 Live Interpreter LAN'
Get-NetFirewallRule -DisplayName "$prefix*" -ErrorAction SilentlyContinue | Remove-NetFirewallRule
New-NetFirewallRule -DisplayName "$prefix HTTPS" -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8443 -RemoteAddress LocalSubnet | Out-Null
New-NetFirewallRule -DisplayName "$prefix certificate" -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8080 -RemoteAddress LocalSubnet | Out-Null
New-NetFirewallRule -DisplayName "$prefix ICE TCP" -Direction Inbound -Action Allow -Protocol TCP -LocalPort 7881 -RemoteAddress LocalSubnet | Out-Null
New-NetFirewallRule -DisplayName "$prefix WebRTC UDP" -Direction Inbound -Action Allow -Protocol UDP -LocalPort 50000-50020 -RemoteAddress LocalSubnet | Out-Null
Write-Host 'PS1 LAN firewall rules installed for local subnet only.' -ForegroundColor Green
