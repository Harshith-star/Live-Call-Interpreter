"""Generate local-only secrets; existing .env remains unchanged."""
import os
import secrets
from pathlib import Path

root = Path(__file__).resolve().parents[1]
f = root / '.env'
if f.exists():
    data = dict(line.split('=', 1) for line in f.read_text().splitlines() if line and '=' in line and not line.startswith('#'))
else:
    data = {}
    data['LIVEKIT_API_KEY'] = 'PS1' + secrets.token_hex(8)
    data['LIVEKIT_API_SECRET'] = secrets.token_urlsafe(40)
    data['INTERNAL_WORKER_KEY'] = secrets.token_urlsafe(40)
    data['PS1_DOMAIN'] = 'CHANGE_ME.example.com'
    f.write_text(''.join(f'{k}={v}\n' for k,v in data.items()))
    os.chmod(f, 0o600)
    print('Created .env. Set PS1_DOMAIN before production startup.')
path = root / 'deploy' / 'livekit.yaml'
path.write_text(f'''port: 7880
log_level: info
rtc:
  tcp_port: 7881
  port_range_start: 50000
  port_range_end: 50020
  use_external_ip: true
keys:
  {data["LIVEKIT_API_KEY"]}: {data["LIVEKIT_API_SECRET"]}
''')
try:
    os.chmod(path, 0o600)
except OSError:
    pass
print('LiveKit config prepared. Do not commit .env or deploy/livekit.yaml.')
