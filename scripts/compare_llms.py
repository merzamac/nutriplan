"""Compara el interprete LLM entre proveedores/modelos con casos dorados.

Uso:

    uv run --project backend python scripts/compare_llms.py \
        --provider gemini --model gemini-2.5-flash \
        --provider openrouter --model openrouter/free

Sin argumentos usa, para cada proveedor configurado, su modelo por defecto.
Requiere red y las API keys correspondientes en `.env`.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import unicodedata
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.core.config import settings  # noqa: E402
from app.interpreter.errors import LLMError  # noqa: E402
from app.interpreter.factory import SettingsInterpreterFactory  # noqa: E402
from app.interpreter.validator import validate_profile  # noqa: E402
from app.repositories.food_repository import JsonFoodRepository  # noqa: E402
from app.schemas.profile import LLMProfileDraft, Provider  # noqa: E402

GOLDEN_PATH = PROJECT_ROOT / "data" / "evaluation" / "requests_golden.json"
RESULTS_DIR = PROJECT_ROOT / "data" / "evaluation"
NUMERIC_FIELDS = ("target_kcal", "protein_g", "carbs_g", "fat_g")
SET_FIELDS = ("excluded_categories", "excluded_tags")


def normalize(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(char for char in decomposed if not unicodedata.combining(char)).lower()


def _contains(actual: list[str], expected: str) -> bool:
    needle = normalize(expected)
    return any(needle in normalize(item) or normalize(item) in needle for item in actual)


def evaluate_case(
    draft: LLMProfileDraft, case: dict[str, Any]
) -> dict[str, bool]:
    expected = case["expected"]
    tolerance = float(case.get("tolerance_pct", 0.05))
    checks: dict[str, bool] = {}

    for field in NUMERIC_FIELDS:
        if field not in expected:
            continue
        target = expected[field]
        actual = getattr(draft, field)
        if target is None:
            checks[field] = actual is None
        elif actual is None:
            checks[field] = False
        else:
            checks[field] = abs(actual - float(target)) <= abs(float(target)) * tolerance

    for field in SET_FIELDS:
        if field not in expected:
            continue
        checks[field] = set(getattr(draft, field)) == set(expected[field])

    if "excluded_foods" in expected:
        checks["excluded_foods"] = all(
            _contains(draft.excluded_foods, term) for term in expected["excluded_foods"]
        )

    if "preferred_items_must_include" in expected:
        ok = True
        for wanted in expected["preferred_items_must_include"]:
            matches = [
                rule
                for rule in draft.preferred_items
                if _contains([rule.item], wanted["item"])
                and (
                    wanted.get("meal_slot") is None
                    or rule.meal_slot == wanted["meal_slot"]
                )
            ]
            ok = ok and bool(matches)
        checks["preferred_items"] = ok

    if "ambiguities_min" in expected:
        checks["ambiguities"] = len(draft.ambiguities) >= int(expected["ambiguities_min"])

    return checks


def build_pairs(
    providers: list[str] | None, models: list[str] | None
) -> list[tuple[Provider, str | None]]:
    if not providers:
        return [
            (provider, None)
            for provider in ("gemini", "openrouter")
            if settings.is_configured(provider)
        ]
    if models and len(models) != len(providers):
        raise SystemExit("--model debe repetirse tantas veces como --provider")
    pairs: list[tuple[Provider, str | None]] = []
    for index, provider in enumerate(providers):
        model = models[index] if models else None
        pairs.append((provider, model))  # type: ignore[arg-type]
    return pairs


async def run(
    pairs: list[tuple[Provider, str | None]], cases: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    factory = SettingsInterpreterFactory(settings)
    foods = JsonFoodRepository(settings.catalog_path)
    records: list[dict[str, Any]] = []

    for provider, model in pairs:
        if not settings.is_configured(provider):
            print(f"[omitido] {provider}: sin API key configurada")
            continue
        interpreter = factory.create(provider, model)
        for case in cases:
            try:
                result = await interpreter.interpret(case["raw_text"])
                checks = evaluate_case(result.draft, case)
                report = validate_profile(result.draft.to_profile(), foods)
                records.append(
                    {
                        "provider": result.provider,
                        "requested_model": result.requested_model,
                        "resolved_model": result.resolved_model,
                        "case": case["id"],
                        "checks": checks,
                        "passed": all(checks.values()) if checks else True,
                        "structured_output_mode": result.structured_output_mode,
                        "latency_ms": result.latency_ms,
                        "total_tokens": result.token_usage.total_tokens,
                        "ready_for_optimization": report.ready_for_optimization,
                        "warnings": report.warnings,
                    }
                )
            except LLMError as error:
                records.append(
                    {
                        "provider": provider,
                        "requested_model": model or settings.default_model_for(provider),
                        "case": case["id"],
                        "checks": {},
                        "passed": False,
                        "error": str(error),
                    }
                )
    return records


def print_matrix(records: list[dict[str, Any]], case_ids: list[str]) -> None:
    groups: dict[tuple[str, str], dict[str, bool]] = {}
    for record in records:
        key = (record["provider"], record["requested_model"])
        groups.setdefault(key, {})[record["case"]] = bool(record["passed"])

    header = f"{'proveedor/modelo':<45} " + " ".join(f"{case:>5}" for case in case_ids)
    print(header)
    print("-" * len(header))
    for (provider, model), outcomes in groups.items():
        cells = " ".join(
            "OK" if outcomes.get(case) else "FALLA" for case in case_ids
        )
        print(f"{provider}/{model:<33} {cells}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Compara interpretes LLM.")
    parser.add_argument("--provider", action="append", choices=["gemini", "openrouter"])
    parser.add_argument("--model", action="append")
    arguments = parser.parse_args()

    payload = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
    cases: list[dict[str, Any]] = payload["cases"]
    pairs = build_pairs(arguments.provider, arguments.model)
    if not pairs:
        print("No hay proveedores configurados. Define GEMINI_API_KEY u OPENROUTER_API_KEY.")
        return 1

    records = asyncio.run(run(pairs, cases))
    print_matrix(records, [case["id"] for case in cases])

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
    output = RESULTS_DIR / f"comparison_{stamp}.json"
    output.write_text(
        json.dumps(
            {"generated_at": datetime.now(UTC).isoformat(), "results": records},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"\nResultados guardados en {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
