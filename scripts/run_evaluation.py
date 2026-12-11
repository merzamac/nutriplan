"""Ejecuta el banco de 40 casos de evaluacion experimental (Fase 6).

El runner admite tres modos de interprete:

- ``reference``: no llama a ningun LLM. Usa el perfil de referencia confirmado
  para medir optimizacion, verificacion y deteccion de infactibilidad. Es el
  modo reproducible por defecto cuando no hay claves configuradas.
- ``llm``: interpreta cada solicitud con el proveedor/modelo configurado,
  compara contra el perfil de referencia y luego optimiza el perfil confirmado.
- ``mock``: usa un interprete determinista construido con el perfil de
  referencia; sirve como prueba de humo del pipeline sin red.

Uso:

    uv run --project backend python scripts/run_evaluation.py
    uv run --project backend python scripts/run_evaluation.py --interpreter llm \\
        --provider gemini --model gemini-2.5-flash

Los resultados se guardan siempre en ``data/evaluation/runs/`` (JSON y CSV) y,
si hay conexion disponible, en la coleccion ``evaluation_runs`` de MongoDB.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import hashlib
import json
import statistics
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.core.config import settings
from app.interpreter.base import Interpreter
from app.interpreter.factory import SettingsInterpreterFactory
from app.interpreter.mock import MockInterpreter
from app.interpreter.validator import validate_profile
from app.optimizer.weekly import WeeklyPlanOptimizer
from app.repositories.food_repository import JsonFoodRepository
from app.schemas.profile import (
    LLMProfileDraft,
    NutritionProfile,
    Provider,
)
from app.verifier.audit import PlanVerifier

CASES_PATH = PROJECT_ROOT / "data" / "evaluation" / "cases_40.json"
RUNS_DIR = PROJECT_ROOT / "data" / "evaluation" / "runs"
NUMERIC_FIELDS = ("target_kcal", "protein_g", "carbs_g", "fat_g")
SET_FIELDS = ("excluded_categories", "excluded_tags")


def _now() -> datetime:
    return datetime.now(UTC)


def _catalog_hash() -> str:
    return hashlib.sha256(settings.catalog_path.read_bytes()).hexdigest()


def _display_path(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(PROJECT_ROOT))
    except ValueError:
        return str(path.resolve())


def _draft_from_profile(profile: NutritionProfile) -> LLMProfileDraft:
    """Construye un borrador identico al perfil de referencia (modo mock)."""
    return LLMProfileDraft(
        target_kcal=profile.targets.target_kcal,
        protein_g=profile.targets.protein_g,
        carbs_g=profile.targets.carbs_g,
        fat_g=profile.targets.fat_g,
        excluded_categories=list(profile.constraints.excluded_categories),
        excluded_tags=list(profile.constraints.excluded_tags),
        excluded_foods=list(profile.constraints.excluded_foods),
        preferred_items=list(profile.constraints.preferred_items),
        frequency_limits=list(profile.constraints.frequency_limits),
        ambiguities=list(profile.signals.ambiguities),
        missing_fields=list(profile.signals.missing_fields),
        detected_conflicts=list(profile.signals.detected_conflicts),
    )


def _compare_numeric(actual: float | None, expected: float | None, tolerance: float) -> bool:
    if expected is None:
        return actual is None
    if actual is None:
        return False
    return abs(actual - expected) <= max(abs(expected) * tolerance, 1.0)


def _compare_detail(actual: str, expected: str) -> bool:
    def normalize(value: str) -> str:
        import unicodedata

        decomposed = unicodedata.normalize("NFKD", value)
        return "".join(c for c in decomposed if not unicodedata.combining(c)).lower()

    return normalize(expected) in normalize(actual) or normalize(actual) in normalize(expected)


def interpretation_fidelity(
    draft: LLMProfileDraft,
    reference: NutritionProfile,
    tolerance: float = 0.05,
) -> dict[str, Any]:
    """Compara el borrador del LLM con el perfil de referencia."""
    checks: dict[str, bool] = {}

    for field in NUMERIC_FIELDS:
        expected = getattr(reference.targets, field)
        actual = getattr(draft, field)
        checks[field] = _compare_numeric(actual, expected, tolerance)

    for field in SET_FIELDS:
        expected = set(getattr(reference.constraints, field))
        actual = set(getattr(draft, field))
        checks[field] = actual == expected

    expected_foods = reference.constraints.excluded_foods
    if expected_foods:
        checks["excluded_foods"] = all(
            any(_compare_detail(item, term) for item in draft.excluded_foods)
            for term in expected_foods
        )

    expected_preferred = [rule.item for rule in reference.constraints.preferred_items]
    if expected_preferred:
        actual_preferred = [rule.item for rule in draft.preferred_items]
        checks["preferred_items"] = all(
            any(_compare_detail(item, term) for item in actual_preferred)
            for term in expected_preferred
        )

    correct = sum(1 for value in checks.values() if value)
    return {
        "checks": checks,
        "correct": correct,
        "total": len(checks),
        "accuracy": correct / len(checks) if checks else 1.0,
        "exact": correct == len(checks),
    }


def _new_mock(case: dict[str, Any]) -> MockInterpreter:
    profile = NutritionProfile.model_validate(case["reference_profile"])
    return MockInterpreter(draft=_draft_from_profile(profile))


def _interpretation_ok(
    case: dict[str, Any], validation: Any, profile: NutritionProfile
) -> bool:
    category = case["category"]
    if category == "ambiguous":
        return bool(
            profile.signals.ambiguities and validation.ready_for_optimization is False
        )
    if category == "missing":
        return bool(
            (
                "target_kcal" in profile.signals.missing_fields
                or profile.targets.target_kcal is None
            )
            and validation.ready_for_optimization is False
        )
    return validation.ready_for_optimization is True


def _plan_expectation_ok(case: dict[str, Any], result: dict[str, Any]) -> bool:
    category = case["category"]
    plan = result.get("plan")
    if category == "complete":
        if not plan:
            return False
        return plan["solver_status"] == "optimal" and plan["outcome"] == "verified_pass"
    if category == "incompatible":
        if not plan:
            return False
        return plan["solver_status"] == "infeasible" or plan["outcome"] == "infeasible_proven"
    return plan is None


async def _run_case(
    case: dict[str, Any],
    *,
    interpreter_mode: str,
    optimizer: WeeklyPlanOptimizer,
    verifier: PlanVerifier,
    foods: JsonFoodRepository,
    interpreter: Interpreter | None,
) -> dict[str, Any]:
    reference = NutritionProfile.model_validate(case["reference_profile"])
    started = time.perf_counter()
    result: dict[str, Any] = {
        "id": case["id"],
        "category": case["category"],
        "expect": case["expect"],
        "raw_text": case["raw_text"],
        "notes": case.get("notes", ""),
        "interpretation": None,
        "validation": None,
        "plan": None,
        "times_ms": {},
    }

    interpreted_profile = reference
    validation = validate_profile(reference, foods)
    result["validation"] = validation.model_dump(mode="json")
    result["interpretation_ok"] = _interpretation_ok(case, validation, reference)
    result["interpretation_mode"] = interpreter_mode

    if interpreter_mode != "reference":
        assert interpreter is not None
        interp_started = time.perf_counter()
        try:
            raw = await interpreter.interpret(case["raw_text"])
            interpreted_profile = raw.draft.to_profile()
            validation = validate_profile(interpreted_profile, foods)
            latency_ms = round((time.perf_counter() - interp_started) * 1000, 2)
            fidelity = interpretation_fidelity(raw.draft, reference)
            result["interpretation"] = {
                "provider": raw.provider,
                "model": raw.resolved_model or raw.requested_model,
                "prompt_version": raw.prompt_version,
                "latency_ms": latency_ms,
                "fidelity": fidelity,
                "draft": raw.draft.model_dump(mode="json"),
                "profile": interpreted_profile.model_dump(mode="json"),
                "validation": validation.model_dump(mode="json"),
                "raw_response": raw.raw_response,
            }
            result["times_ms"]["interpretation"] = latency_ms
            result["interpretation_ok"] = _interpretation_ok(
                case, validation, interpreted_profile
            )
        except Exception as error:  # noqa: BLE001 - el caso debe registrarse, no abortar
            latency_ms = round((time.perf_counter() - interp_started) * 1000, 2)
            result["interpretation"] = {
                "error": f"{type(error).__name__}: {error}",
                "latency_ms": latency_ms,
            }
            result["times_ms"]["interpretation"] = latency_ms
            result["interpretation_ok"] = False
            result["error"] = f"interpretacion: {type(error).__name__}: {error}"

    category = case["category"]
    if category in {"ambiguous", "missing"}:
        result["times_ms"]["total"] = round((time.perf_counter() - started) * 1000, 2)
        result["passed"] = bool(result["interpretation_ok"] and result.get("plan") is None)
        return result

    optimized_started = time.perf_counter()
    try:
        plan = optimizer.generate(reference)
        result["times_ms"]["optimization"] = round(
            (time.perf_counter() - optimized_started) * 1000, 2
        )
        verified_started = time.perf_counter()
        report = verifier.verify(plan)
        result["times_ms"]["verification"] = round(
            (time.perf_counter() - verified_started) * 1000, 2
        )
        result["plan"] = {
            "plan_id": plan.id,
            "solver_status": plan.solver.status,
            "solver_message": plan.solver.message,
            "solve_time_sec": plan.solver.solve_time_sec,
            "has_solution": plan.solver.has_solution,
            "outcome": report.outcome,
            "verification_status": report.overall_status,
            "passed_rules": report.passed_rules,
            "failed_rules": report.failed_rules,
            "checks": [check.model_dump(mode="json") for check in report.checks],
            "daily_average": plan.daily_average.model_dump(mode="json"),
        }
        result["plan_expectation_ok"] = _plan_expectation_ok(case, result)
    except Exception as error:  # noqa: BLE001
        result["times_ms"]["optimization"] = round(
            (time.perf_counter() - optimized_started) * 1000, 2
        )
        result["error"] = f"optimizacion: {type(error).__name__}: {error}"
        result["plan_expectation_ok"] = False

    result["times_ms"]["total"] = round((time.perf_counter() - started) * 1000, 2)
    result["passed"] = bool(result["interpretation_ok"] and result.get("plan_expectation_ok"))
    return result


def _mean(values: list[float]) -> float | None:
    return round(statistics.mean(values), 2) if values else None


def _rate(values: list[bool]) -> float | None:
    return round(sum(1 for value in values if value) / len(values), 4) if values else None


def aggregate(results: list[dict[str, Any]], interpreter_mode: str) -> dict[str, Any]:
    by_category: dict[str, list[dict[str, Any]]] = {}
    for result in results:
        by_category.setdefault(result["category"], []).append(result)

    complete = by_category.get("complete", [])
    ambiguous = by_category.get("ambiguous", [])
    missing = by_category.get("missing", [])
    incompatible = by_category.get("incompatible", [])

    feasible_plans = [result for result in complete if result.get("plan")]
    interpretation_times = [
        result["times_ms"]["interpretation"]
        for result in results
        if "interpretation" in result["times_ms"]
    ]
    optimization_times = [
        result["times_ms"]["optimization"]
        for result in results
        if "optimization" in result["times_ms"]
    ]
    verification_times = [
        result["times_ms"]["verification"]
        for result in results
        if "verification" in result["times_ms"]
    ]
    total_times = [result["times_ms"]["total"] for result in results if "total" in result["times_ms"]]

    fidelity_values = [
        result["interpretation"]["fidelity"]["accuracy"]
        for result in complete
        if result.get("interpretation")
        and "fidelity" in result["interpretation"]
    ]

    return {
        "cases_total": len(results),
        "cases_passed": sum(1 for result in results if result.get("passed")),
        "pass_rate": _rate([bool(result.get("passed")) for result in results]),
        "by_category": {
            category: {
                "cases": len(items),
                "passed": sum(1 for item in items if item.get("passed")),
                "pass_rate": _rate([bool(item.get("passed")) for item in items]),
            }
            for category, items in by_category.items()
        },
        "interpretation": {
            "mode": interpreter_mode,
            "cases_evaluated": len(fidelity_values)
            if interpreter_mode != "reference"
            else 0,
            "field_accuracy_mean": _mean(fidelity_values),
            "cases_with_detection_ok": sum(
                1 for result in results if result.get("interpretation_ok")
            ),
            "detection_rate": _rate([bool(result.get("interpretation_ok")) for result in results]),
        },
        "planning": {
            "planned_cases": len(feasible_plans),
            "optimal_rate": _rate(
                [result["plan"]["solver_status"] == "optimal" for result in feasible_plans]
            ),
            "verification_pass_rate": _rate(
                [result["plan"]["outcome"] == "verified_pass" for result in feasible_plans]
            ),
        },
        "detection": {
            "ambiguous_detected_rate": _rate(
                [bool(result.get("interpretation_ok")) for result in ambiguous]
            ),
            "missing_detected_rate": _rate(
                [bool(result.get("interpretation_ok")) for result in missing]
            ),
            "infeasible_detected_rate": _rate(
                [
                    bool(
                        result.get("plan")
                        and (
                            result["plan"]["solver_status"] == "infeasible"
                            or result["plan"]["outcome"] == "infeasible_proven"
                        )
                    )
                    for result in incompatible
                ]
            ),
        },
        "timing_ms": {
            "interpretation_mean": _mean(interpretation_times),
            "optimization_mean": _mean(optimization_times),
            "verification_mean": _mean(verification_times),
            "total_mean": _mean(total_times),
        },
    }


def _write_exports(run: dict[str, Any], output_dir: Path) -> tuple[Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / f"{run['run_id']}.json"
    csv_path = output_dir / f"{run['run_id']}.csv"
    json_path.write_text(json.dumps(run, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    fields = [
        "case_id",
        "category",
        "expect",
        "passed",
        "interpretation_ok",
        "validation_ready",
        "solver_status",
        "verification_outcome",
        "verification_status",
        "interpretation_ms",
        "optimization_ms",
        "verification_ms",
        "total_ms",
        "error",
    ]
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for result in run["cases"]:
            plan = result.get("plan") or {}
            writer.writerow(
                {
                    "case_id": result["id"],
                    "category": result["category"],
                    "expect": result["expect"],
                    "passed": result.get("passed"),
                    "interpretation_ok": result.get("interpretation_ok"),
                    "validation_ready": (result.get("validation") or {}).get(
                        "ready_for_optimization"
                    ),
                    "solver_status": plan.get("solver_status", ""),
                    "verification_outcome": plan.get("outcome", ""),
                    "verification_status": plan.get("verification_status", ""),
                    "interpretation_ms": result["times_ms"].get("interpretation", ""),
                    "optimization_ms": result["times_ms"].get("optimization", ""),
                    "verification_ms": result["times_ms"].get("verification", ""),
                    "total_ms": result["times_ms"].get("total", ""),
                    "error": result.get("error", ""),
                }
            )
    return json_path, csv_path


def _store_mongo(run: dict[str, Any], uri: str, database: str) -> bool:
    try:
        from pymongo import MongoClient
    except ImportError:
        return False
    try:
        client: MongoClient[dict[str, Any]] = MongoClient(uri, serverSelectionTimeoutMS=2000)
        try:
            client.admin.command("ping")
            client[database]["evaluation_runs"].insert_one(dict(run))
        finally:
            client.close()
        return True
    except Exception as error:  # noqa: BLE001
        print(f"aviso: no se pudo guardar en MongoDB ({type(error).__name__}: {error})")
        return False


def _build_interpreter(
    mode: str,
    case: dict[str, Any],
    provider: Provider,
    model: str | None,
) -> Interpreter | None:
    if mode == "reference":
        return None
    if mode == "mock":
        return _new_mock(case)
    factory = SettingsInterpreterFactory(settings)
    return factory.create(provider, model)


async def run(args: argparse.Namespace) -> int:
    cases_path = Path(args.cases)
    payload = json.loads(cases_path.read_text(encoding="utf-8-sig"))
    cases = payload["cases"]
    if len(cases) != 40:
        print(f"aviso: el banco tiene {len(cases)} casos, se esperaban 40")

    foods = JsonFoodRepository(settings.catalog_path)
    optimizer = WeeklyPlanOptimizer(
        foods,
        time_limit_sec=args.solver_time_limit,
        mip_gap=settings.solver_mip_gap,
        solver_name=settings.solver_name,
        max_repetitions_per_food=settings.max_repetitions_per_food,
        min_items_per_meal=settings.min_items_per_meal,
        max_items_per_meal=settings.max_items_per_meal,
        processed_penalty=settings.solver_processed_penalty,
    )
    verifier = PlanVerifier(
        foods,
        max_repetitions_per_food=settings.max_repetitions_per_food,
        min_items_per_meal=settings.min_items_per_meal,
        max_items_per_meal=settings.max_items_per_meal,
    )

    if args.interpreter == "llm":
        adapter = _build_interpreter(
            "llm", cases[0], args.provider, args.model
        )
    else:
        adapter = None

    run_id = f"eval_{_now().strftime('%Y%m%dT%H%M%SZ')}"
    started_at = _now()
    print(
        f"evaluacion {run_id}: {len(cases)} casos, interprete={args.interpreter}, "
        f"catalogo={settings.catalog_path.name}"
    )

    results: list[dict[str, Any]] = []
    for index, case in enumerate(cases, start=1):
        interpreter = (
            adapter
            if args.interpreter == "llm"
            else _build_interpreter(args.interpreter, case, args.provider, args.model)
        )
        try:
            result = await _run_case(
                case,
                interpreter_mode=args.interpreter,
                optimizer=optimizer,
                verifier=verifier,
                foods=foods,
                interpreter=interpreter,
            )
        except Exception as error:  # noqa: BLE001 - un caso no debe abortar el banco
            result = {
                "id": case["id"],
                "category": case["category"],
                "expect": case["expect"],
                "raw_text": case["raw_text"],
                "notes": case.get("notes", ""),
                "passed": False,
                "interpretation_ok": False,
                "validation": None,
                "plan": None,
                "times_ms": {},
                "error": f"{type(error).__name__}: {error}",
            }
        results.append(result)
        status = "OK " if result.get("passed") else "FALLA"
        print(
            f"[{index:02d}/{len(cases)}] {case['id']} {case['category']:<12} "
            f"{status} solver={(result.get('plan') or {}).get('solver_status', '-')}"
        )

    finished_at = _now()
    run: dict[str, Any] = {
        "run_id": run_id,
        "started_at": started_at.isoformat(),
        "finished_at": finished_at.isoformat(),
        "duration_sec": round((finished_at - started_at).total_seconds(), 2),
        "interpreter_mode": args.interpreter,
        "provider": args.provider if args.interpreter == "llm" else None,
        "model": args.model if args.interpreter == "llm" else None,
        "dataset": {
            "path": _display_path(cases_path),
            "version": payload.get("version"),
            "cases": len(cases),
        },
        "catalog": {
            "path": settings.catalog_path.name,
            "sha256": _catalog_hash(),
            "foods": foods.count(),
        },
        "config": {
            "solver": settings.solver_name,
            "time_limit_sec": args.solver_time_limit,
            "mip_gap": settings.solver_mip_gap,
            "max_repetitions_per_food": settings.max_repetitions_per_food,
            "min_items_per_meal": settings.min_items_per_meal,
            "max_items_per_meal": settings.max_items_per_meal,
            "processed_penalty": settings.solver_processed_penalty,
        },
        "metrics": aggregate(results, args.interpreter),
        "cases": results,
    }

    json_path, csv_path = _write_exports(run, Path(args.output_dir))
    print(f"exportado: {json_path}")
    print(f"exportado: {csv_path}")

    stored = False
    if args.store in {"auto", "mongo"}:
        stored = _store_mongo(run, args.mongo_uri, args.mongo_db)
        if stored:
            print(f"guardado en MongoDB: {args.mongo_db}.evaluation_runs ({run_id})")
        elif args.store == "mongo":
            print("error: no se pudo escribir en MongoDB")
            return 1

    metrics = run["metrics"]
    print(
        f"resultado: {metrics['cases_passed']}/{metrics['cases_total']} casos OK "
        f"(tasa {metrics['pass_rate']})"
    )
    if args.fail_on_mismatch and metrics["cases_passed"] != metrics["cases_total"]:
        return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", default=str(CASES_PATH))
    parser.add_argument(
        "--interpreter",
        choices=["reference", "llm", "mock"],
        default="reference",
        help="reference: sin LLM; llm: proveedor real; mock: determinista",
    )
    parser.add_argument("--provider", choices=["gemini", "openrouter"], default=settings.llm_provider)
    parser.add_argument("--model", default=None)
    parser.add_argument("--solver-time-limit", type=int, default=settings.solver_time_limit_sec)
    parser.add_argument("--output-dir", default=str(RUNS_DIR))
    parser.add_argument("--store", choices=["auto", "mongo", "json"], default="auto")
    parser.add_argument("--mongo-uri", default=settings.mongo_uri)
    parser.add_argument("--mongo-db", default=settings.mongo_db_name)
    parser.add_argument(
        "--fail-on-mismatch",
        action="store_true",
        help="sale con codigo 1 si algun caso no cumple la expectativa",
    )
    args = parser.parse_args()
    if args.interpreter == "llm":
        key = (
            settings.gemini_api_key
            if args.provider == "gemini"
            else settings.openrouter_api_key
        )
        if key is None:
            print(
                f"error: falta la clave de {args.provider.upper()}; "
                "usa --interpreter reference o configura el secreto",
                file=sys.stderr,
            )
            return 2
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
