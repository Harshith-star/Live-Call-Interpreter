PS1 HTTPS FIX - IMPORTANT

Replace only the files in your EXISTING PS1_ONE_COMMAND_WINDOWS_DOCKER_READY folder.
Do NOT delete .env or any Docker volume.

Double-click PS1.bat. This still is the only command.

The new call URL is HTTPS://YOUR_LAPTOP_IP:8443 (not the old :443 URL).
The phone setup page stays HTTP://YOUR_LAPTOP_IP:8080.

How it works:
- Uses published port 8443 instead of Windows port 443.
- Checks Caddy TLS in the Linux Docker network first.
- Copies and trusts the specific local CA before Windows TLS checks.
- Gives separate host and Schannel diagnostics.
- Saves TLS_DIAGNOSTICS.txt in the same PS1 directory.

After the site works on laptop, open the same 8443 HTTPS address on the phone.
A phone CA trust approval is still required. Only trust a CA from your own server.

No AI models or backend database volumes are deleted.

This is a targeted transport repair, not proof of a completed call or benchmark.
