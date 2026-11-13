"""Offline token estimation; fail before tiktoken can fetch missing encoding data."""

import hashlib
import os
from functools import lru_cache
from pathlib import Path

import tiktoken

ENCODING_URL = "https://openaipublic.blob.core.windows.net/encodings/cl100k_base.tiktoken"
ENCODING_HASH = "223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7"


@lru_cache(maxsize=1)
def encoding():
    cache = os.environ.get("TIKTOKEN_CACHE_DIR")
    if not cache:
        raise RuntimeError("Run through scripts/kb-wsl.sh to select the bootstrapped token cache")
    path = Path(cache) / hashlib.sha1(ENCODING_URL.encode()).hexdigest()
    if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != ENCODING_HASH:
        raise RuntimeError("Missing or invalid token cache; run scripts/bootstrap-wsl.sh")
    return tiktoken.get_encoding("cl100k_base")


def token_count(text: str) -> int:
    return len(encoding().encode(text, disallowed_special=()))
