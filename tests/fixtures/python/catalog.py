"""Authored fixture for Python source indexing, not an executable application."""
from .rules import clean as normalize

LIMIT = 30


class Catalog:
    """Stores the names accepted by this application."""
    category = "public"

    def accept(self, name: str) -> str:
        """Validate a supplied name."""
        if len(name) > LIMIT:
            raise ValueError("Name is too long")
        return normalize(name)


async def refresh(client):
    return await client.fetch()


def outer(value):
    def inner(item):
        return item + 1
    return inner(value)
