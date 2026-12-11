import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { VerificationReport, WeeklyPlan } from "../api/types";
import { PlanStep } from "./PlanStep";

const plan: WeeklyPlan = {
  id: "plan_test000001",
  request_id: "req_000000000001",
  created_at: "2026-01-01T00:00:00Z",
  profile: {
    targets: {
      target_kcal: 2000,
      kcal_tolerance_pct: 0.05,
      protein_g: 100,
      carbs_g: 250,
      fat_g: 67,
      macro_tolerance_pct: 0.1,
    },
    constraints: {},
    signals: {},
  },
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
  verification: null,
};

const report: VerificationReport = {
  id: "ver_test000001",
  plan_id: plan.id,
  verified_at: "2026-01-01T00:00:00Z",
  overall_status: "PASS",
  outcome: "verified_pass",
  solver_status: "optimal",
  passed_rules: 13,
  failed_rules: 0,
  skipped_rules: 1,
  checks: [
    {
      rule: "daily_energy",
      status: "PASS",
      message: "energia dentro de tolerancia",
    },
    {
      rule: "profile_provenance",
      status: "FAIL",
      message: "el perfil no coincide",
      violations: ["target_kcal distinto"],
    },
  ],
  recalculated_weekly_totals: plan.weekly_totals,
  recalculated_daily_average: plan.daily_average,
};

describe("PlanStep", () => {
  it("muestra el resultado y las reglas del verificador", () => {
    render(
      <PlanStep
        plan={plan}
        verification={report}
        reverifyBusy={false}
        error={null}
        onReverify={vi.fn()}
        onRestart={vi.fn()}
      />,
    );

    expect(screen.getByText("Plan verificado")).toBeInTheDocument();
    expect(screen.getByText("Energia diaria")).toBeInTheDocument();
    expect(screen.getByText("Procedencia del perfil")).toBeInTheDocument();
    expect(screen.getByText("Avena en hojuelas")).toBeInTheDocument();
    expect(screen.getByText("80 g")).toBeInTheDocument();
  });

  it("muestra el error de reverificacion", () => {
    render(
      <PlanStep
        plan={plan}
        verification={report}
        reverifyBusy={false}
        error="fallo de red"
        onReverify={vi.fn()}
        onRestart={vi.fn()}
      />,
    );

    expect(screen.getByText("No se pudo reverificar")).toBeInTheDocument();
    expect(screen.getByText("fallo de red")).toBeInTheDocument();
  });
});
