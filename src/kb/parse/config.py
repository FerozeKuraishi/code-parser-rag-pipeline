"""Profile-scoped YAML/properties groups, corrected from the local-worker draft."""

import json
import re
from collections import Counter
from collections.abc import Mapping
from io import StringIO
from pathlib import PurePosixPath

from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap
from ruamel.yaml.error import YAMLError

from kb.parse.common import ChunkBuilder, canonical_source, excluded

SEPARATOR = re.compile(r"^(?:---|\.\.\.)(?:\s+#.*)?\s*$")


def _filename_profile(path):
    stem = PurePosixPath(path).stem
    return (
        stem[len("application-") :] or "default" if stem.startswith("application-") else "default"
    )


def _lookup(doc, *keys):
    value = doc
    for key in keys:
        value = value.get(key) if isinstance(value, Mapping) else None
    return value


def _unescape(value):
    result, index = [], 0
    escapes = {"t": "\t", "r": "\r", "n": "\n", "f": "\f"}
    while index < len(value):
        char = value[index]
        index += 1
        if char != "\\":
            result.append(char)
            continue
        if index == len(value):
            raise ValueError("Unterminated properties escape")
        char = value[index]
        index += 1
        if char == "u":
            digits = value[index : index + 4]
            if len(digits) != 4 or not re.fullmatch(r"[0-9a-fA-F]{4}", digits):
                raise ValueError("Invalid properties Unicode escape")
            result.append(chr(int(digits, 16)))
            index += 4
        else:
            result.append(escapes.get(char, char))
    # Java properties stores UTF-16 code units; join valid escaped surrogate pairs.
    return "".join(result).encode("utf-16-le", "surrogatepass").decode("utf-16-le")


def _property_pair(text):
    text = text.lstrip(" \t\f")
    index, escaped = 0, False
    while index < len(text):
        char = text[index]
        if not escaped and char in "=:\t \f":
            break
        escaped = not escaped if char == "\\" else False
        index += 1
    raw_key, rest = text[:index], text[index:]
    rest = rest.lstrip(" \t\f")
    if rest.startswith(("=", ":")):
        rest = rest[1:]
    key, value = _unescape(raw_key), _unescape(rest.lstrip(" \t\f"))
    if not key:
        raise ValueError("Empty properties key")
    return key, value


class ConfigChunker:
    version = 1

    def __init__(self, settings=None, *, branch="main", groups=None):
        self.builder = ChunkBuilder(settings, branch=branch, groups=groups, version=self.version)

    def matches(self, path):
        return str(path).lower().endswith((".yml", ".yaml", ".properties")) and not excluded(path)

    def _make(self, repo, path, sha, lines, profile, prefix, start, end, canonical, parts):
        key = f"config:{repo}:{profile}:{prefix}"
        parts[key] += 1
        return self.builder.make(
            repo,
            path,
            sha,
            nkey=key,
            kind="key_prefix",
            content="\n".join(lines[start:end]),
            start_line=start + 1,
            end_line=end,
            source_type="config",
            language="Properties" if path.endswith(".properties") else "YAML",
            part=parts[key],
            canonical=canonical,
        )

    def parse(self, repo, path, text, sha):
        path = str(path)
        if not self.matches(path) or excluded(path, text):
            return [], []
        if len(text) > 2_000_000:
            raise ValueError("Configuration file exceeds the input limit")
        if path.lower().endswith(".properties"):
            return self._properties(repo, path, text, sha), []
        yaml = YAML(typ="rt")
        yaml.allow_duplicate_keys = False
        yaml.preserve_quotes = True
        try:
            documents = list(yaml.load_all(text))
        except (YAMLError, RecursionError):
            raise ValueError("Invalid configuration YAML") from None
        lines, chunks, parts = text.splitlines(), [], Counter()
        nonempty = [doc for doc in documents if doc is not None]
        if any(not isinstance(doc, Mapping) for doc in nonempty):
            raise ValueError("Configuration YAML document must be a mapping")
        for document_index, doc in enumerate(nonempty):
            if getattr(doc, "merge", None):
                raise ValueError("Top-level YAML merge keys require explicit configuration keys")
            profile = _lookup(doc, "spring", "config", "activate", "on-profile")
            if profile is None:
                profile = doc.get("spring.config.activate.on-profile")
            legacy = _lookup(doc, "spring", "profiles") or doc.get("spring.profiles")
            if profile is None and isinstance(legacy, str):
                profile = legacy
            if profile is not None and not isinstance(profile, str):
                raise ValueError("Configuration profile selector must be a string")
            profile = profile or _filename_profile(path)
            keys = list(doc)
            if any(not isinstance(key, str) or not key for key in keys):
                raise ValueError("Configuration top-level keys must be nonempty strings")
            doc_end = (
                nonempty[document_index + 1].lc.line
                if document_index + 1 < len(nonempty)
                else len(lines)
            )
            groups = []
            for index, key in enumerate(keys):
                start = doc.lc.key(key)[0]
                end = doc.lc.key(keys[index + 1])[0] if index + 1 < len(keys) else doc_end
                end = next((i for i in range(start, end) if SEPARATOR.fullmatch(lines[i])), end)
                prefix = key.split(".", 1)[0]
                if groups and groups[-1][0] == prefix:
                    groups[-1][2] = end
                    groups[-1][3].append(key)
                else:
                    groups.append([prefix, start, end, [key]])
            for prefix, start, end, group_keys in groups:
                selected = CommentedMap((key, doc[key]) for key in group_keys)
                for key in group_keys:
                    if key in doc.ca.items:
                        selected.ca.items[key] = doc.ca.items[key]
                stream = StringIO()
                try:
                    yaml.dump(selected, stream)
                except (YAMLError, RecursionError):
                    raise ValueError("Unsupported configuration YAML value") from None
                try:
                    semantic = json.dumps(
                        selected,
                        separators=(",", ":"),
                        default=lambda value: {
                            "type": type(value).__name__,
                            "value": str(value),
                            "tag": str(getattr(value, "tag", "")),
                        },
                    )
                except (TypeError, ValueError, RecursionError):
                    raise ValueError("Unsupported configuration YAML value") from None
                canonical = semantic + "\n" + canonical_source(stream.getvalue())
                chunks.append(
                    self._make(
                        repo,
                        path,
                        sha,
                        lines,
                        profile,
                        prefix,
                        start,
                        end,
                        canonical,
                        parts,
                    )
                )
        return chunks, []

    def _properties(self, repo, path, text, sha):
        lines, records, comments = text.splitlines(), [], {}
        index = 0
        try:
            while index < len(lines):
                line, start = lines[index], index
                index += 1
                if not line.strip() or line.lstrip().startswith(("#", "!")):
                    if line.strip():
                        comments[start] = " ".join(line.lstrip()[1:].split())
                    continue
                logical = line
                while (len(logical) - len(logical.rstrip("\\"))) % 2:
                    if index == len(lines):
                        raise ValueError("Unterminated properties continuation")
                    logical = logical[:-1] + lines[index].lstrip(" \t\f")
                    index += 1
                key, value = _property_pair(logical)
                records.append((key, value, start, index))
        except (ValueError, UnicodeError):
            raise ValueError("Invalid properties configuration") from None
        selectors = dict((key, value) for key, value, _, _ in records)
        profile = (
            selectors.get("spring.config.activate.on-profile")
            or selectors.get("spring.profiles")
            or _filename_profile(path)
        )
        groups = []
        for key, value, start, end in records:
            prefix = key.split(".", 1)[0]
            if groups and groups[-1][0] == prefix:
                groups[-1][2] = end
                groups[-1][3].append((key, value))
            else:
                groups.append([prefix, start, end, [(key, value)]])
        chunks, parts = [], Counter()
        for prefix, start, end, entries in groups:
            canonical = json.dumps(
                {
                    "entries": entries,
                    "comments": [comments[i] for i in range(start, end) if i in comments],
                },
                separators=(",", ":"),
            )
            chunks.append(
                self._make(
                    repo,
                    path,
                    sha,
                    lines,
                    profile,
                    prefix,
                    start,
                    end,
                    canonical,
                    parts,
                )
            )
        return chunks
