"""Conservative Python imports, lexical calls and literal Flask route relationships.

A link is emitted only when every binding it depends on is proven from the file's own syntax.
Conditional, rebound or otherwise unknown names produce no link; that is a deliberate precision
tradeoff, not a claim that every real call is found.

The scope-fact, candidate-path and route-decorator helpers began as local Ollama worker
proposals (qwen2.5-coder:14b and qwen3.6:27b-coding) that passed independent checks. The
resolver around them is reviewed orchestrator integration.
"""

import ast
import collections
import re
import typing
from pathlib import PurePosixPath

from kb.models import Edge
from kb.parse.common import excluded
from kb.parse.python import definitions, module_name, parse_python

_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
_DEFINITIONS = (*_FUNCTIONS, ast.ClassDef)
_ROUTE_VERBS = {"route", "get", "post", "put", "delete", "patch"}
_HTTP_METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}


class _Scope(typing.NamedTuple):
    bound: collections.Counter  # name -> bindings made directly in the scope
    defined: collections.Counter  # the subset made by def and class statements
    params: frozenset
    declared: frozenset  # names listed in global or nonlocal statements


def _header(node):
    """Expressions of a nested scope that are evaluated in the scope enclosing it."""
    if isinstance(node, ast.ClassDef):
        return [*node.decorator_list, *node.bases, *node.keywords]
    if isinstance(node, ast.Lambda):
        return [node.args]
    return [*node.decorator_list, node.args, *([node.returns] if node.returns else [])]


def _walk(nodes):
    """Nodes evaluated in one scope. A nested function, class or lambda is yielded as a
    boundary: its decorators, defaults and bases belong here, its body never does."""
    pending = list(nodes)
    while pending:
        child = pending.pop()
        yield child
        if isinstance(child, (*_DEFINITIONS, ast.Lambda)):
            pending.extend(_header(child))
        else:
            pending.extend(ast.iter_child_nodes(child))


def _scope_facts(node):
    """Names bound directly in the body of a module, function or class."""
    bound, defined, declared = collections.Counter(), collections.Counter(), set()
    for child in _walk(node.body):
        if isinstance(child, ast.Name) and isinstance(child.ctx, (ast.Store, ast.Del)):
            bound[child.id] += 1
        elif isinstance(child, _DEFINITIONS):
            bound[child.name] += 1
            defined[child.name] += 1
        elif isinstance(child, (ast.Import, ast.ImportFrom)):
            for alias in child.names:
                bound[alias.asname or alias.name.split(".")[0]] += 1
        elif isinstance(child, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar)):
            if child.name is not None:
                bound[child.name] += 1
        elif isinstance(child, ast.MatchMapping):
            if child.rest is not None:
                bound[child.rest] += 1
        elif isinstance(child, (ast.Global, ast.Nonlocal)):
            declared.update(child.names)
    params = set()
    if isinstance(node, _FUNCTIONS):
        arguments = node.args
        params.update(
            a.arg for a in [*arguments.posonlyargs, *arguments.args, *arguments.kwonlyargs]
        )
        params.update(a.arg for a in (arguments.vararg, arguments.kwarg) if a is not None)
    return _Scope(bound, defined, frozenset(params), frozenset(declared))


def _candidate_paths(parts):
    """Every snapshot path that could define a dotted prefix of an import, in either root."""
    if not parts or any(p in {"", ".", ".."} or "/" in p or "\\" in p for p in parts):
        return set()
    paths = set()
    for length in range(1, len(parts) + 1):
        stem = "/".join(parts[:length])
        paths.update(
            (f"{stem}.py", f"{stem}/__init__.py", f"src/{stem}.py", f"src/{stem}/__init__.py")
        )
    return paths


def _resolve_module(parts, paths, ambiguous):
    """Longest known dotted prefix. An ambiguous one never falls back to a shorter parent."""
    for length in range(len(parts), 0, -1):
        prefix = ".".join(parts[:length])
        if prefix in ambiguous:
            return None
        if prefix in paths:
            return prefix
    return None


def _route_operations(decorator, apps):
    """(methods, path) literally proven by one Flask route decorator, otherwise None."""
    if not (
        isinstance(decorator, ast.Call)
        and isinstance(decorator.func, ast.Attribute)
        and isinstance(decorator.func.value, ast.Name)
        and decorator.func.value.id in apps
        and decorator.func.attr in _ROUTE_VERBS
    ):
        return None
    verb = decorator.func.attr
    if len(decorator.args) != 1 or any(k.arg is None for k in decorator.keywords):
        return None
    rule = decorator.args[0]
    if not isinstance(rule, ast.Constant) or not isinstance(rule.value, str):
        return None
    path = rule.value
    if not path.startswith("/") or re.search(r"[?#\s]", path):
        return None
    path = re.sub(r"<(?:[A-Za-z_]\w*:)?([A-Za-z_]\w*)>", r"{\1}", path)
    if "<" in path or ">" in path:
        return None
    given = [k.value for k in decorator.keywords if k.arg == "methods"]
    if verb != "route":
        # Flask rejects a methods override on its verb shortcuts.
        return None if given else ([verb.upper()], path)
    if not given:
        return ["GET"], path
    if not isinstance(given[0], (ast.List, ast.Tuple)) or not given[0].elts:
        return None
    methods = []
    for item in given[0].elts:
        if not isinstance(item, ast.Constant) or not isinstance(item.value, str):
            return None
        method = item.value.upper()
        if method not in _HTTP_METHODS:
            return None
        if method not in methods:
            methods.append(method)
    return methods, path


def _dotted(node):
    if isinstance(node, ast.Name):
        return [node.id]
    if isinstance(node, ast.Attribute):
        prefix = _dotted(node.value)
        return [*prefix, node.attr] if prefix else []
    return []


class PythonLinks:
    def __init__(self, documents):
        self.paths, self.ambiguous = {}, set()
        symbols = {}
        for path, text in documents.items():
            if not path.lower().endswith(".py") or excluded(path, text):
                continue
            module = module_name(path)
            if module in self.paths:
                self.ambiguous.add(module)
            self.paths[module] = path
            tree = parse_python(text)
            symbols.setdefault(module, set()).update(
                {f"py:{module}", *(f"py:{module}.{name}" for _, name, _ in definitions(tree))}
            )
        # A module defined by two files proves nothing about the symbols of either.
        self.symbols = set().union(
            *(found for module, found in symbols.items() if module not in self.ambiguous)
        )

    def extract(self, repo, path, tree, records):
        module = module_name(path)
        base = f"py:{module}"
        dependencies, edges = set(), {}
        module_scope = _scope_facts(tree)
        # A global statement lets any function rebind the module name at run time.
        rebound = {
            name for node in ast.walk(tree) if isinstance(node, ast.Global) for name in node.names
        }

        def edge(src, rel, dst):
            edges[src, rel, dst] = Edge(src_key=src, rel=rel, dst_key=dst, repo=repo, path=path)

        def imported(target):
            parts = target.split(".")
            # Record every place the import could live, found or not, so that adding,
            # removing or duplicating a module later re-derives this file's links.
            dependencies.update(_candidate_paths(parts))
            resolved = _resolve_module(parts, self.paths, self.ambiguous)
            if resolved is None:
                return False
            dependencies.add(self.paths[resolved])
            edge(base, "imports", f"py:{resolved}")
            return True

        imports = {}
        for node in tree.body:
            if isinstance(node, ast.Import):
                for alias in node.names:
                    binding = alias.asname or alias.name.split(".")[0]
                    if imported(alias.name):
                        imports[binding] = alias.name if alias.asname else binding
            elif isinstance(node, ast.ImportFrom):
                parent = (
                    module.split(".")
                    if PurePosixPath(path).name == "__init__.py"
                    else module.split(".")[:-1]
                )
                if node.level:
                    if node.level > len(parent):
                        continue
                    root = parent[: len(parent) - node.level + 1]
                    target = ".".join([*root, *([node.module] if node.module else [])])
                else:
                    target = node.module or ""
                if not target:
                    continue
                for alias in node.names:
                    if alias.name != "*" and imported(f"{target}.{alias.name}"):
                        imports[alias.asname or alias.name] = f"{target}.{alias.name}"
        if "*" in module_scope.bound:
            # A star import can rebind any module name, including an application object.
            return list(edges.values()), dependencies

        by_name = {name: node for node, name, _ in records}
        scopes = {}

        def scope(node):
            if id(node) not in scopes:
                scopes[id(node)] = _scope_facts(node)
            return scopes[id(node)]

        def lookup(holder, identifier):
            """What a bare name evaluated in scope `holder` ("" is the module) refers to under
            Python scoping, or None as soon as any binding on the way is unproven."""
            names = holder.split(".") if holder else []
            for length in range(len(names), 0, -1):
                prefix = ".".join(names[:length])
                found = scope(by_name[prefix])
                if isinstance(by_name[prefix], ast.ClassDef):
                    # Only code directly in a class body sees its names; methods skip them.
                    if length == len(names) and (
                        found.bound[identifier] or identifier in found.declared
                    ):
                        return None
                    continue
                if identifier in found.params or identifier in found.declared:
                    return None
                if found.bound[identifier]:
                    sole = found.bound[identifier] == 1 and found.defined[identifier] == 1
                    return ("local", f"{base}.{prefix}.{identifier}") if sole else None
            # An import or module-level definition is trusted only as the name's one binding.
            if identifier in rebound or module_scope.bound[identifier] != 1:
                return None
            if module_scope.defined[identifier]:
                return "local", f"{base}.{identifier}"
            return ("import", f"py:{imports[identifier]}") if identifier in imports else None

        def resolve(holder, parts):
            found = lookup(holder, parts[0])
            if found is None:
                return None
            kind, key = found
            if kind == "local":
                return key if len(parts) == 1 else None
            target = ".".join([key, *parts[1:]])
            return target if target in self.symbols else None

        attribute_writes = {
            node.attr
            for node in ast.walk(tree)
            if isinstance(node, ast.Attribute) and isinstance(node.ctx, (ast.Store, ast.Del))
        }

        def receiver(node, parent, method):
            """`self.method()` in an undecorated instance method of the class that is the
            only binder of `method`. Decorated callers cannot prove what `self` is."""
            owner = by_name.get(parent)
            positional = [*node.args.posonlyargs, *node.args.args]
            if (
                not isinstance(owner, ast.ClassDef)
                or node.decorator_list
                or not positional
                or positional[0].arg != "self"
                or scope(node).bound["self"]
                or method in attribute_writes
            ):
                return None
            body = scope(owner)
            if body.bound[method] != 1 or body.defined[method] != 1:
                return None
            return f"{base}.{parent}.{method}"

        for node, name, parent in records:
            if isinstance(node, ast.ClassDef):
                continue
            # Decorators, defaults and annotations run in the enclosing scope; the body runs
            # in the function's own scope.
            for holder, nodes in ((parent or "", _header(node)), (name, node.body)):
                for call in _walk(nodes):
                    if not isinstance(call, ast.Call):
                        continue
                    parts = _dotted(call.func)
                    if not parts:
                        continue
                    if holder == name and len(parts) == 2 and parts[0] == "self":
                        target = receiver(node, parent, parts[1])
                    else:
                        target = resolve(holder, parts)
                    if target:
                        edge(f"{base}.{name}", "calls", target)
        self._routes(tree, module_scope, rebound, base, edge)
        return list(edges.values()), dependencies

    @staticmethod
    def _routes(tree, module_scope, rebound, base, edge):
        def single(name):
            return module_scope.bound[name] == 1 and name not in rebound

        factories = {
            alias.asname or alias.name
            for node in tree.body
            if isinstance(node, ast.ImportFrom) and node.module == "flask" and not node.level
            for alias in node.names
            if alias.name == "Flask"
        }
        apps = set()
        for node in tree.body:
            if (
                isinstance(node, ast.Assign)
                and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
                and isinstance(node.value, ast.Call)
                and isinstance(node.value.func, ast.Name)
                and node.value.func.id in factories
                and single(node.value.func.id)
                and single(node.targets[0].id)
                # Blueprint prefixes need separate resolution; never guess an unregistered path.
                and not any(k.arg == "url_prefix" for k in node.value.keywords)
            ):
                apps.add(node.targets[0].id)
        # Only a direct module-level function is certainly registered when the module loads.
        for node in tree.body:
            if not isinstance(node, _FUNCTIONS):
                continue
            for decorator in node.decorator_list:
                methods, route = _route_operations(decorator, apps) or ((), None)
                for method in methods:
                    edge(f"{base}.{node.name}", "exposes", f"api:{method} {route}")
