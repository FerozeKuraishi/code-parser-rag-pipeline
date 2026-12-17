"""Multi-language domain package scoping and glossary extraction for context packs."""

import re
from collections.abc import Iterable, Mapping

_CODE_SCHEMES = ("java", "py", "ts", "kt", "js")


def key_in_scope(key: str, scope: Mapping[str, list[str]]) -> bool:
    packages = scope.get("packages") or []
    schemas = scope.get("schemas") or []

    if key.startswith("table:") and schemas:
        return any(key.upper().startswith(f"TABLE:{s.upper()}.") for s in schemas)

    prefix, sep, rest = key.partition(":")
    if sep and prefix in _CODE_SCHEMES and packages:
        target = rest.split("#", 1)[0]
        target_dotted = target.replace("/", ".")
        if target_dotted.endswith(
            (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".kt", ".kts", ".py")
        ):
            target_dotted = target_dotted.rsplit(".", 1)[0]
        for raw_pkg in packages:
            pkg_slash = raw_pkg.strip("/")
            pkg_norm = raw_pkg.strip("./").replace("/", ".")
            if not pkg_norm:
                continue
            if prefix in ("java", "py"):
                if (
                    rest == pkg_norm
                    or rest.startswith(pkg_norm + ".")
                    or rest.startswith(pkg_norm + "#")
                ):
                    return True
            else:
                if (
                    (pkg_slash and (target == pkg_slash or target.startswith(pkg_slash + "/")))
                    or target_dotted == pkg_norm
                    or target_dotted.startswith(pkg_norm + ".")
                    or f".{pkg_norm}." in f".{target_dotted}."
                ):
                    return True
        return False

    return True


def _split_words(name: str) -> str:
    return re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name).replace("_", " ").lower()


def glossary_terms(keys: Iterable[str]) -> dict[str, str]:
    terms: dict[str, str] = {}
    for key in sorted(keys):
        if key.startswith("table:"):
            name = key.split(":", 1)[1].rsplit(".", 1)[-1]
            if name:
                terms.setdefault(_split_words(name), key)
        elif key.startswith("java:") and "#" not in key:
            name = key[5:].rsplit(".", 1)[-1]
            if name:
                terms.setdefault(_split_words(name), key)
        elif key.startswith("py:") and "#" not in key:
            name = key[3:].rsplit(".", 1)[-1]
            if name and name[0].isupper() and not name.startswith("__block_"):
                terms.setdefault(_split_words(name), key)
        elif key.startswith(("kt:", "ts:", "js:")) and "#" in key:
            symbol = key.split("#", 1)[1]
            if (
                symbol
                and "." not in symbol
                and "(" not in symbol
                and ":" not in symbol
                and symbol[0].isupper()
            ):
                terms.setdefault(_split_words(symbol), key)
    return terms
