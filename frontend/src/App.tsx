import { useEffect, useState } from "react";

import {
  ApiError,
  confirmRequest,
  fetchModels,
  generatePlan,
  interpretRequest,
  verifyStoredPlan,
} from "./api/client";
import type {
  AppStep,
  DietRequestDocument,
  ModelsResponse,
  ReviewSource,
  VerificationReport,
  WeeklyPlan,
} from "./api/types";
import { Alert } from "./components/Alert";
import { PlanStep } from "./components/PlanStep";
import { RequestStep } from "./components/RequestStep";
import { ReviewStep } from "./components/ReviewStep";
import { Stepper } from "./components/Stepper";
import {
  demoProfile,
  EMPTY_FORM,
  formFromProfile,
  profileFromForm,
  type ProfileForm,
} from "./lib/profile";

function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    return error.message;
  }
  if (error instanceof Error) {
    return error.message;
  }
  return "Error inesperado";
}

export default function App() {
  const [step, setStep] = useState<AppStep>("request");
  const [rawText, setRawText] = useState("");
  const [models, setModels] = useState<ModelsResponse | null>(null);
  const [modelsError, setModelsError] = useState<string | null>(null);
  const [requestError, setRequestError] = useState<string | null>(null);
  const [reviewError, setReviewError] = useState<string | null>(null);
  const [planError, setPlanError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [reverifyBusy, setReverifyBusy] = useState(false);
  const [source, setSource] = useState<ReviewSource | null>(null);
  const [form, setForm] = useState<ProfileForm>(EMPTY_FORM);
  const [plan, setPlan] = useState<WeeklyPlan | null>(null);
  const [verification, setVerification] = useState<VerificationReport | null>(null);
  const [reviewedBy, setReviewedBy] = useState("nutricionista");

  useEffect(() => {
    let active = true;
    fetchModels()
      .then((response) => {
        if (active) {
          setModels(response);
        }
      })
      .catch((error: unknown) => {
        if (active) {
          setModelsError(errorMessage(error));
        }
      });
    return () => {
      active = false;
    };
  }, []);

  async function handleInterpret(text: string, provider: string, model: string) {
    setBusy(true);
    setRequestError(null);
    try {
      const document = await interpretRequest(
        text,
        provider as "gemini" | "openrouter",
        model || undefined,
      );
      openReview({ kind: "llm", document });
    } catch (error) {
      setRequestError(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }

  function handleDemo(text: string) {
    setRequestError(null);
    const profile = demoProfile(text);
    openReview({ kind: "demo", rawText: text, profile });
  }

  function openReview(next: ReviewSource) {
    setSource(next);
    const profile = next.kind === "llm" ? next.document.interpreted_profile : next.profile;
    setForm(formFromProfile(profile));
    setReviewError(null);
    setStep("review");
  }

  async function handleConfirm() {
    if (!source) {
      return;
    }
    setBusy(true);
    setReviewError(null);
    try {
      const base = source.kind === "llm" ? source.document.interpreted_profile : source.profile;
      const profile = profileFromForm(form, base);
      let requestId: string | null = null;

      if (source.kind === "llm") {
        const confirmed: DietRequestDocument = await confirmRequest(
          source.document.id,
          profile,
          reviewedBy.trim() || "nutricionista",
        );
        requestId = confirmed.id;
      }

      const generated = await generatePlan(
        requestId ? { request_id: requestId } : { profile },
      );
      setPlan(generated);
      setVerification(generated.verification ?? null);
      setPlanError(null);
      setStep("plan");
    } catch (error) {
      setReviewError(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }

  async function handleReverify() {
    if (!plan) {
      return;
    }
    setReverifyBusy(true);
    setPlanError(null);
    try {
      const report = await verifyStoredPlan(plan.id);
      setVerification(report);
    } catch (error) {
      setPlanError(errorMessage(error));
    } finally {
      setReverifyBusy(false);
    }
  }

  function handleRestart() {
    setStep("request");
    setSource(null);
    setForm(EMPTY_FORM);
    setPlan(null);
    setVerification(null);
    setRequestError(null);
    setReviewError(null);
    setPlanError(null);
  }

  return (
    <div className="min-h-screen bg-stone-50">
      <header className="border-b border-stone-200 bg-white/80 backdrop-blur">
        <div className="mx-auto flex max-w-6xl flex-col gap-3 px-4 py-4 sm:flex-row sm:items-center sm:justify-between sm:px-6">
          <div className="flex items-center gap-3">
            <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-emerald-700 text-lg font-bold text-white">
              N
            </span>
            <div>
              <h1 className="text-lg font-semibold text-stone-900">NutriPlan</h1>
              <p className="text-xs text-stone-500">
                Planes semanales verificables · TEG
              </p>
            </div>
          </div>
          <span className="w-fit rounded-full border border-emerald-200 bg-emerald-50 px-3 py-1 text-xs font-semibold text-emerald-800">
            Optimizacion MILP + auditoria independiente
          </span>
        </div>
      </header>

      <main className="mx-auto max-w-6xl space-y-6 px-4 py-6 sm:px-6 sm:py-8">
        <Stepper current={step} />

        {step === "request" ? (
          <RequestStep
            models={models}
            modelsError={modelsError}
            rawText={rawText}
            onRawTextChange={setRawText}
            busy={busy}
            error={requestError}
            onInterpret={handleInterpret}
            onDemo={handleDemo}
          />
        ) : null}

        {step === "review" && source ? (
          <>
            <div className="rounded-2xl border border-stone-200 bg-white p-4 shadow-sm">
              <label htmlFor="reviewed-by" className="text-sm font-semibold text-stone-800">
                Revisado por
              </label>
              <input
                id="reviewed-by"
                value={reviewedBy}
                onChange={(event) => setReviewedBy(event.target.value.slice(0, 80))}
                className="mt-1 w-full max-w-sm rounded-xl border border-stone-300 bg-white px-3 py-2 text-sm outline-none focus:border-emerald-500 focus:ring-4 focus:ring-emerald-100"
              />
              <p className="mt-1 text-xs text-stone-500">
                Queda registrado junto al perfil confirmado (HITL).
              </p>
            </div>
            <ReviewStep
              source={source}
              form={form}
              onFormChange={setForm}
              onConfirm={handleConfirm}
              onBack={() => setStep("request")}
              busy={busy}
              error={reviewError}
            />
          </>
        ) : null}

        {step === "plan" && plan ? (
          <PlanStep
            plan={plan}
            verification={verification}
            reverifyBusy={reverifyBusy}
            error={planError}
            onReverify={handleReverify}
            onRestart={handleRestart}
          />
        ) : null}

        {step === "plan" && !plan ? (
          <Alert tone="error" title="No hay plan cargado">
            Vuelve a la solicitud para generar uno nuevo.
          </Alert>
        ) : null}
      </main>

      <footer className="border-t border-stone-200 bg-white/60">
        <div className="mx-auto max-w-6xl px-4 py-4 text-xs text-stone-500 sm:px-6">
          Los datos nutricionales provienen de la TCA 2012. Cada plan se audita con un
          verificador independiente del optimizador.
        </div>
      </footer>
    </div>
  );
}
