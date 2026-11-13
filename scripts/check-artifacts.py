"""Check current implementation, fixtures and launch inputs without extracting archives."""

import tarfile
import zipfile
from pathlib import Path, PurePosixPath


def require(expected, names, label):
    missing = sorted(expected - names)
    if missing:
        raise SystemExit(f"Missing {label}: " + ", ".join(missing))


def public_files(directory):
    return {
        path
        for path in directory.rglob("*")
        if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc"
    }


def main():
    root = Path(__file__).resolve().parent.parent
    wheel = root / "dist/kb_local-0.1.0-py3-none-any.whl"
    sdist = root / "dist/kb_local-0.1.0.tar.gz"
    with zipfile.ZipFile(wheel) as archive:
        wheel_names = set(archive.namelist())
    with tarfile.open(sdist) as archive:
        source_names = set(archive.getnames())
    forbidden = {".build", ".venv", ".env", "data", "__pycache__", ".git"}
    for name in sorted(wheel_names | source_names):
        path = PurePosixPath(name)
        if (
            path.is_absolute()
            or ".." in path.parts
            or forbidden.intersection(path.parts)
            or path.name.endswith((".local.yaml", ".pyc"))
            or (path.name.startswith(".env.") and path.name != ".env.example")
        ):
            raise SystemExit(f"Unexpected private/generated artifact path: {name}")

    prefixes = {PurePosixPath(name).parts[0] for name in source_names}
    if len(prefixes) != 1:
        raise SystemExit("Source distribution must have exactly one root directory")
    prefix = prefixes.pop() + "/"
    source_names = {name.removeprefix(prefix) for name in source_names}
    modules = {p for p in public_files(root / "src/kb") if p.suffix == ".py"}
    resources = {
        root / "src/kb/parse/_plsql" / name
        for name in ("manifest.json", "NOTICE.txt", "APACHE-2.0.txt", "ANTLR-LICENSE.txt")
    }
    require(
        {p.relative_to(root / "src").as_posix() for p in modules | resources},
        wheel_names,
        "wheel implementation",
    )
    source_required = modules | resources
    for directory in ("sql", "tests/fixtures", "corpus"):
        source_required |= public_files(root / directory)
    source_required |= {
        root / name
        for name in (
            "config/kb.yaml",
            "config/gitleaks.toml",
            "uv.lock",
            "eval/golden.yaml",
            "eval/corpus-lock.yaml",
            "Dockerfile",
            "docker-compose.yml",
            ".dockerignore",
            ".mcp.json",
            ".vscode/mcp.json",
            ".gitattributes",
            ".env.example",
            "scripts/kb-wsl.sh",
            "scripts/local-mcp-agent.py",
        )
    }
    require(
        {p.relative_to(root).as_posix() for p in source_required},
        source_names,
        "source distribution inputs",
    )
    migrations = len(list((root / "sql").glob("[0-9]*.sql")))
    print(
        f"Artifacts verified: {len(modules)} modules, {migrations} migrations; "
        f"wheel {wheel.stat().st_size} bytes, "
        f"sdist {sdist.stat().st_size} bytes"
    )


if __name__ == "__main__":
    main()
