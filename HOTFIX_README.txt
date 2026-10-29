PS1 HTTPS + WEBRTC ROUTING FIX 2026-10-28

If the app shows ERR_SSL_PROTOCOL_ERROR at your laptop IP:
1. Extract PS1_HTTPS_LIVEKIT_HOTFIX.zip into THE SAME folder as the existing PS1.bat.
2. Allow Windows to replace files. Keep the existing .env; do not clear Docker data.
3. Double-click PS1.bat. This is the only command.

The launcher now verifies an actual TLS page fetch and reports Caddy errors before opening the browser. It fixes the LiveKit WebSocket route, too.

If the launcher prints HTTPS preflight failure, share only its diagnostic messages (including web/Caddy logs), not your .env file.
If HTTPS works on 127.0.0.1 but not your Wi-Fi IP, check for VPN/adapter selection. Phone and laptop must be on a LAN permitting device-to-device communication.
Your existing images, models, and saved metrics should remain in place when applying this patch to the same folder.
