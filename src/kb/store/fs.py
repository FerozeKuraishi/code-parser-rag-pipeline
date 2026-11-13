"""Atomic local stage files with a shared object-key convention."""

import json
import os
import tempfile
from pathlib import Path, PurePosixPath
from typing import Protocol


class ObjectStore(Protocol):
    def read_json(self, key: str): ...
    def write_json(self, key: str, value) -> None: ...
    def write_jsonl(self, key: str, records) -> None: ...


class FSObjectStore:
    def __init__(self, root: Path):
        self.root = root.resolve()

    def path(self, key: str) -> Path:
        parsed = PurePosixPath(key)
        if parsed.is_absolute() or ".." in parsed.parts or "\\" in key:
            raise ValueError("Unsafe object key")
        target = (self.root / key).resolve()
        if not target.is_relative_to(self.root):
            raise ValueError("Object key escapes store")
        return target

    def _write(self, key: str, text: str):
        target = self.path(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=target.parent, delete=False
            ) as stream:
                temporary = Path(stream.name)
                stream.write(text)
            os.replace(temporary, target)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def write_json(self, key: str, value):
        self._write(key, json.dumps(value, sort_keys=True, ensure_ascii=False) + "\n")

    def read_json(self, key: str):
        return json.loads(self.path(key).read_text(encoding="utf-8"))

    def write_jsonl(self, key: str, records):
        self._write(
            key,
            "".join(
                json.dumps(record, sort_keys=True, ensure_ascii=False) + "\n" for record in records
            ),
        )
