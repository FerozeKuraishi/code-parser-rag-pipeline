"""Explicitly download pinned Apache-2.0 cross-encoder artifacts for offline use."""

import json
from pathlib import Path

from huggingface_hub import snapshot_download

from kb.config import load_config
from kb.retrieve.rerank import REVISION

config = load_config(Path("config/kb.yaml"))
if config.rerank.model != "BAAI/bge-reranker-v2-m3":
    raise SystemExit("Bootstrap supports only the reviewed BAAI reranker")
directory = config.rerank.local_path or config.store.root.parent / "models/bge-reranker-v2-m3"
snapshot_download(
    config.rerank.model,
    revision=REVISION,
    local_dir=directory,
    allow_patterns=["*.json", "*.safetensors", "*.model", "README.md"],
)
(directory / "kb-model.json").write_text(
    json.dumps(
        {
            "model": config.rerank.model,
            "revision": REVISION,
        }
    )
    + "\n"
)
print("Pinned CPU reranker artifacts ready for offline loading")
