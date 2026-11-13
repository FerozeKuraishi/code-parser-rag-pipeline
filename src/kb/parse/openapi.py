"""OpenAPI operations resolved only against supplied, sanitized snapshot documents."""

import json
import math
import posixpath
import re
from datetime import date, datetime
from urllib.parse import quote, unquote, urldefrag, urljoin, urlsplit

import jsonref
import yaml
from yaml.nodes import MappingNode, SequenceNode

from kb.parse.common import ChunkBuilder, excluded
from kb.parse.java import OversizeUnitError
from kb.tokens import token_count

METHODS = frozenset({"get", "post", "put", "patch", "delete", "head", "options", "trace"})
VIRTUAL_ROOT = "/kb-snapshot/"


class _OpenAPILoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        seen = set()
        for key, _ in node.value:
            if key.tag == "tag:yaml.org,2002:merge":
                continue
            name = str(self.construct_object(key, deep=deep))
            if name in seen:
                raise yaml.YAMLError("Duplicate OpenAPI mapping key")
            seen.add(name)
        return super().construct_mapping(node, deep=deep)


def _load_yaml(text):
    if not isinstance(text, str) or len(text) > 2_000_000:
        raise ValueError("Invalid OpenAPI document size")
    try:
        return yaml.load(text, Loader=_OpenAPILoader)
    except (yaml.YAMLError, RecursionError):
        raise ValueError("Invalid OpenAPI YAML") from None


def _virtual_key(uri):
    parsed = urlsplit(uri)
    path = unquote(parsed.path)
    if parsed.scheme != "file" or parsed.netloc or parsed.query or "\\" in path or "\0" in path:
        raise ValueError("Invalid local OpenAPI reference")
    path = posixpath.normpath(path)
    if not path.startswith(VIRTUAL_ROOT):
        raise ValueError("Invalid local OpenAPI reference")
    return path[len(VIRTUAL_ROOT) :]


def _document_uri(path):
    if not isinstance(path, str) or path.startswith("/") or "\\" in path or "\0" in path:
        raise ValueError("Invalid OpenAPI snapshot path")
    normalized = posixpath.normpath(path)
    if normalized in {".", ".."} or normalized.startswith("../"):
        raise ValueError("Invalid OpenAPI snapshot path")
    return "file://" + VIRTUAL_ROOT + quote(normalized, safe="/")


def _full_ref(ref, base):
    if not isinstance(ref, str):
        raise ValueError("Invalid local OpenAPI reference")
    parsed = urlsplit(ref)
    path = unquote(parsed.path)
    if (
        parsed.scheme
        or parsed.netloc
        or parsed.query
        or urlsplit(path).scheme
        or path.startswith("/")
        or "\\" in path
        or "\0" in path
    ):
        raise ValueError("Invalid local OpenAPI reference")
    full = urljoin(base, ref)
    uri, fragment = urldefrag(full)
    _virtual_key(uri)
    pointer = unquote(fragment)
    if pointer and not pointer.startswith("/"):
        raise ValueError("Unsupported OpenAPI reference fragment")
    if re.search(r"~(?![01])", pointer):
        raise ValueError("Invalid OpenAPI JSON pointer")
    return full


def _parts(fragment):
    pointer = unquote(fragment)
    return (
        [part.replace("~1", "/").replace("~0", "~") for part in pointer[1:].split("/")]
        if pointer
        else []
    )


def _pointer(value, fragment):
    for part in _parts(fragment):
        if isinstance(value, jsonref.JsonRef):
            value = value.__reference__
        if isinstance(value, dict):
            keys = [key for key in value if str(key) == part]
            if len(keys) != 1:
                raise ValueError("Unresolved OpenAPI JSON pointer")
            value = value[keys[0]]
        elif isinstance(value, list) and re.fullmatch(r"0|[1-9][0-9]*", part):
            value = value[int(part)]
        else:
            raise ValueError("Unresolved OpenAPI JSON pointer")
    return value


class _Resolver:
    def __init__(self, path, text, raw, documents, dependencies):
        self.primary = _document_uri(path)
        self.dependencies = dependencies
        self.documents = dict(documents)
        self.raw = {self.primary: raw}
        self.texts = {self.primary: text}
        self.wrapped, self.trees = {}, {}
        self.visits, self.characters = 0, len(text)
        self._validate(raw, self.primary)

    def _visit(self, depth):
        self.visits += 1
        if depth > 64 or self.visits > 100_000:
            raise ValueError("OpenAPI reference expansion exceeds its limit")

    def _validate(self, value, base, active=frozenset(), depth=0):
        self._visit(depth)
        if isinstance(value, (dict, list)):
            if id(value) in active:
                raise ValueError("OpenAPI YAML aliases form a cycle")
            active = active | {id(value)}
            if isinstance(value, dict):
                if "$ref" in value:
                    _full_ref(value["$ref"], base)
                values = value.values()
            else:
                values = value
            for child in values:
                self._validate(child, base, active, depth + 1)

    def load(self, uri):
        key = _virtual_key(uri)
        if uri not in self.raw:
            if len(self.raw) >= 64 or key not in self.documents:
                raise ValueError("Missing local OpenAPI reference document")
            text = self.documents[key]
            raw = _load_yaml(text)
            if key != _virtual_key(self.primary):
                self.dependencies.add(key)
            self.characters += len(text)
            if self.characters > 8_000_000:
                raise ValueError("OpenAPI reference inputs exceed their limit")
            self._validate(raw, uri)
            self.raw[uri], self.texts[uri] = raw, text
        return self.raw[uri]

    def document(self, uri):
        if uri not in self.wrapped:
            self.wrapped[uri] = jsonref.replace_refs(
                self.load(uri),
                base_uri=uri,
                loader=self.load,
                proxies=True,
                lazy_load=True,
                load_on_repr=False,
                merge_props=False,
            )
        return self.wrapped[uri]

    def shallow(self, value, references, active=frozenset(), depth=0):
        self._visit(depth)
        if not isinstance(value, jsonref.JsonRef):
            return value, active
        original = value.__reference__
        full = _full_ref(original["$ref"], object.__getattribute__(value, "base_uri"))
        references.add(full)
        if full in active:
            return dict(original), active
        uri, fragment = urldefrag(full)
        raw_target = _pointer(self.load(uri), fragment)
        active = active | {full}
        if isinstance(raw_target, dict) and "$ref" in raw_target:
            target = _pointer(self.document(uri), fragment)
            resolved, active = self.shallow(target, references, active, depth + 1)
        else:
            try:
                resolved = value.__subject__
            except jsonref.JsonRefError:
                # JSONRef's pointer helper differs for numeric YAML keys/empty keys.
                # The raw pointer above already validated the exact local target.
                resolved = _pointer(self.document(uri), fragment)
        siblings = {key: child for key, child in original.items() if key != "$ref"}
        if siblings:
            if not isinstance(resolved, dict):
                raise ValueError("OpenAPI reference siblings require an object target")
            resolved = {**resolved, **siblings}
        return resolved, active

    def plain(self, value, references, refs=frozenset(), objects=frozenset(), depth=0):
        self._visit(depth)
        value, refs = self.shallow(value, references, refs, depth)
        if isinstance(value, (dict, list)):
            if id(value) in objects:
                raise ValueError("OpenAPI data forms a cycle")
            objects = objects | {id(value)}
            if isinstance(value, list):
                return [self.plain(child, references, refs, objects, depth + 1) for child in value]
            result = {}
            for key, child in value.items():
                if not isinstance(key, (str, int, float, bool)) or str(key) in result:
                    raise ValueError("Invalid OpenAPI mapping key")
                result[str(key)] = self.plain(child, references, refs, objects, depth + 1)
            return result
        if isinstance(value, (date, datetime)):
            return value.isoformat()
        if value is None or isinstance(value, (str, int, bool)):
            return value
        if isinstance(value, float) and math.isfinite(value):
            return value
        raise ValueError("Unsupported OpenAPI value")

    def node(self, uri, fragment):
        if uri not in self.trees:
            self.load(uri)
            self.trees[uri] = yaml.compose(self.texts[uri], Loader=yaml.SafeLoader)
        node, first = self.trees[uri], None
        for part in _parts(fragment):
            if isinstance(node, MappingNode):
                choices = [(key, value) for key, value in node.value if key.value == part]
                if len(choices) != 1:
                    raise ValueError("Unresolved OpenAPI source mark")
                first, node = choices[0]
            elif isinstance(node, SequenceNode) and re.fullmatch(r"0|[1-9][0-9]*", part):
                node, first = node.value[int(part)], None
            else:
                raise ValueError("Unresolved OpenAPI source mark")
        return node, first

    def bounds(self, fragment, references):
        selected = [(self.primary, fragment)]
        selected.extend(
            (uri, pointer)
            for full in references
            for uri, pointer in [urldefrag(full)]
            if uri == self.primary
        )
        starts, ends = [], []
        for uri, pointer in selected:
            node, key = self.node(uri, pointer)
            starts.append(
                min(node.start_mark.line, key.start_mark.line if key else node.start_mark.line) + 1
            )
            ends.append(node.end_mark.line + (node.end_mark.column > 0))
        total = len(self.texts[self.primary].splitlines())
        return min(starts), min(max(ends), max(1, total))

    def reference_list(self, references):
        return [
            {"path": _virtual_key(uri), "pointer": "#" + fragment}
            for full in sorted(references)
            for uri, fragment in [urldefrag(full)]
        ]


class OpenAPIChunker:
    version = 2

    def __init__(self, settings=None, *, branch="main", groups=None, documents=None):
        self.builder = ChunkBuilder(settings, branch=branch, groups=groups, version=self.version)
        self.documents = documents or {}
        self.dependencies = set()

    def matches(self, path):
        return str(path).lower().endswith((".yaml", ".yml", ".json")) and not excluded(path)

    def _chunk(self, repo, path, sha, key, kind, payload, bounds, part=1):
        return self.builder.make(
            repo,
            path,
            sha,
            nkey=key,
            kind=kind,
            source_type="api",
            language="OpenAPI",
            content=yaml.safe_dump(payload, sort_keys=True, allow_unicode=True),
            canonical=json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False),
            start_line=bounds[0],
            end_line=bounds[1],
            part=part,
        )

    def _chunks(self, repo, path, sha, key, kind, payload, bounds):
        """Keep fitting units unchanged; partition larger ones at complete child values.

        Fragment pointers address the original resolved payload, not the split wrapper.
        Container descriptors identify only partitioned ancestors; fragment values are
        complete original subtrees, including empty containers. Together they permit
        exact reconstruction without guessing whether numeric keys belong to arrays.
        """
        try:
            return [self._chunk(repo, path, sha, key, kind, payload, bounds)]
        except OversizeUnitError:
            pass
        if kind == "operation":
            context = {name: payload[name] for name in ("method", "path")}
            context.update(
                (name, payload["operation"][name])
                for name in ("operationId", "tags")
                if name in payload["operation"]
            )
            if "references" in payload:
                context["references"] = payload["references"]
        else:
            context = {
                "info": {
                    name: payload["info"][name]
                    for name in ("title", "version")
                    if name in payload["info"]
                }
            }
        result, pending, containers = [], [], {}

        def make(fragments, shapes):
            return self._chunk(
                repo,
                path,
                sha,
                key,
                kind,
                {**context, "containers": shapes, "fragments": fragments},
                bounds,
                part=len(result) + 1,
            )

        def flush():
            if pending:
                result.append(make(pending, containers))
                pending.clear()
                containers.clear()

        def add(pointer, value, ancestors):
            fragment = {"pointer": pointer, "value": value}
            shapes = {**containers, **ancestors}
            try:
                candidate = make([*pending, fragment], shapes)
            except OversizeUnitError:
                candidate = None
            if pending and (
                candidate is None
                or token_count(candidate.embed_text) > self.builder.settings.target_max
            ):
                flush()
                shapes = dict(ancestors)
                try:
                    candidate = make([fragment], shapes)
                except OversizeUnitError:
                    candidate = None
            if candidate is not None:
                pending.append(fragment)
                containers.update(shapes)
                return
            if not isinstance(value, (dict, list)) or not value:
                raise OversizeUnitError(
                    "OpenAPI subtree or repeated context exceeds the hard token budget"
                )
            shapes = {**ancestors, pointer: "array" if isinstance(value, list) else "object"}
            children = enumerate(value) if isinstance(value, list) else sorted(value.items())
            for name, child in children:
                escaped = str(name).replace("~", "~0").replace("/", "~1")
                add(pointer + "/" + escaped, child, shapes)

        add("#", payload, {})
        flush()
        return result

    def parse(self, repo, path, text, sha):
        self.dependencies = set()
        path = str(path)
        if not self.matches(path) or excluded(path, text):
            return [], []
        raw = _load_yaml(text)
        if not isinstance(raw, dict) or not ({"openapi", "swagger"} & raw.keys()):
            return [], []
        try:
            version = raw.get("openapi", raw.get("swagger"))
            if not isinstance(version, str) or not version:
                raise ValueError("Invalid OpenAPI version marker")
            resolver = _Resolver(path, text, raw, self.documents, self.dependencies)
            wrapped = resolver.document(resolver.primary)
            paths = wrapped.get("paths", {})
            if isinstance(paths, jsonref.JsonRef) or not isinstance(paths, dict):
                raise ValueError("Invalid OpenAPI paths")
            operations, routes, keys = [], {}, set()
            for route, item in paths.items():
                if isinstance(route, str) and route.startswith("x-"):
                    continue
                if not isinstance(route, str) or not route.startswith("/"):
                    raise ValueError("Invalid OpenAPI route")
                path_refs = set()
                item, active = resolver.shallow(item, path_refs)
                if not isinstance(item, dict) or "$ref" in item:
                    raise ValueError("Invalid OpenAPI path item")
                route_pointer = "/paths/" + route.replace("~", "~0").replace("/", "~1")
                routes[route] = []
                for method, value in item.items():
                    if not isinstance(method, str) or method.lower() not in METHODS:
                        continue
                    key = f"api:{method.upper()} {route}"
                    if key in keys:
                        raise ValueError("Duplicate OpenAPI operation")
                    keys.add(key)
                    references = set(path_refs)
                    operation = resolver.plain(value, references, active)
                    if not isinstance(operation, dict):
                        raise ValueError("Invalid OpenAPI operation")
                    payload = {"method": method.upper(), "path": route, "operation": operation}
                    if "parameters" in item:
                        payload["path_parameters"] = resolver.plain(
                            item["parameters"], references, active
                        )
                        if not isinstance(payload["path_parameters"], list):
                            raise ValueError("Invalid OpenAPI path parameters")
                    if references:
                        payload["references"] = resolver.reference_list(references)
                    pointer = route_pointer if path_refs else route_pointer + "/" + method
                    bounds = resolver.bounds(pointer, references)
                    if "parameters" in item and not path_refs:
                        parameter_bounds = resolver.bounds(route_pointer + "/parameters", set())
                        bounds = (
                            min(bounds[0], parameter_bounds[0]),
                            max(bounds[1], parameter_bounds[1]),
                        )
                    operations.append((key, payload, bounds))
                    routes[route].append(method.upper())
            info = resolver.plain(wrapped.get("info", {}), set())
            if not isinstance(info, dict):
                raise ValueError("Invalid OpenAPI overview")
            overview = {
                "info": {
                    key: info[key] for key in ("title", "version", "description") if key in info
                },
                "paths": {route: sorted(methods) for route, methods in sorted(routes.items())},
            }
            overview_bounds = resolver.bounds("/paths" if "paths" in raw else "", set())
            if "info" in raw:
                info_bounds = resolver.bounds("/info", set())
                overview_bounds = (
                    min(info_bounds[0], overview_bounds[0]),
                    max(info_bounds[1], overview_bounds[1]),
                )
        except (
            ValueError,
            TypeError,
            KeyError,
            IndexError,
            RecursionError,
            yaml.YAMLError,
            jsonref.JsonRefError,
        ):
            raise ValueError("Invalid OpenAPI document or local reference") from None
        chunks = []
        for key, payload, bounds in operations:
            chunks.extend(self._chunks(repo, path, sha, key, "operation", payload, bounds))
        chunks.extend(
            self._chunks(
                repo,
                path,
                sha,
                f"api:overview:{repo}:{path}",
                "api_overview",
                overview,
                overview_bounds,
            )
        )
        return chunks, []
