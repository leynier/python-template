"""Every provider and store combination must render importable, sorted modules."""

import ast
import subprocess
import sys
from collections.abc import Iterator
from itertools import product
from pathlib import Path

import pytest
import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

ROOT = Path(__file__).parents[1]
MODULE_DIR = ROOT / "template/src/{{ module_name }}"
QUESTIONS = yaml.safe_load((ROOT / "copier.yml").read_text())


def choices(question: str) -> list[str]:
    return list(QUESTIONS[question]["choices"].values())


def provider_answers() -> Iterator[dict[str, str]]:
    for capability in ("agents", "inference", "rag"):
        embeddings = choices("embedding_provider") if capability == "rag" else [""]
        for model, embedding in product(choices("model_provider"), embeddings):
            yield {
                "ai_capabilities": capability,
                "model_provider": model,
                "embedding_provider": embedding,
            }


def store_answers() -> Iterator[dict[str, str]]:
    names = (
        "sql_store",
        "document_store",
        "vector_store",
        "graph_store",
        "cache_store",
        "sql_abstraction",
    )
    for values in product(*map(choices, names)):
        # Without any store, copier.yml skips data.py altogether.
        if set(values[:-1]) != {"none"}:
            yield {
                "module_name": "demo_project",
                **dict(zip(names, values, strict=True)),
            }


@pytest.mark.parametrize(
    ("filename", "combinations"),
    [("providers.py", provider_answers), ("data.py", store_answers)],
)
def test_selected_imports_render_valid_python(
    tmp_path: Path, filename: str, combinations
) -> None:
    """Rendered modules parse and keep the generated project's lint clean."""
    (source,) = MODULE_DIR.glob(f"*%}}{filename}{{%*.jinja")
    template = Environment(
        loader=FileSystemLoader(MODULE_DIR),
        autoescape=select_autoescape(),
        keep_trailing_newline=True,
        undefined=StrictUndefined,
    ).get_template(source.name)

    rendered = {template.render(answers): answers for answers in combinations()}
    for index, (code, answers) in enumerate(rendered.items()):
        try:
            ast.parse(code)
        except SyntaxError as error:
            pytest.fail(f"{filename} is invalid for {answers}: {error}")
        (tmp_path / f"module_{index}.py").write_text(code)

    for command in (["check", "--select", "E,W,F,I"], ["format", "--check"]):
        result = subprocess.run(
            [sys.executable, "-m", "ruff", *command, "--isolated", "--quiet", "."],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, result.stdout[:4000] + result.stderr[:4000]
