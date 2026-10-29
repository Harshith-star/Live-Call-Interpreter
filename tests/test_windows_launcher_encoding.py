"""Guard against Windows PowerShell 5.1 BOMless UTF-8 script corruption.

Windows PowerShell 5.1 can decode a BOMless UTF-8 script using the system
ANSI codepage; an em dash in double-quoted text can then produce a stray
smart quote and an unterminated-string ParserError.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_launcher_is_windows_powershell_compatible():
    for rel in (
        'PS1.ps1',
        'ALLOW_LAN_FIREWALL_ADMIN.ps1',
        'scripts/windows-control.ps1',
    ):
        raw = (ROOT / rel).read_bytes()
        assert raw.startswith(b'\xef\xbb\xbf'), f'{rel}: missing UTF-8 BOM'
        source = raw.decode('utf-8-sig')
        assert source.isascii(), f'{rel}: non-ASCII source can break legacy decoding'
        assert '\r\n' in source, f'{rel}: expected Windows line endings'


def test_one_command_launcher_still_targets_main_script():
    batch = (ROOT / 'PS1.bat').read_text(encoding='ascii')
    assert 'powershell.exe -NoProfile -ExecutionPolicy Bypass -File' in batch
    assert 'PS1.ps1' in batch
    source = (ROOT / 'PS1.ps1').read_text(encoding='utf-8-sig')
    assert 'Show-PS1Menu $ip' in source
    assert 'try { Start-Process "https://${ip}:8443" }' in source
