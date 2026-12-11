import { useMemo, useState } from "react";

import type { ModelsResponse, Provider } from "../api/types";
import { Alert } from "./Alert";

const EXAMPLES = [
  "Necesito un plan de 2000 kcal con 100 g de proteina para toda la semana. No como pescado.",
  "Plan vegetariano de 1800 kcal, sin lacteos, para una persona activa.",
  "Quiero 2200 kcal diarias, con 120 g de proteina, y evito el mani.",
];

export function RequestStep({
  models,
  modelsError,
  rawText,
  onRawTextChange,
  busy,
  error,
  onInterpret,
  onDemo,
}: {
  models: ModelsResponse | null;
  modelsError: string | null;
  rawText: string;
  onRawTextChange: (value: string) => void;
  busy: boolean;
  error: string | null;
  onInterpret: (text: string, provider: Provider, model: string) => void;
  onDemo: (text: string) => void;
}) {
  const [providerChoice, setProviderChoice] = useState<Provider | null>(null);
  const [modelChoice, setModelChoice] = useState<string | null>(null);

  const preferredProvider = useMemo(() => {
    if (!models) {
      return null;
    }
    return (
      models.providers.find(
        (item) => item.provider === models.default_provider && item.configured,
      ) ??
      models.providers.find((item) => item.configured) ??
      models.providers[0] ??
      null
    );
  }, [models]);

  const provider = providerChoice ?? preferredProvider?.provider ?? "gemini";
  const providerData = models?.providers.find((item) => item.provider === provider);
  const model = modelChoice ?? providerData?.default_model ?? "";
  const configuredProviders = useMemo(
    () => models?.providers.filter((item) => item.configured) ?? [],
    [models],
  );
  const llmAvailable = configuredProviders.length > 0;
  const textLongEnough = rawText.trim().length >= 10;

  return (
    <section className="grid gap-6 lg:grid-cols-[1.35fr_0.65fr]">
      <div className="space-y-5 rounded-2xl border border-stone-200 bg-white p-5 shadow-sm sm:p-7">
        <div>
          <h2 className="text-xl font-semibold text-stone-900">Describe la solicitud</h2>
          <p className="mt-1 text-sm text-stone-600">
            Escribe el objetivo nutricional en lenguaje natural. El interprete extrae
            calorias, macros y restricciones; despues tu revisas y confirmas el perfil.
          </p>
        </div>

        {error ? (
          <Alert tone="error" title="No se pudo procesar la solicitud">
            {error}
          </Alert>
        ) : null}

        {modelsError ? (
          <Alert tone="warning" title="No se pudo consultar la configuracion de LLM">
            {modelsError}. Puedes continuar en modo demo.
          </Alert>
        ) : null}

        <div>
          <label htmlFor="request-text" className="text-sm font-semibold text-stone-800">
            Solicitud
          </label>
          <textarea
            id="request-text"
            value={rawText}
            onChange={(event) => onRawTextChange(event.target.value.slice(0, 4000))}
            rows={8}
            placeholder="Ej.: Necesito un plan semanal de 2000 kcal, 100 g de proteina, sin pescado..."
            className="mt-2 w-full resize-y rounded-xl border border-stone-300 bg-stone-50 px-4 py-3 text-sm leading-relaxed text-stone-900 outline-none transition focus:border-emerald-500 focus:bg-white focus:ring-4 focus:ring-emerald-100"
          />
          <div className="mt-1 flex items-center justify-between text-xs text-stone-500">
            <span>Minimo 10 caracteres.</span>
            <span>{rawText.length} / 4000</span>
          </div>
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label htmlFor="provider" className="text-sm font-semibold text-stone-800">
              Proveedor
            </label>
            <select
              id="provider"
              value={provider}
              onChange={(event) => {
                const next = event.target.value as Provider;
                setProviderChoice(next);
                const data = models?.providers.find((item) => item.provider === next);
                setModelChoice(data?.default_model ?? null);
              }}
              className="mt-2 w-full rounded-xl border border-stone-300 bg-white px-3 py-2.5 text-sm outline-none focus:border-emerald-500 focus:ring-4 focus:ring-emerald-100"
            >
              {(models?.providers ?? []).map((item) => (
                <option key={item.provider} value={item.provider}>
                  {item.provider === "gemini" ? "Gemini" : "OpenRouter"}
                  {item.configured ? "" : " (sin clave)"}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="model" className="text-sm font-semibold text-stone-800">
              Modelo
            </label>
            <select
              id="model"
              value={model}
              onChange={(event) => setModelChoice(event.target.value)}
              className="mt-2 w-full rounded-xl border border-stone-300 bg-white px-3 py-2.5 text-sm outline-none focus:border-emerald-500 focus:ring-4 focus:ring-emerald-100"
            >
              {(providerData?.models ?? []).map((item) => (
                <option key={item.id} value={item.id}>
                  {item.id}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="flex flex-col gap-3 sm:flex-row">
          <button
            type="button"
            disabled={busy || !llmAvailable || !textLongEnough}
            onClick={() => onInterpret(rawText, provider, model)}
            className="inline-flex flex-1 items-center justify-center gap-2 rounded-xl bg-emerald-700 px-4 py-3 text-sm font-semibold text-white shadow-sm transition hover:bg-emerald-800 disabled:cursor-not-allowed disabled:bg-stone-300"
          >
            {busy ? "Interpretando..." : "Interpretar con LLM"}
          </button>
          <button
            type="button"
            disabled={busy || !textLongEnough}
            onClick={() => onDemo(rawText)}
            className="inline-flex flex-1 items-center justify-center gap-2 rounded-xl border border-stone-300 bg-white px-4 py-3 text-sm font-semibold text-stone-800 transition hover:border-emerald-300 hover:bg-emerald-50 disabled:cursor-not-allowed disabled:text-stone-400"
          >
            Continuar en modo demo
          </button>
        </div>

        {!llmAvailable && !modelsError ? (
          <Alert tone="info" title="Modo demo disponible">
            No hay claves de LLM configuradas en el backend. El modo demo interpreta
            calorias y macros con reglas locales para que puedas recorrer todo el flujo.
          </Alert>
        ) : null}
      </div>

      <aside className="space-y-4">
        <div className="rounded-2xl border border-stone-200 bg-white p-5 shadow-sm">
          <h3 className="text-sm font-semibold uppercase tracking-wide text-stone-500">
            Ejemplos
          </h3>
          <div className="mt-3 space-y-2">
            {EXAMPLES.map((example) => (
              <button
                key={example}
                type="button"
                onClick={() => onRawTextChange(example)}
                className="w-full rounded-xl border border-stone-200 bg-stone-50 px-3 py-2 text-left text-xs leading-relaxed text-stone-700 transition hover:border-emerald-300 hover:bg-emerald-50"
              >
                {example}
              </button>
            ))}
          </div>
        </div>

        <div className="rounded-2xl border border-stone-200 bg-white p-5 shadow-sm">
          <h3 className="text-sm font-semibold uppercase tracking-wide text-stone-500">
            Como funciona
          </h3>
          <ol className="mt-3 space-y-3 text-sm text-stone-600">
            <li className="flex gap-2">
              <span className="font-semibold text-emerald-700">1.</span>
              El LLM propone un perfil estructurado y marca ambiguedades.
            </li>
            <li className="flex gap-2">
              <span className="font-semibold text-emerald-700">2.</span>
              Tu revisas y confirmas el perfil definitivo.
            </li>
            <li className="flex gap-2">
              <span className="font-semibold text-emerald-700">3.</span>
              El optimizador genera la semana y el verificador independiente la audita.
            </li>
          </ol>
        </div>
      </aside>
    </section>
  );
}
