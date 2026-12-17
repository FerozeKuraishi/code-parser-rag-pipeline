"""Adversarial binding and dependency contracts for conservative Python links."""

import pytest

from kb.parse.python import PythonChunker

RULES = {"rules.py": "def clean():\n    pass\n"}


def parse(text, documents=None, path="main.py"):
    parser = PythonChunker(documents=documents or {})
    _, edges = parser.parse("demo", path, text, "sha")
    return {(e.src_key, e.rel, e.dst_key) for e in edges}, parser.dependencies


@pytest.mark.parametrize(
    "body",
    [
        "return (lambda clean: clean())(supplied)",
        "try:\n        pass\n    except Exception as clean:\n        clean()",
        "match supplied:\n        case clean:\n            clean()",
    ],
)
def test_shadowed_import(body):
    text = "from rules import clean\ndef caller():\n    " + body + "\n"
    edges, _ = parse(text, RULES)
    assert not any(rel == "calls" and dst == "py:rules.clean" for _, rel, dst in edges)


def test_import_positive():
    edges, _ = parse("from rules import clean\ndef caller():\n    clean()\n", RULES)
    assert ("py:main.caller", "calls", "py:rules.clean") in edges


def test_static_self_is_not_instance():
    text = (
        "class A:\n    @staticmethod\n    def caller(self):\n        self.clean()\n"
        "    def clean(self):\n        pass\n"
    )
    edges, _ = parse(text)
    assert not any(rel == "calls" and dst == "py:main.A.clean" for _, rel, dst in edges)


def test_instance_self_positive():
    text = (
        "class A:\n    def caller(self):\n        self.clean()\n"
        "    def clean(self):\n        pass\n"
    )
    edges, _ = parse(text)
    assert ("py:main.A.caller", "calls", "py:main.A.clean") in edges


@pytest.mark.parametrize(
    "text",
    [
        "from flask import Flask\nFlask = custom_factory\napp = Flask(__name__)\n"
        "@app.get('/fake')\ndef fake():\n    pass\n",
        "from flask import Flask\napp = Flask(__name__)\ndef outer(app):\n"
        "    @app.get('/inner')\n    def inner():\n        pass\n",
        "from flask import Flask\napp = Flask(__name__)\n"
        "@app.route('/dynamic', **options)\ndef dynamic():\n    pass\n",
    ],
)
def test_uncertain_flask_routes_are_omitted(text):
    edges, _ = parse(text)
    assert not any(rel == "exposes" for _, rel, _ in edges)


def test_route_positive():
    text = (
        "from flask import Flask\napp = Flask(__name__)\n"
        "@app.route('/items', methods=['POST'])\ndef items():\n    pass\n"
    )
    edges, _ = parse(text)
    assert ("py:main.items", "exposes", "api:POST /items") in edges


def test_missing_submodule_dependencies():
    text = "from pkg.helpers import clean\ndef caller():\n    clean()\n"
    edges, dependencies = parse(text, {"src/pkg/__init__.py": ""}, path="src/main.py")
    assert {"src/pkg/helpers.py", "src/pkg/helpers/__init__.py"} <= dependencies
    assert not any(rel == "calls" for _, rel, _ in edges)


def test_alternative_module_dependency():
    edges, dependencies = parse("from rules import clean\ndef caller():\n    clean()\n", RULES)
    assert "src/rules.py" in dependencies
    assert ("py:main.caller", "calls", "py:rules.clean") in edges


def calls(edges):
    return {(src, dst) for src, rel, dst in edges if rel == "calls"}


def routes(edges):
    return {(src, dst) for src, rel, dst in edges if rel == "exposes"}


@pytest.mark.parametrize(
    "text",
    [
        # A conditional re-import leaves the binding unknown at call time.
        "from rules import clean\nif flag:\n    from other import clean\n"
        "def caller():\n    clean()\n",
        # An exception alias is unbound again when its handler exits.
        "from rules import clean\ntry:\n    pass\nexcept Exception as clean:\n    pass\n"
        "def caller():\n    clean()\n",
        "from rules import clean\nmatch flag:\n    case clean:\n        pass\n"
        "def caller():\n    clean()\n",
        # Another function rebinds the module global.
        "from rules import clean\ndef patch():\n    global clean\n    clean = other\n"
        "def caller():\n    clean()\n",
        # A conditional definition competes with the import.
        "from rules import clean\nif flag:\n    def clean():\n        pass\n"
        "def caller():\n    clean()\n",
        # Comprehension targets and assignment expressions stay conservative.
        "from rules import clean\ndef caller(items):\n    return [clean() for clean in items]\n",
        "from rules import clean\ndef caller(item):\n    if clean := item:\n        clean()\n",
    ],
)
def test_unproven_module_and_local_bindings_emit_no_call(text):
    edges, _ = parse(text, RULES)
    assert not calls(edges)


def test_conditional_star_import_blocks_global_call_targets():
    text = (
        "def helper():\n    pass\nif flag:\n    from unknown import *\n"
        "def caller():\n    helper()\n"
    )
    edges, _ = parse(text)
    assert not calls(edges)


def test_ambiguous_submodule_never_falls_back_to_its_package():
    documents = {
        "pkg/__init__.py": "",
        "pkg/rules.py": "def clean():\n    pass\n",
        "src/pkg/rules.py": "def clean():\n    pass\n",
    }
    edges, _ = parse("from pkg.rules import clean\ndef caller():\n    clean()\n", documents)
    assert not calls(edges)
    assert not any(rel == "imports" for _, rel, _ in edges)


def test_local_call_never_borrows_a_symbol_from_a_same_named_module():
    text = "def caller():\n    clean()\n"
    documents = {"rules.py": text, "src/rules.py": "def clean():\n    pass\n"}
    edges, _ = parse(text, documents, path="rules.py")
    assert not calls(edges)


@pytest.mark.parametrize(
    "body",
    [
        "    def clean(self):\n        pass\n    clean = replaced\n"
        "    def caller(self):\n        self.clean()\n",
        "    def clean(self):\n        pass\n    @classmethod\n"
        "    def caller(self):\n        self.clean()\n",
        "    def clean(self):\n        pass\n"
        "    def caller(self):\n        self = other\n        self.clean()\n",
        "    def clean(self):\n        pass\n"
        "    def caller(self):\n        self.clean = other\n        self.clean()\n",
        "    def clean(self):\n        pass\n"
        "    def caller(self):\n        return lambda self: self.clean()\n",
    ],
)
def test_unproven_receivers_emit_no_instance_call(body):
    edges, _ = parse("class A:\n" + body)
    assert not calls(edges)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("import rules\ndef caller():\n    rules.clean()\n", ("py:main.caller", "py:rules.clean")),
        (
            "def helper():\n    pass\ndef caller():\n    helper()\n",
            ("py:main.caller", "py:main.helper"),
        ),
        (
            "def outer():\n    def helper():\n        pass\n    helper()\n",
            ("py:main.outer", "py:main.outer.helper"),
        ),
        (
            "def helper():\n    pass\ndef outer():\n    def inner():\n        helper()\n"
            "    return inner\n",
            ("py:main.outer.inner", "py:main.helper"),
        ),
        # A class body is not an enclosing scope for its methods.
        (
            "from rules import clean\nclass A:\n    clean = None\n"
            "    def caller(self):\n        clean()\n",
            ("py:main.A.caller", "py:rules.clean"),
        ),
        # Class decorators do not change how a method's own receiver resolves.
        (
            "@decorated\nclass A:\n    def caller(self):\n        self.clean()\n"
            "    def clean(self):\n        pass\n",
            ("py:main.A.caller", "py:main.A.clean"),
        ),
    ],
)
def test_ordinary_links_are_retained(text, expected):
    edges, _ = parse(text, RULES)
    assert expected in calls(edges)


@pytest.mark.parametrize(
    "text",
    [
        "from flask import Flask\napp = Flask(__name__)\nfrom other import app\n"
        "@app.get('/x')\ndef x():\n    pass\n",
        "from flask import Flask\nif flag:\n    from fake import Flask\napp = Flask(__name__)\n"
        "@app.get('/x')\ndef x():\n    pass\n",
        "from flask import Flask\napp = Flask(__name__)\n"
        "@app.get('/x', methods=['POST'])\ndef x():\n    pass\n",
        "from flask import Flask\napp = Flask(__name__)\n"
        "@app.route('/x', '/y')\ndef x():\n    pass\n",
        "from flask import Flask\napp = Flask(__name__)\n"
        "@app.route('/x', methods=['GET', 'TRACE'])\ndef x():\n    pass\n",
        # Registration inside a factory or class body only happens if that code runs.
        "from flask import Flask\napp = Flask(__name__)\ndef factory():\n"
        "    @app.get('/x')\n    def x():\n        pass\n",
        "from flask import Flask\napp = Flask(__name__)\nclass Views:\n"
        "    @app.get('/x')\n    def x(self):\n        pass\n",
    ],
)
def test_unproven_route_registrations_are_omitted(text):
    edges, _ = parse(text)
    assert not routes(edges)


def test_literal_routes_keep_aliases_stacked_decorators_and_extra_keywords():
    text = (
        "from flask import Flask as F\napp = F(__name__)\n"
        "@app.route('/a', methods=['GET', 'post'], endpoint='a')\n@login_required\n"
        "def a():\n    pass\n"
        "@app.get('/b/<int:b_id>')\n@app.delete('/b/<int:b_id>')\ndef b(b_id):\n    pass\n"
    )
    edges, _ = parse(text)
    assert routes(edges) == {
        ("py:main.a", "api:GET /a"),
        ("py:main.a", "api:POST /a"),
        ("py:main.b", "api:GET /b/{b_id}"),
        ("py:main.b", "api:DELETE /b/{b_id}"),
    }


def test_resolved_imports_still_record_every_candidate_path():
    documents = {"pkg/__init__.py": "", "pkg/helpers.py": "def clean():\n    pass\n"}
    text = "from pkg.helpers import clean\ndef caller():\n    clean()\n"
    edges, dependencies = parse(text, documents)
    assert ("py:main.caller", "py:pkg.helpers.clean") in calls(edges)
    assert {
        "pkg/__init__.py",
        "src/pkg.py",
        "pkg/helpers.py",
        "pkg/helpers/__init__.py",
        "src/pkg/helpers.py",
        "src/pkg/helpers/__init__.py",
        "pkg/helpers/clean.py",
    } <= dependencies


def test_relative_import_candidates_follow_the_importing_package():
    _, dependencies = parse("from .helpers import clean\n", path="pkg/main.py")
    assert {"pkg/helpers.py", "pkg/helpers/__init__.py", "src/pkg/helpers.py"} <= dependencies


def test_import_candidates_never_escape_the_repository():
    _, dependencies = parse("from ... import clean\nimport os.path\n", path="pkg/main.py")
    assert dependencies
    assert all(not p.startswith("/") and ".." not in p.split("/") for p in dependencies)


def test_decorator_and_default_calls_resolve_in_the_enclosing_scope():
    # The decorator runs before `caller` exists, so its nested `clean` cannot be the callee.
    text = "from rules import clean\n@clean()\ndef caller():\n    def clean():\n        pass\n"
    edges, _ = parse(text, RULES)
    assert calls(edges) == {("py:main.caller", "py:rules.clean")}
    text = "from rules import clean\nclass A:\n    @clean()\n    def method(self):\n        pass\n"
    edges, _ = parse(text, RULES)
    assert calls(edges) == {("py:main.A.method", "py:rules.clean")}


@pytest.mark.parametrize(
    "text",
    [
        # A default value is evaluated at module scope and rebinds the import there.
        "from rules import clean\ndef configure(value=(clean := other)):\n    pass\n"
        "def caller():\n    clean()\n",
        # A class-level name shadows the import for decorators in that class body.
        "from rules import clean\nclass A:\n    clean = other\n    @clean()\n"
        "    def method(self):\n        pass\n",
        # A relative module named flask is not the Flask framework.
        "from .flask import Flask\napp = Flask(__name__)\n@app.get('/x')\ndef x():\n    pass\n",
    ],
)
def test_header_bindings_and_lookalike_frameworks_emit_no_link(text):
    edges, _ = parse(text, RULES, path="pkg/main.py")
    assert not calls(edges) and not routes(edges)


def test_relative_imports_under_non_identifier_directories_keep_candidates():
    _, dependencies = parse("from .helpers import clean\n", path="my-app/main.py")
    assert {"my-app/helpers.py", "src/my-app/helpers.py"} <= dependencies
