import type { AppStep } from "../api/types";

const STEPS: Array<{ id: AppStep; label: string; hint: string }> = [
  { id: "request", label: "Solicitud", hint: "Texto en lenguaje natural" },
  { id: "review", label: "Revision", hint: "Perfil propuesto" },
  { id: "plan", label: "Plan", hint: "Semana verificada" },
];

const ORDER: AppStep[] = ["request", "review", "plan"];

export function Stepper({ current }: { current: AppStep }) {
  const currentIndex = ORDER.indexOf(current);
  return (
    <ol className="grid grid-cols-3 gap-2" aria-label="Progreso del flujo">
      {STEPS.map((step, index) => {
        const done = index < currentIndex;
        const active = index === currentIndex;
        return (
          <li
            key={step.id}
            className={`rounded-xl border px-3 py-2 transition ${
              active
                ? "border-emerald-300 bg-emerald-50"
                : done
                  ? "border-emerald-100 bg-white"
                  : "border-stone-200 bg-white/60"
            }`}
            aria-current={active ? "step" : undefined}
          >
            <div className="flex items-center gap-2">
              <span
                className={`flex h-6 w-6 items-center justify-center rounded-full text-xs font-semibold ${
                  done
                    ? "bg-emerald-600 text-white"
                    : active
                      ? "bg-emerald-100 text-emerald-700 ring-2 ring-emerald-500"
                      : "bg-stone-100 text-stone-500"
                }`}
              >
                {done ? "✓" : index + 1}
              </span>
              <span
                className={`text-sm font-semibold ${
                  active ? "text-emerald-900" : done ? "text-stone-800" : "text-stone-500"
                }`}
              >
                {step.label}
              </span>
            </div>
            <p className="mt-1 hidden text-xs text-stone-500 sm:block">{step.hint}</p>
          </li>
        );
      })}
    </ol>
  );
}
