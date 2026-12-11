import type { ReviewSource } from "../api/types";
import {
  CATEGORIES,
  CATEGORY_LABELS,
  TAGS,
  TAG_LABELS,
  type Category,
  type ProfileForm,
  type Tag,
} from "../lib/profile";
import { formatPercent } from "../lib/format";
import { Alert } from "./Alert";

function Field({
  id,
  label,
  hint,
  value,
  onChange,
  suffix,
}: {
  id: string;
  label: string;
  hint?: string;
  value: string;
  onChange: (value: string) => void;
  suffix?: string;
}) {
  return (
    <div>
      <label htmlFor={id} className="text-sm font-semibold text-stone-800">
        {label}
      </label>
      <div className="mt-1 flex items-center gap-2">
        <input
          id={id}
          inputMode="decimal"
          value={value}
          onChange={(event) => onChange(event.target.value)}
          className="w-full rounded-xl border border-stone-300 bg-white px-3 py-2 text-sm text-stone-900 outline-none transition focus:border-emerald-500 focus:ring-4 focus:ring-emerald-100"
        />
        {suffix ? <span className="text-xs font-medium text-stone-500">{suffix}</span> : null}
      </div>
      {hint ? <p className="mt-1 text-xs text-stone-500">{hint}</p> : null}
    </div>
  );
}

export function ReviewStep({
  source,
  form,
  onFormChange,
  onConfirm,
  onBack,
  busy,
  error,
}: {
  source: ReviewSource;
  form: ProfileForm;
  onFormChange: (form: ProfileForm) => void;
  onConfirm: () => void;
  onBack: () => void;
  busy: boolean;
  error: string | null;
}) {
  const document = source.kind === "llm" ? source.document : null;
  const rawText = document ? document.raw_text : source.kind === "demo" ? source.rawText : "";
  const report = document?.validation_report;
  const ambiguities = document?.interpreted_profile.signals.ambiguities ?? [];
  const missingFields =
    document?.interpreted_profile.signals.missing_fields ?? report?.missing_fields ?? [];
  const conflicts = document?.interpreted_profile.signals.detected_conflicts ?? [];

  function update<K extends keyof ProfileForm>(key: K, value: ProfileForm[K]) {
    onFormChange({ ...form, [key]: value });
  }

  function toggleCategory(category: Category) {
    const next = form.excludedCategories.includes(category)
      ? form.excludedCategories.filter((item) => item !== category)
      : [...form.excludedCategories, category];
    update("excludedCategories", next);
  }

  function toggleTag(tag: Tag) {
    const next = form.excludedTags.includes(tag)
      ? form.excludedTags.filter((item) => item !== tag)
      : [...form.excludedTags, tag];
    update("excludedTags", next);
  }

  const ready = report?.ready_for_optimization ?? true;

  return (
    <section className="grid gap-6 lg:grid-cols-[1.3fr_0.7fr]">
      <div className="space-y-5 rounded-2xl border border-stone-200 bg-white p-5 shadow-sm sm:p-7">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="text-xl font-semibold text-stone-900">Revisa el perfil</h2>
            <p className="mt-1 text-sm text-stone-600">
              Ajusta los objetivos y restricciones antes de generar el plan. El perfil
              confirmado es lo que vera el optimizador.
            </p>
          </div>
          <span className="rounded-full bg-stone-100 px-3 py-1 text-xs font-semibold text-stone-600">
            {source.kind === "llm" ? "Interpretado por LLM" : "Modo demo"}
          </span>
        </div>

        {source.kind === "demo" ? (
          <Alert tone="info" title="Perfil de demostracion">
            Este perfil se construyo con reglas locales, no con un LLM. Revisa y ajusta
            los valores antes de continuar.
          </Alert>
        ) : null}

        {error ? (
          <Alert tone="error" title="No se pudo confirmar el perfil">
            {error}
          </Alert>
        ) : null}

        {report && !ready ? (
          <Alert tone="warning" title="El perfil requiere revision">
            <ul className="list-disc space-y-1 pl-4">
              {report.errors.map((item) => (
                <li key={item}>{item}</li>
              ))}
              {missingFields.map((item) => (
                <li key={item}>Falta: {item}</li>
              ))}
            </ul>
          </Alert>
        ) : null}

        {ambiguities.length > 0 ? (
          <Alert tone="warning" title="Ambiguedades detectadas">
            <ul className="list-disc space-y-1 pl-4">
              {ambiguities.map((item) => (
                <li key={`${item.fragment}-${item.field ?? ""}`}>
                  <span className="font-medium">“{item.fragment}”</span>: {item.reason}
                </li>
              ))}
            </ul>
          </Alert>
        ) : null}

        {conflicts.length > 0 ? (
          <Alert tone="error" title="Conflictos en la solicitud">
            <ul className="list-disc space-y-1 pl-4">
              {conflicts.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
          </Alert>
        ) : null}

        <div className="grid gap-4 sm:grid-cols-2">
          <Field
            id="target-kcal"
            label="Energia objetivo"
            suffix="kcal/dia"
            value={form.targetKcal}
            onChange={(value) => update("targetKcal", value)}
          />
          <Field
            id="protein"
            label="Proteinas"
            suffix="g/dia"
            value={form.proteinG}
            onChange={(value) => update("proteinG", value)}
          />
          <Field
            id="carbs"
            label="Carbohidratos"
            suffix="g/dia"
            value={form.carbsG}
            onChange={(value) => update("carbsG", value)}
          />
          <Field
            id="fat"
            label="Grasas"
            suffix="g/dia"
            value={form.fatG}
            onChange={(value) => update("fatG", value)}
          />
          <Field
            id="kcal-tolerance"
            label="Tolerancia energetica"
            suffix="%"
            hint="Margen aceptado sobre la energia objetivo."
            value={form.kcalTolerancePct}
            onChange={(value) => update("kcalTolerancePct", value)}
          />
          <Field
            id="macro-tolerance"
            label="Tolerancia de macros"
            suffix="%"
            hint="Margen aceptado en proteinas, grasas y carbohidratos."
            value={form.macroTolerancePct}
            onChange={(value) => update("macroTolerancePct", value)}
          />
        </div>

        {report?.energy ? (
          <div className="rounded-xl border border-stone-200 bg-stone-50 px-4 py-3 text-xs text-stone-600">
            Validacion energetica: declarado {Math.round(report.energy.declared_kcal)} kcal,
            estimado {Math.round(report.energy.estimated_kcal)} kcal (
            {formatPercent(report.energy.deviation_pct / 100)} de desviacion).
          </div>
        ) : null}

        <fieldset>
          <legend className="text-sm font-semibold text-stone-800">
            Categorias excluidas
          </legend>
          <div className="mt-2 flex flex-wrap gap-2">
            {CATEGORIES.map((category) => {
              const active = form.excludedCategories.includes(category);
              return (
                <button
                  key={category}
                  type="button"
                  aria-pressed={active}
                  onClick={() => toggleCategory(category)}
                  className={`rounded-full border px-3 py-1 text-xs font-medium transition ${
                    active
                      ? "border-rose-300 bg-rose-50 text-rose-700"
                      : "border-stone-200 bg-white text-stone-600 hover:border-stone-300"
                  }`}
                >
                  {CATEGORY_LABELS[category]}
                </button>
              );
            })}
          </div>
        </fieldset>

        <fieldset>
          <legend className="text-sm font-semibold text-stone-800">Etiquetas excluidas</legend>
          <div className="mt-2 flex flex-wrap gap-2">
            {TAGS.map((tag) => {
              const active = form.excludedTags.includes(tag);
              return (
                <button
                  key={tag}
                  type="button"
                  aria-pressed={active}
                  onClick={() => toggleTag(tag)}
                  className={`rounded-full border px-3 py-1 text-xs font-medium transition ${
                    active
                      ? "border-rose-300 bg-rose-50 text-rose-700"
                      : "border-stone-200 bg-white text-stone-600 hover:border-stone-300"
                  }`}
                >
                  {TAG_LABELS[tag]}
                </button>
              );
            })}
          </div>
        </fieldset>

        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <label htmlFor="excluded-foods" className="text-sm font-semibold text-stone-800">
              Alimentos excluidos
            </label>
            <input
              id="excluded-foods"
              value={form.excludedFoods}
              onChange={(event) => update("excludedFoods", event.target.value)}
              placeholder="mani, lacteos..."
              className="mt-1 w-full rounded-xl border border-stone-300 bg-white px-3 py-2 text-sm outline-none focus:border-emerald-500 focus:ring-4 focus:ring-emerald-100"
            />
            <p className="mt-1 text-xs text-stone-500">IDs o nombres separados por coma.</p>
          </div>
          <div>
            <label htmlFor="preferred" className="text-sm font-semibold text-stone-800">
              Alimentos preferidos
            </label>
            <input
              id="preferred"
              value={form.preferredItems}
              onChange={(event) => update("preferredItems", event.target.value)}
              placeholder="pollo, avena..."
              className="mt-1 w-full rounded-xl border border-stone-300 bg-white px-3 py-2 text-sm outline-none focus:border-emerald-500 focus:ring-4 focus:ring-emerald-100"
            />
            <p className="mt-1 text-xs text-stone-500">Se premian al optimizar.</p>
          </div>
        </div>

        <div className="flex flex-col gap-3 sm:flex-row">
          <button
            type="button"
            onClick={onBack}
            className="rounded-xl border border-stone-300 bg-white px-4 py-3 text-sm font-semibold text-stone-700 transition hover:bg-stone-50"
          >
            Volver a la solicitud
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={onConfirm}
            className="flex-1 rounded-xl bg-emerald-700 px-4 py-3 text-sm font-semibold text-white shadow-sm transition hover:bg-emerald-800 disabled:cursor-not-allowed disabled:bg-stone-300"
          >
            {busy ? "Generando plan..." : "Confirmar y generar plan"}
          </button>
        </div>
      </div>

      <aside className="space-y-4">
        {document ? (
          <div className="rounded-2xl border border-stone-200 bg-white p-5 shadow-sm">
            <h3 className="text-sm font-semibold uppercase tracking-wide text-stone-500">
              Traza del interprete
            </h3>
            <dl className="mt-3 space-y-2 text-xs text-stone-600">
              <div className="flex justify-between gap-2">
                <dt>Proveedor</dt>
                <dd className="font-medium text-stone-800">{document.llm_audit.provider}</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt>Modelo</dt>
                <dd className="max-w-[60%] truncate font-mono text-stone-800">
                  {document.llm_audit.resolved_model ?? document.llm_audit.requested_model}
                </dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt>Prompt</dt>
                <dd className="font-mono text-stone-800">{document.llm_audit.prompt_version}</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt>Latencia</dt>
                <dd className="font-medium text-stone-800">{document.llm_audit.latency_ms} ms</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt>Tokens</dt>
                <dd className="font-medium text-stone-800">
                  {document.llm_audit.token_usage?.total_tokens ?? 0}
                </dd>
              </div>
            </dl>
            <p className="mt-3 text-xs text-stone-500">
              La respuesta cruda del modelo queda guardada en la solicitud{" "}
              <span className="font-mono">{document.id}</span> para auditoria.
            </p>
          </div>
        ) : (
          <div className="rounded-2xl border border-stone-200 bg-white p-5 shadow-sm">
            <h3 className="text-sm font-semibold uppercase tracking-wide text-stone-500">
              Texto original
            </h3>
            <p className="mt-3 text-sm leading-relaxed text-stone-700">{rawText}</p>
          </div>
        )}

        <div className="rounded-2xl border border-stone-200 bg-white p-5 shadow-sm">
          <h3 className="text-sm font-semibold uppercase tracking-wide text-stone-500">
            Que ocurre al confirmar
          </h3>
          <ol className="mt-3 space-y-2 text-sm text-stone-600">
            <li>1. Se guarda el perfil confirmado y quien lo reviso.</li>
            <li>2. El optimizador resuelve la semana con HiGHS.</li>
            <li>3. Un verificador independiente audita el plan resultado.</li>
          </ol>
        </div>
      </aside>
    </section>
  );
}
