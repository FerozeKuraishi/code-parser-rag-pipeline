"""Explicit, checksum-pinned ANTLR code generation, isolated from repository inputs."""

import argparse
import hashlib
import json
import subprocess
import tempfile
from pathlib import Path

import httpx

COMMIT = "c306207ac870e7c5a95763b518ba3e3a1ca61409"
SOURCES = {
    "PlSqlLexer.g4": "aaddaa2f9d40e10ab71e83a402499ae893aa7f03497a631e5c12f2c4cd1d2567",
    "PlSqlParser.g4": "592733617486cb835e37f6c58a8eb40ab5c9d24d29ce58e193ad16d369563b87",
    "Python3/PlSqlLexerBase.py": "3fd359772c021a2aa3ebe0e66744080cf425ecbc47387f57dbf1cc18a9e05faa",
    "Python3/PlSqlParserBase.py": (
        "b1c301f651f3291aaa0a172225066d660e02ac42b083d9397633aa51d2131aa7"
    ),
}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--java", required=True)
    parser.add_argument("--jar", required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    target = root / "src/kb/parse/_plsql"
    if not target.resolve().is_relative_to(root / "src/kb/parse"):
        raise SystemExit("Generated package target escapes source directory")
    target.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="kb-antlr-") as temporary:
        work = Path(temporary)
        with httpx.Client(follow_redirects=True, timeout=60) as client:
            for name, digest in SOURCES.items():
                response = client.get(
                    f"https://raw.githubusercontent.com/antlr/grammars-v4/{COMMIT}/sql/plsql/{name}"
                )
                response.raise_for_status()
                if hashlib.sha256(response.content).hexdigest() != digest:
                    raise SystemExit("Pinned grammar checksum mismatch")
                text = response.text
                if name.endswith(".g4"):
                    text = (
                        text.replace("this.", "self.").replace("&&", " and ").replace("||", " or ")
                    )
                (work / Path(name).name).write_text(text)
            apache = client.get("https://www.apache.org/licenses/LICENSE-2.0.txt")
            apache.raise_for_status()
            (target / "APACHE-2.0.txt").write_text(apache.text)
            bsd = client.get("https://raw.githubusercontent.com/antlr/antlr4/4.13.2/LICENSE.txt")
            bsd.raise_for_status()
            if (
                hashlib.sha256(bsd.content).hexdigest()
                != "3db1fb3ee79a4b4f9918fc4d0f6133bf18a3cf787f126cd22f8aa9b862281c0c"
            ):
                raise SystemExit("ANTLR license checksum mismatch")
            (target / "ANTLR-LICENSE.txt").write_text(bsd.text)
        subprocess.run(
            [
                args.java,
                "-Xmx1G",
                "-jar",
                args.jar,
                "-Dlanguage=Python3",
                "-visitor",
                "-no-listener",
                "-o",
                str(work / "generated"),
                "PlSqlLexer.g4",
                "PlSqlParser.g4",
            ],
            cwd=work,
            check=True,
            capture_output=True,
            timeout=180,
        )
        for source in list((work / "generated").glob("*.py")) + list(work.glob("*Base.py")):
            text = source.read_text().replace(
                "from PlSqlLexer import PlSqlLexer as _Lexer",
                "from .PlSqlLexer import PlSqlLexer as _Lexer",
            )
            (target / source.name).write_text(text)
        (target / "__init__.py").write_text('"""Pinned generated Oracle PL/SQL parser."""\n')
        notice = (work / "PlSqlLexer.g4").read_text().split("*/", 1)[0] + "*/\n"
        (target / "NOTICE.txt").write_text(
            notice + f"\nGenerated from antlr/grammars-v4 commit {COMMIT}.\n"
            "Local changes: Python predicate transforms and package-relative base imports.\n"
            "Generator/runtime ANTLR 4.13.2. Grammar Apache-2.0; ANTLR BSD-3-Clause.\n"
        )
        manifest = {
            path.name: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(target.glob("*.py"))
        }
        (target / "manifest.json").write_text(
            json.dumps(
                {
                    "commit": COMMIT,
                    "antlr": "4.13.2",
                    "files": manifest,
                },
                sort_keys=True,
                indent=2,
            )
            + "\n"
        )
    print("Pinned PL/SQL Python parser generated; runtime requires no Java or downloads")


if __name__ == "__main__":
    main()
