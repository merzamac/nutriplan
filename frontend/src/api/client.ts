import type {
  DietRequestDocument,
  GeneratePlanRequest,
  ModelsResponse,
  NutritionProfile,
  Provider,
  VerificationReport,
  WeeklyPlan,
} from "./types";

const configuredBase = import.meta.env.VITE_API_BASE_URL?.trim();
export const API_BASE = (configuredBase || "http://localhost:8000").replace(/\/+$/, "");

export class ApiError extends Error {
  readonly status: number;
  readonly detail: unknown;

  constructor(status: number, message: string, detail: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

function detailMessage(detail: unknown): string {
  if (typeof detail === "string") {
    return detail;
  }
  if (Array.isArray(detail)) {
    return detail
      .map((item) => {
        if (item && typeof item === "object" && "msg" in item) {
          const record = item as { loc?: unknown; msg?: unknown };
          const location = Array.isArray(record.loc) ? record.loc.join(".") : "campo";
          return `${location}: ${String(record.msg ?? "valor invalido")}`;
        }
        return String(item);
      })
      .join("; ");
  }
  if (detail && typeof detail === "object") {
    const record = detail as { message?: unknown; errors?: unknown; allowed_models?: unknown };
    if (typeof record.message === "string") {
      const extra = Array.isArray(record.errors) ? ` (${record.errors.join("; ")})` : "";
      return `${record.message}${extra}`;
    }
    if (Array.isArray(record.allowed_models)) {
      return `Modelo no permitido. Opciones: ${record.allowed_models.join(", ")}`;
    }
    return JSON.stringify(detail);
  }
  return "Error inesperado del servidor";
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers: {
        "Content-Type": "application/json",
        ...(init?.headers ?? {}),
      },
    });
  } catch (error) {
    throw new ApiError(
      0,
      `No se pudo conectar con la API en ${API_BASE}. Verifica que el backend este levantado.`,
      error,
    );
  }

  if (!response.ok) {
    let detail: unknown = response.statusText;
    try {
      const body: unknown = await response.json();
      if (body && typeof body === "object" && "detail" in body) {
        detail = (body as { detail: unknown }).detail;
      } else {
        detail = body;
      }
    } catch {
      // La respuesta no era JSON; se conserva el statusText.
    }
    throw new ApiError(response.status, detailMessage(detail), detail);
  }

  return (await response.json()) as T;
}

export function fetchModels(): Promise<ModelsResponse> {
  return request<ModelsResponse>("/api/v1/requests/models");
}

export function interpretRequest(
  rawText: string,
  provider?: Provider,
  model?: string,
): Promise<DietRequestDocument> {
  return request<DietRequestDocument>("/api/v1/requests/interpret", {
    method: "POST",
    body: JSON.stringify({
      raw_text: rawText,
      ...(provider ? { provider } : {}),
      ...(model ? { model } : {}),
    }),
  });
}

export function confirmRequest(
  requestId: string,
  profile: NutritionProfile,
  reviewedBy: string,
): Promise<DietRequestDocument> {
  return request<DietRequestDocument>(`/api/v1/requests/${requestId}/confirm`, {
    method: "PATCH",
    body: JSON.stringify({ profile, reviewed_by: reviewedBy }),
  });
}

export function generatePlan(payload: GeneratePlanRequest): Promise<WeeklyPlan> {
  return request<WeeklyPlan>("/api/v1/plans", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function fetchPlan(planId: string): Promise<WeeklyPlan> {
  return request<WeeklyPlan>(`/api/v1/plans/${planId}`);
}

export function verifyStoredPlan(planId: string): Promise<VerificationReport> {
  return request<VerificationReport>(`/api/v1/plans/${planId}/verify`, {
    method: "POST",
  });
}
