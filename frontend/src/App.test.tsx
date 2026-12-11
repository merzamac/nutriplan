import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { DietRequestDocument, NutritionProfile, WeeklyPlan } from "./api/types";
import App from "./App";

const profile: NutritionProfile = {
  targets: {
    target_kcal: 2000,
    kcal_tolerance_pct: 0.05,
    protein_g: 100,
    carbs_g: 250,
    fat_g: 67,
    macro_tolerance_pct: 0.1,
  },
  constraints: {
    excluded_categories: [],
    excluded_tags: [],
    excluded_foods: [],
    preferred_items: [],
    frequency_limits: [],
  },
  signals: {
    ambiguities: [],
    missing_fields: [],
    detected_conflicts: [],
  },
};

const document: DietRequestDocument = {
  id: "req_00000000abcd",
  created_at: "2026-01-01T00:00:00Z",
  raw_text: "Plan de 2000 kcal con 100 g de proteina.",
  interpreted_profile: profile,
  validation_report: {
    ready_for_optimization: true,
    missing_fields: [],
    radm: [],
    grounding: { resolved: [], unresolved: [] },
    errors: [],
    warnings: [],
  },
  confirmed_profile: null,
  reviewed_by: null,
  confirmed_at: null,
  status: "interpreted",
  llm_audit: {
    provider: "gemini",
    requested_model: "gemini-2.5-flash",
    resolved_model: "gemini-2.5-flash",
    prompt_version: "1.0.0",
    temperature: 0,
    structured_output_mode: "json_schema",
    latency_ms: 850,
    token_usage: { prompt_tokens: 100, completion_tokens: 50, total_tokens: 150 },
    models_snapshot_hash: "0".repeat(40),
    raw_response: "{}",
  },
};

const plan: WeeklyPlan = {
  id: "plan_00000000abcd",
  request_id: document.id,
  created_at: "2026-01-01T00:00:00Z",
  profile,
  days: [
    {
      day_index: 0,
      label: "lunes",
      meals: [
        {
          slot: "desayuno",
          items: [
            {
              food_id: "avena",
              name: "Avena en hojuelas",
              grams: 80,
              nutrition: { energy_kcal: 300, protein_g: 10, carbs_g: 50, fat_g: 6 },
            },
          ],
          totals: { energy_kcal: 300, protein_g: 10, carbs_g: 50, fat_g: 6 },
        },
      ],
      totals: { energy_kcal: 300, protein_g: 10, carbs_g: 50, fat_g: 6 },
    },
  ],
  weekly_totals: { energy_kcal: 2100, protein_g: 105, carbs_g: 250, fat_g: 70 },
  daily_average: { energy_kcal: 300, protein_g: 15, carbs_g: 50, fat_g: 10 },
  solver: {
    status: "optimal",
    solver_name: "appsi_highs",
    solve_time_sec: 1.25,
    time_limit_sec: 60,
    has_solution: true,
  },
  warnings: [],
  verification: {
    id: "ver_00000000abcd",
    plan_id: "plan_00000000abcd",
    verified_at: "2026-01-01T00:00:00Z",
    overall_status: "PASS",
    outcome: "verified_pass",
    solver_status: "optimal",
    passed_rules: 13,
    failed_rules: 0,
    skipped_rules: 1,
    checks: [
      { rule: "daily_energy", status: "PASS", message: "energia dentro de tolerancia" },
    ],
    recalculated_weekly_totals: { energy_kcal: 2100, protein_g: 105, carbs_g: 250, fat_g: 70 },
    recalculated_daily_average: { energy_kcal: 300, protein_g: 15, carbs_g: 50, fat_g: 10 },
    warnings: [],
  },
};

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function mockFetch() {
  return vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = init?.method ?? "GET";
    if (url.endsWith("/api/v1/requests/models")) {
      return jsonResponse({
        default_provider: "gemini",
        providers: [
          {
            provider: "gemini",
            configured: true,
            default_model: "gemini-2.5-flash",
            models: [
              { id: "gemini-2.5-flash", default: true },
              { id: "gemini-2.5-pro", default: false },
            ],
          },
          {
            provider: "openrouter",
            configured: false,
            default_model: "openai/gpt-4o-mini",
            models: [{ id: "openai/gpt-4o-mini", default: true }],
          },
        ],
      });
    }
    if (url.endsWith("/api/v1/requests/interpret") && method === "POST") {
      return jsonResponse(document, 201);
    }
    if (url.includes("/api/v1/requests/") && url.endsWith("/confirm")) {
      return jsonResponse({ ...document, status: "confirmed", confirmed_profile: profile });
    }
    if (url.endsWith("/api/v1/plans") && method === "POST") {
      return jsonResponse(plan, 201);
    }
    return jsonResponse({ detail: `sin mock para ${method} ${url}` }, 500);
  });
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("App", () => {
  it("recorre solicitud, revision y plan verificado", async () => {
    vi.stubGlobal("fetch", mockFetch());
    render(<App />);

    const button = await screen.findByRole("button", { name: "Interpretar con LLM" });
    fireEvent.change(screen.getByLabelText("Solicitud"), {
      target: { value: "Plan de 2000 kcal con 100 g de proteina." },
    });
    fireEvent.click(button);

    expect(await screen.findByText("Revisa el perfil")).toBeInTheDocument();
    expect(screen.getByText("Interpretado por LLM")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Confirmar y generar plan" }));

    expect(await screen.findByText("Plan verificado")).toBeInTheDocument();
    expect(screen.getByText("Avena en hojuelas")).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getByText("Verificacion: PASS")).toBeInTheDocument();
    });
  });

  it("permite continuar en modo demo sin LLM", async () => {
    vi.stubGlobal("fetch", mockFetch());
    render(<App />);

    await screen.findByText("Modo demo disponible");
    fireEvent.change(screen.getByLabelText("Solicitud"), {
      target: { value: "Plan vegano de 1800 kcal para la semana." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Continuar en modo demo" }));

    expect(await screen.findByText("Perfil de demostracion")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Confirmar y generar plan" }));
    expect(await screen.findByText("Plan verificado")).toBeInTheDocument();
  });
});
