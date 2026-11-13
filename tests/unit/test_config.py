from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from kb.config import load_config


@pytest.fixture
def config_file(tmp_path, monkeypatch):
    for key in ("KB_DB_URL", "KB_READER_DB_URL", "KB_OLLAMA_URL", "KB_GITLEAKS_PATH"):
        monkeypatch.delenv(key, raising=False)
    config = tmp_path / "config" / "kb.yaml"
    config.parent.mkdir()
    config.write_text(
        yaml.safe_dump(
            {
                "db_url": "postgresql://owner:private@localhost/kb",
                "reader_db_url": "postgresql://reader:private@localhost/kb",
                "embed": {"active": "local", "models": {"local": {"provider": "ollama"}}},
                "generate": {"model": "coder"},
            }
        )
    )
    return config


def patch_config(path, **updates):
    data = yaml.safe_load(path.read_text())
    data.update(updates)
    path.write_text(yaml.safe_dump(data))


def test_defaults_and_project_relative_paths(config_file):
    cfg = load_config(config_file)
    assert cfg.project_root == config_file.parent.parent
    assert cfg.store.root == cfg.project_root / "data"
    assert cfg.embed.models["local"].dims == 1024
    assert cfg.generate.num_ctx == 8192
    assert cfg.gitleaks_path == "gitleaks"
    assert "private" not in repr(cfg)


def test_env_over_dotenv_over_yaml(config_file, monkeypatch):
    root = config_file.parent.parent
    (root / ".env").write_text(
        "KB_DB_URL=postgresql://dot:dot@localhost/kb\nKB_OLLAMA_URL=http://dotenv:11434\n"
    )
    monkeypatch.setenv("KB_DB_URL", "postgresql://env:env@localhost/kb")
    cfg = load_config(config_file)
    assert cfg.db_url == "postgresql://env:env@localhost/kb"
    assert cfg.ollama_url == "http://dotenv:11434"
    assert "KB_OLLAMA_URL" not in __import__("os").environ


def test_relative_scanner_and_store_paths(config_file):
    patch_config(config_file, gitleaks_path=".build/tools/gitleaks", store={"root": "artifacts"})
    cfg = load_config(config_file)
    assert Path(cfg.gitleaks_path) == cfg.project_root / ".build/tools/gitleaks"
    assert cfg.store.root == cfg.project_root / "artifacts"


@pytest.mark.parametrize("payload", ["[]", "null", "hello", "foo: ["])
def test_invalid_yaml(config_file, payload):
    config_file.write_text(payload)
    with pytest.raises(ValueError):
        load_config(config_file)


@pytest.mark.parametrize(
    "section",
    [
        {"chunking": {"target_min": 900, "target_max": 800}},
        {"chunking": {"hard_max": 500}},
        {"search": {"final_k": 0}},
        {"search": {"graph_hops": -1}},
        {"sync": {"poll_seconds": 0}},
        {"acl": {"default_groups": []}},
        {"acl": {"default_groups": [""]}},
        {"acl": {"default_groups": ["public,private"]}},
        {"store": {"kind": "s3"}},
        {"ollama_url": "ftp://localhost"},
        {"ollama_url": "http://user:secret@localhost"},
        {"db_url": "sqlite:///kb.db"},
        {"typo_setting": 1},
    ],
)
def test_invalid_settings(config_file, section):
    patch_config(config_file, **section)
    with pytest.raises(ValidationError):
        load_config(config_file)


@pytest.mark.parametrize(
    "active,model",
    [
        ("missing", {"provider": "ollama"}),
        ("local", {"provider": "ollama", "enabled": False}),
        ("local", {"provider": "ollama", "dims": 512}),
        ("local", {"provider": "bedrock"}),
    ],
)
def test_invalid_embedding_configuration(config_file, active, model):
    patch_config(config_file, embed={"active": active, "models": {"local": model}})
    with pytest.raises(ValidationError):
        load_config(config_file)


def test_empty_environment_override_is_not_silently_ignored(config_file, monkeypatch):
    monkeypatch.setenv("KB_DB_URL", "")
    with pytest.raises(ValidationError):
        load_config(config_file)


def test_example_configuration():
    cfg = load_config(Path(__file__).parents[2] / "config/kb.yaml")
    assert not cfg.embed.models["titan-v2"].enabled
    assert cfg.embed.active == "qwen3-embedding:0.6b"
