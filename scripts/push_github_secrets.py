"""Publica secretos y variables de `.env` en el environment de GitHub.

Lee `nutriplan/.env` y usa GitHub CLI (`gh`) para cargar:

- secretos: ``GEMINI_API_KEY``, ``OPENROUTER_API_KEY``, ``MONGO_URI``,
  ``AWS_ROLE_ARN``;
- variables: ``AWS_REGION``, ``ECR_REPOSITORY``, ``CLOUDFORMATION_STACK``,
  ``LLM_PROVIDER``.

Nunca imprime los valores. Requiere `gh` autenticado con permisos de
administracion del repositorio:

    winget install --id GitHub.cli
    gh auth login
    uv run --project backend python scripts/push_github_secrets.py

Antes, crea el environment `production` en
`Settings -> Environments` del repositorio.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SECRET_NAMES = ("GEMINI_API_KEY", "OPENROUTER_API_KEY", "MONGO_URI", "AWS_ROLE_ARN")
VARIABLE_NAMES = ("AWS_REGION", "ECR_REPOSITORY", "CLOUDFORMATION_STACK", "LLM_PROVIDER")
GH_FALLBACKS = (
    Path(r"C:\Program Files\GitHub CLI\gh.exe"),
    Path(r"C:\Program Files (x86)\GitHub CLI\gh.exe"),
)


def find_gh() -> str | None:
    found = shutil.which("gh")
    if found:
        return found
    for candidate in GH_FALLBACKS:
        if candidate.exists():
            return str(candidate)
    return None


def parse_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        raise SystemExit(f"error: no existe {path}")
    for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def run_gh(args: list[str]) -> None:
    gh = find_gh()
    if gh is None:
        raise SystemExit("error: GitHub CLI no esta disponible")
    completed = subprocess.run([gh, *args], check=False, text=True, capture_output=True)
    if completed.returncode != 0:
        message = completed.stderr.strip() or completed.stdout.strip()
        raise SystemExit(f"error de gh: {message}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", default=str(PROJECT_ROOT / ".env"))
    parser.add_argument("--environment", default="production")
    parser.add_argument("--repo", default=None, help="owner/repo; por defecto el remoto actual")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    if not args.dry_run and find_gh() is None:
        print(
            "error: GitHub CLI no esta instalado. "
            "Instala con `winget install --id GitHub.cli` y ejecuta `gh auth login`.",
            file=sys.stderr,
        )
        return 2

    values = parse_env(Path(args.env_file))
    repo_args = ["--repo", args.repo] if args.repo else []
    env_args = ["--env", args.environment] if args.environment else []

    planned: list[tuple[str, str, str]] = []
    for name in SECRET_NAMES:
        value = values.get(name, "")
        if not value:
            continue
        if name == "MONGO_URI" and value.startswith(("mongodb://localhost", "mongodb://127.")):
            print(f"omitido {name}: apunta a MongoDB local, no a Atlas")
            continue
        planned.append(("secret", name, value))
    for name in VARIABLE_NAMES:
        value = values.get(name, "")
        if value:
            planned.append(("variable", name, value))

    if not planned:
        print("no hay valores para publicar; completa .env primero")
        return 1

    for kind, name, value in planned:
        verb = "secret" if kind == "secret" else "variable"
        print(f"{'[dry-run] ' if args.dry_run else ''}{verb}: {name}")
        if args.dry_run:
            continue
        run_gh([verb, "set", name, *repo_args, *env_args, "--body", value])

    if not args.dry_run:
        print(f"publicados {len(planned)} valores en el environment '{args.environment}'")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
