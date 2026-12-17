"""Optional CPU cross-encoder. Runtime loads pinned local artifacts only."""

import json
import math
from typing import Protocol

REVISION = "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e"


class Reranker(Protocol):
    def rerank(self, query, hits): ...


class CrossEncoderReranker:
    def __init__(self, config, *, model=None):
        if model is None:
            directory = config.rerank.local_path or (
                config.store.root.parent / "models/bge-reranker-v2-m3"
            )
            try:
                manifest = json.loads((directory / "kb-model.json").read_text())
            except (OSError, ValueError):
                raise ValueError(
                    "Reranker is not bootstrapped; run scripts/bootstrap-reranker.sh"
                ) from None
            if manifest != {"model": config.rerank.model, "revision": REVISION}:
                raise ValueError("Reranker artifact manifest does not match the pinned model")
            import torch
            from sentence_transformers import CrossEncoder

            requested = getattr(config.rerank, "device", "cpu")
            actual_device = (
                "cuda"
                if requested == "auto" and torch.cuda.is_available()
                else ("cpu" if requested == "auto" else requested)
            )
            max_len = getattr(config.rerank, "max_length", 1024)
            model = CrossEncoder(
                str(directory),
                device=actual_device,
                local_files_only=True,
                trust_remote_code=False,
                max_length=max_len,
            )
            self._batch_size = 16 if actual_device == "cuda" else 4
        else:
            self._batch_size = 4
        self.model = model

    def rerank(self, query, hits):
        if not hits:
            return []
        pairs = [(query, hit.nkey + "\n" + hit.content) for hit in hits]
        scores = self.model.predict(
            pairs, batch_size=getattr(self, "_batch_size", 4), show_progress_bar=False
        )
        scores = [float(value) for value in scores]
        if len(scores) != len(hits) or any(not math.isfinite(value) for value in scores):
            raise ValueError("Invalid reranker scores")
        order = sorted(range(len(hits)), key=lambda index: (-scores[index], index))
        return [hits[index].model_copy(update={"score": scores[index]}) for index in order]
