"""Select Linux storage for runtime data and scanner without moving shared source."""

import shutil
import sys
from pathlib import Path


def main():
    if sys.platform != "linux":
        raise SystemExit("Run this helper inside WSL/Linux")
    project = Path(__file__).resolve().parent.parent
    runtime = Path.home() / ".local/share/kb-local"
    tools = runtime / "tools"
    tools.mkdir(parents=True, exist_ok=True)
    scanner = tools / "gitleaks"
    shutil.copyfile(project / ".build/tools/gitleaks", scanner)
    scanner.chmod(0o755)
    path = project / ".env"
    lines = path.read_text().splitlines() if path.exists() else []
    for key, value in {
        "KB_GITLEAKS_PATH": str(scanner),
        "KB_DATA_ROOT": str(runtime / "data"),
    }.items():
        lines = [line for line in lines if not line.startswith(key + "=")]
        lines.append(f"{key}={value}")
    path.write_text("\n".join(lines) + "\n")
    print(f"Runtime storage configured under {runtime}; existing database settings preserved")


if __name__ == "__main__":
    main()
