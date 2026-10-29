"""Independently diagnose a local TLS listener from the PS1 API Linux container.

Trust verification is intentionally disabled *only* in this diagnostic handshake.
Browser access still requires trusting PS1's local CA. No secrets are printed.
"""
import argparse
import json
import socket
import ssl


def probe(target: str, ip: str, port: int, timeout: float = 5.0) -> dict:
    result = {"ok": False, "target": target, "port": port, "http_status": None, "tls": False}
    try:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        with socket.create_connection((target, port), timeout=timeout) as sock:
            with ctx.wrap_socket(sock, server_hostname=ip) as tls:
                result["tls"] = True
                result["tls_version"] = tls.version()
                tls.settimeout(timeout)
                tls.sendall((f"GET / HTTP/1.1\r\nHost: {ip}\r\nConnection: close\r\n\r\n").encode("ascii"))
                first = tls.recv(4096).decode("latin1", errors="replace").split("\r\n", 1)[0]
                result["http_status"] = first
                result["ok"] = first.startswith("HTTP/") and " 200 " in first
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--ip', required=True)
    parser.add_argument('--target', choices=('web', 'host.docker.internal'), required=True)
    parser.add_argument('--port', required=True, type=int)
    args = parser.parse_args()
    result = probe(args.target, args.ip, args.port)
    print(json.dumps(result))
    return 0 if result['ok'] else 2


if __name__ == '__main__':
    raise SystemExit(main())
