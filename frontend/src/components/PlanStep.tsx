import type { VerificationReport, WeeklyPlan } from "../api/types";
import {
  checkTone,
  formatGrams,
  formatKcal,
  formatNumber,
  formatPercent,
  nutritionRows,
  outcomeLabel,
  ratioTone,
  ruleLabel,
  SLOT_LABELS,
  solverTone,
} from "../lib/format";
import { Alert } from "./Alert";

export function PlanStep({
  plan,
  verification,
  reverifyBusy,
  error,
  onReverify,
  onRestart,
}: {
  plan: WeeklyPlan;
  verification: VerificationReport | null;
  reverifyBusy: boolean;
  error: string | null;
  onReverify: () => void;
  onRestart: () => void;
}) {
  const report = verification ?? plan.verification ?? null;
  const days = plan.days ?? [];
  const rows = nutritionRows(plan.daily_average, plan.profile.targets);
  const passed = report?.overall_status === "PASS";

  return (
    <div className="space-y-6">
      <section
        className={`rounded-2xl border p-5 shadow-sm sm:p-7 ${
          passed
            ? "border-emerald-200 bg-emerald-50/60"
            : "border-rose-200 bg-rose-50/60"
        }`}
      >
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wide text-stone-500">
              Resultado del plan
            </p>
            <h2 className="mt-1 text-2xl font-semibold text-stone-900">
              {report ? outcomeLabel(report.outcome) : "Plan generado"}
            </h2>
            <p className="mt-1 text-sm text-stone-600">
              Plan <span className="font-mono">{plan.id}</span>
              {plan.request_id ? (
                <>
                  {" "}
                  · solicitud <span className="font-mono">{plan.request_id}</span>
                </>
              ) : null}
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <span
              className={`rounded-full border px-3 py-1 text-xs font-semibold ${solverTone(
                plan.solver.status,
              )}`}
            >
              Solver: {plan.solver.status}
            </span>
            {report ? (
              <span
                className={`rounded-full border px-3 py-1 text-xs font-semibold ${
                  passed
                    ? "border-emerald-300 bg-white text-emerald-700"
                    : "border-rose-300 bg-white text-rose-700"
                }`}
              >
                Verificacion: {report.overall_status}
              </span>
            ) : null}
          </div>
        </div>

        {error ? (
          <div className="mt-4">
            <Alert tone="error" title="No se pudo reverificar">
              {error}
            </Alert>
          </div>
        ) : null}

        <dl className="mt-5 grid gap-3 sm:grid-cols-3">
          <div className="rounded-xl border border-white/70 bg-white/80 px-4 py-3">
            <dt className="text-xs text-stone-500">Reglas aprobadas</dt>
            <dd className="mt-1 text-xl font-semibold text-stone-900">
              {report ? report.passed_rules : "—"}
            </dd>
          </div>
          <div className="rounded-xl border border-white/70 bg-white/80 px-4 py-3">
            <dt className="text-xs text-stone-500">Reglas fallidas</dt>
            <dd className="mt-1 text-xl font-semibold text-stone-900">
              {report ? report.failed_rules : "—"}
            </dd>
          </div>
          <div className="rounded-xl border border-white/70 bg-white/80 px-4 py-3">
            <dt className="text-xs text-stone-500">Tiempo de resolucion</dt>
            <dd className="mt-1 text-xl font-semibold text-stone-900">
              {formatNumber(plan.solver.solve_time_sec, 2)} s
            </dd>
          </div>
        </dl>

        <div className="mt-4 flex flex-col gap-3 sm:flex-row">
          <button
            type="button"
            disabled={reverifyBusy}
            onClick={onReverify}
            className="rounded-xl border border-stone-300 bg-white px-4 py-2.5 text-sm font-semibold text-stone-700 transition hover:bg-stone-50 disabled:cursor-not-allowed disabled:text-stone-400"
          >
            {reverifyBusy ? "Verificando..." : "Reverificar plan"}
          </button>
          <button
            type="button"
            onClick={onRestart}
            className="flex-1 rounded-xl bg-emerald-700 px-4 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-emerald-800"
          >
            Nueva solicitud
          </button>
        </div>
      </section>

      <section className="rounded-2xl border border-stone-200 bg-white p-5 shadow-sm sm:p-7">
        <h3 className="text-lg font-semibold text-stone-900">Promedio diario</h3>
        <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {rows.map((row) => (
            <div key={row.key} className="rounded-xl border border-stone-200 px-4 py-3">
              <p className="text-xs font-medium text-stone-500">{row.label}</p>
              <p className="mt-1 text-lg font-semibold text-stone-900">
                {formatNumber(row.value, 0)} {row.unit}
              </p>
              {row.target !== null ? (
                <p className="mt-1 text-xs text-stone-500">
                  Objetivo {formatNumber(row.target, 0)} {row.unit}
                </p>
              ) : null}
              <span
                className={`mt-2 inline-block rounded-full px-2 py-0.5 text-xs font-semibold ${ratioTone(
                  row.ratio,
                )}`}
              >
                {row.ratio === null ? "sin objetivo" : formatPercent(row.ratio)}
              </span>
            </div>
          ))}
        </div>
      </section>

      {report ? (
        <section className="rounded-2xl border border-stone-200 bg-white p-5 shadow-sm sm:p-7">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h3 className="text-lg font-semibold text-stone-900">Auditoria independiente</h3>
            <p className="text-xs text-stone-500">
              Recalculado: {formatKcal(report.recalculated_daily_average.energy_kcal)} promedio
            </p>
          </div>
          <ul className="mt-4 grid gap-2 md:grid-cols-2">
            {report.checks.map((check) => (
              <li
                key={check.rule}
                className={`rounded-xl border px-3 py-2 text-sm ${checkTone(check.status)}`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold">{ruleLabel(check.rule)}</span>
                  <span className="text-xs font-bold uppercase tracking-wide">{check.status}</span>
                </div>
                <p className="mt-1 text-xs leading-relaxed opacity-90">{check.message}</p>
                {check.violations && check.violations.length > 0 ? (
                  <ul className="mt-1 list-disc space-y-0.5 pl-4 text-xs">
                    {check.violations.slice(0, 4).map((item) => (
                      <li key={item}>{item}</li>
                    ))}
                  </ul>
                ) : null}
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      {days.length > 0 ? (
        <section className="space-y-4">
          <h3 className="text-lg font-semibold text-stone-900">Plan semanal</h3>
          <div className="grid gap-4 lg:grid-cols-2">
            {days.map((day) => (
              <article
                key={day.day_index}
                className="rounded-2xl border border-stone-200 bg-white p-4 shadow-sm"
              >
                <div className="flex items-baseline justify-between gap-2">
                  <h4 className="text-base font-semibold capitalize text-stone-900">{day.label}</h4>
                  <span className="text-xs font-medium text-stone-500">
                    {formatKcal(day.totals.energy_kcal)}
                  </span>
                </div>
                <div className="mt-3 space-y-3">
                  {day.meals.map((meal) => (
                    <div key={meal.slot}>
                      <div className="flex items-center justify-between gap-2">
                        <p className="text-xs font-semibold uppercase tracking-wide text-emerald-700">
                          {SLOT_LABELS[meal.slot]}
                        </p>
                        <span className="text-xs text-stone-500">
                          {formatKcal(meal.totals.energy_kcal)}
                        </span>
                      </div>
                      <ul className="mt-1 space-y-1">
                        {(meal.items ?? []).map((item) => (
                          <li
                            key={`${meal.slot}-${item.food_id}`}
                            className="flex items-baseline justify-between gap-2 text-sm text-stone-700"
                          >
                            <span>{item.name}</span>
                            <span className="shrink-0 font-medium text-stone-500">
                              {formatGrams(item.grams)}
                            </span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  ))}
                </div>
              </article>
            ))}
          </div>
        </section>
      ) : null}

      {plan.warnings && plan.warnings.length > 0 ? (
        <Alert tone="warning" title="Advertencias del plan">
          <ul className="list-disc space-y-1 pl-4">
            {plan.warnings.map((warning) => (
              <li key={warning}>{warning}</li>
            ))}
          </ul>
        </Alert>
      ) : null}
    </div>
  );
}
