"""Bootstrap-only cache warming. Runtime parsers never download grammars or BPE data."""

import tiktoken
from tree_sitter_language_pack import get_parser

tiktoken.get_encoding("cl100k_base")
assert not get_parser("java").parse(b"class Bootstrap {}").root_node.has_error
print("Java grammar and token encoding ready for offline runtime")
