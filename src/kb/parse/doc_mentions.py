"""Fast prefix-indexed natural-key mention lookup for Markdown documentation chunks."""

import re
from collections import defaultdict
from collections.abc import Iterable

_PREFIX_RE = re.compile(r"(?<!\w)([A-Za-z][A-Za-z0-9_-]*):")


def _is_word_char(ch: str) -> bool:
    return ch.isalnum() or ch == "_"


class MentionIndex:
    """Indexes natural keys by `<scheme>:` and 2-char suffix prefix for O(1) candidate buckets."""

    def __init__(self, valid_keys: Iterable[str]):
        self.by_prefix: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
        self.short_by_prefix: dict[str, list[str]] = defaultdict(list)
        self.other_keys: list[str] = []
        for key in sorted(set(valid_keys)):
            if not key:
                continue
            prefix, sep, rest = key.partition(":")
            if sep and _PREFIX_RE.fullmatch(prefix + ":"):
                if len(rest) >= 2:
                    self.by_prefix[prefix][rest[:2]].append(key)
                else:
                    self.short_by_prefix[prefix].append(key)
            else:
                self.other_keys.append(key)

    def find_in(self, content: str, *, self_key: str | None = None) -> list[str]:
        if not content or (not self.by_prefix and not self.short_by_prefix and not self.other_keys):
            return []
        found: set[str] = set()
        n = len(content)
        for match in _PREFIX_RE.finditer(content):
            prefix = match.group(1)
            start = match.start()
            colon_end = match.end()
            buckets = self.by_prefix.get(prefix)
            if buckets is not None and colon_end + 2 <= n:
                for key in buckets.get(content[colon_end : colon_end + 2], ()):
                    if key != self_key and key not in found and content.startswith(key, start):
                        end = start + len(key)
                        if end == n or not _is_word_char(content[end]):
                            found.add(key)
            for key in self.short_by_prefix.get(prefix, ()):
                if key != self_key and key not in found and content.startswith(key, start):
                    end = start + len(key)
                    if end == n or not _is_word_char(content[end]):
                        found.add(key)
        for key in self.other_keys:
            if key == self_key or key in found:
                continue
            pos = content.find(key)
            while pos != -1:
                end = pos + len(key)
                left_ok = pos == 0 or not _is_word_char(content[pos - 1])
                right_ok = end == n or not _is_word_char(content[end])
                if left_ok and right_ok:
                    found.add(key)
                    break
                pos = content.find(key, pos + 1)
        return sorted(found)


def extract_doc_mentions(
    content: str, valid_keys: Iterable[str], *, self_key: str | None = None
) -> list[str]:
    return MentionIndex(valid_keys).find_in(content, self_key=self_key)
