"""Structured generation; local-worker proposal corrected and independently tested."""

from typing import Protocol

import httpx
from pydantic import BaseModel, ValidationError

from kb.tokens import token_count


class Generator(Protocol):
    def generate(self, prompt: str, schema: type[BaseModel]) -> BaseModel: ...


class OllamaGenerator:
    def __init__(self, config, *, client=None):
        self.settings = config.generate
        self.owned = client is None
        self.client = client or httpx.Client(
            base_url=config.ollama_url, timeout=httpx.Timeout(600, connect=20), trust_env=False
        )

    def generate(self, prompt: str, schema: type[BaseModel]) -> BaseModel:
        if token_count(prompt) + 1024 > self.settings.num_ctx:
            raise ValueError("Generation evidence exceeds the configured context budget")
        messages = [
            {
                "role": "system",
                "content": "Use supplied evidence only. Output JSON matching the schema.",
            },
            {"role": "user", "content": prompt},
        ]
        for attempt in range(2):
            try:
                response = self.client.post(
                    "/api/chat",
                    json={
                        "model": self.settings.model,
                        "stream": False,
                        "think": False,
                        "format": schema.model_json_schema(),
                        "options": {
                            "num_ctx": self.settings.num_ctx,
                            "temperature": self.settings.temperature,
                            "num_predict": 768,
                        },
                        "messages": messages,
                    },
                )
                response.raise_for_status()
            except httpx.HTTPError:
                raise ValueError("Local generation failed") from None
            try:
                content = response.json()["message"]["content"]
                return schema.model_validate_json(content)
            except (ValidationError, ValueError, KeyError, TypeError):
                if attempt:
                    raise ValueError("Invalid structured generation") from None
                messages.append(
                    {"role": "user", "content": "Return valid JSON matching the supplied schema."}
                )
        raise AssertionError("Unreachable")

    def close(self):
        if self.owned:
            self.client.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
