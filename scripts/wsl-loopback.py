"""Temporary loopback-only WSL NAT bridge; no Windows firewall/settings changes.

Requires Windows interop. Only the fixed project Postgres and Ollama ports are bridged.
Run in foreground: python scripts/wsl-loopback.py. Stop with Ctrl-C.
Use mirrored networking instead when available. No request contents are logged.
"""

import os
import shutil
import socketserver
import subprocess
import threading
from pathlib import Path


class Bridge(socketserver.BaseRequestHandler):
    def handle(self):
        process = subprocess.Popen(
            [
                self.server.powershell,
                "-NoLogo",
                "-NoProfile",
                "-NonInteractive",
                "-File",
                self.server.script,
                "-Port",
                str(self.server.target_port),
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )

        def upstream():
            try:
                while data := self.request.recv(65536):
                    process.stdin.write(data)
                    process.stdin.flush()
            except (OSError, ValueError):
                pass
            finally:
                try:
                    process.stdin.close()
                except OSError:
                    pass

        thread = threading.Thread(target=upstream, daemon=True)
        thread.start()
        try:
            while data := os.read(process.stdout.fileno(), 65536):
                self.request.sendall(data)
        except OSError:
            pass
        finally:
            self.request.close()
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            process.stdout.close()


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def main():
    powershell = shutil.which("powershell.exe")
    if not powershell:
        raise SystemExit("Windows PowerShell interop is required for the NAT bridge")
    script = subprocess.check_output(
        ["wslpath", "-w", str(Path(__file__).with_name("windows-loopback.ps1").resolve())],
        text=True,
    ).strip()
    servers = []
    try:
        for port, target in ((15432, 5432), (11434, 11434)):
            server = Server(("127.0.0.1", port), Bridge)
            server.powershell = powershell
            server.script = script
            server.target_port = target
            servers.append(server)
        for server in servers:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            print(
                f"Bridging WSL 127.0.0.1:{server.server_address[1]} "
                f"to Windows 127.0.0.1:{server.target_port}",
                flush=True,
            )
        threading.Event().wait()
    except KeyboardInterrupt:
        pass
    finally:
        for server in servers:
            server.server_close()


if __name__ == "__main__":
    main()
