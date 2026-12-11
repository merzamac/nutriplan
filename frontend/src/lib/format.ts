import type { NutritionTargets, NutritionTotals } from "../api/types";

export function round(value: number, digits = 1): number {
  const factor = 10 ** digits;
  return Math.round(value * factor) / factor;
}

export function formatNumber(value: number, digits = 1): string {
  return round(value, digits).toLocaleString("es-VE", {
    minimumFractionDigits: 0,
    maximumFractionDigits: digits,
  });
}

export function formatKcal(value: number): string {
  return `${formatNumber(value, 0)} kcal`;
}

export function formatGrams(value: number): string {
  return `${formatNumber(value, 0)} g`;
}

export function formatPercent(value: number): string {
  return `${formatNumber(value * 100, 1)} %`;
}

export const SLOT_LABELS = {
  desayuno: "Desayuno",
  almuerzo: "Almuerzo",
  cena: "Cena",
  merienda: "Merienda",
} as const;

export const SLOT_ICONS = {
  desayuno: "Sun",
  almuerzo: "Bowl",
  cena: "Moon",
  merienda: "Apple",
} as const;

export interface NutritionRow {
  key: keyof NutritionTotals;
  label: string;
  unit: string;
  value: number;
  target: number | null;
  ratio: number | null;
}

const MACRO_ROWS: Array<{
  key: keyof NutritionTotals;
  label: string;
  unit: string;
  targetKey: keyof NutritionTargets;
}> = [
  { key: "energy_kcal", label: "Energia", unit: "kcal", targetKey: "target_kcal" },
  { key: "protein_g", label: "Proteinas", unit: "g", targetKey: "protein_g" },
  { key: "carbs_g", label: "Carbohidratos", unit: "g", targetKey: "carbs_g" },
  { key: "fat_g", label: "Grasas", unit: "g", targetKey: "fat_g" },
];

export function nutritionRows(
  totals: NutritionTotals,
  targets: NutritionTargets,
): NutritionRow[] {
  return MACRO_ROWS.map((row) => {
    const target = targets[row.targetKey];
    const value = totals[row.key];
    return {
      key: row.key,
      label: row.label,
      unit: row.unit,
      value,
      target: typeof target === "number" ? target : null,
      ratio: typeof target === "number" && target > 0 ? value / target : null,
    };
  });
}

export function ratioTone(ratio: number | null): string {
  if (ratio === null) {
    return "bg-stone-200 text-stone-600";
  }
  if (ratio < 0.9) {
    return "bg-amber-100 text-amber-800";
  }
  if (ratio > 1.1) {
    return "bg-rose-100 text-rose-700";
  }
  return "bg-emerald-100 text-emerald-700";
}

export function solverTone(status: string): string {
  switch (status) {
    case "optimal":
      return "bg-emerald-100 text-emerald-800 border-emerald-200";
    case "time_limit":
      return "bg-amber-100 text-amber-800 border-amber-200";
    case "infeasible":
      return "bg-rose-100 text-rose-700 border-rose-200";
    default:
      return "bg-stone-100 text-stone-700 border-stone-200";
  }
}

export function checkTone(status: string): string {
  switch (status) {
    case "PASS":
      return "border-emerald-200 bg-emerald-50 text-emerald-800";
    case "FAIL":
      return "border-rose-200 bg-rose-50 text-rose-800";
    default:
      return "border-stone-200 bg-stone-50 text-stone-600";
  }
}

export function outcomeLabel(outcome: string): string {
  switch (outcome) {
    case "verified_pass":
      return "Plan verificado";
    case "verified_fail":
      return "Plan no cumple las reglas";
    case "infeasible_proven":
      return "Infactibilidad demostrada";
    case "time_limit_no_solution":
      return "Limite de tiempo sin solucion";
    case "solver_error":
      return "Error del solver";
    case "inconsistent_no_solution":
      return "Estado inconsistente";
    default:
      return outcome;
  }
}

export function ruleLabel(rule: string): string {
  const labels: Record<string, string> = {
    plan_structure: "Estructura del plan",
    solution_available: "Solucion disponible",
    profile_provenance: "Procedencia del perfil",
    catalog_existence: "Existencia en catalogo",
    arithmetic_consistency: "Consistencia aritmetica",
    daily_energy: "Energia diaria",
    daily_protein: "Proteinas diarias",
    daily_fat: "Grasas diarias",
    daily_carbs: "Carbohidratos diarios",
    exclusions: "Exclusiones",
    portion_bounds: "Limites de porcion",
    meal_slots: "Momentos del dia",
    weekly_variety: "Variedad semanal",
    frequency_limits: "Limites de frecuencia",
    preferences: "Preferencias",
  };
  return labels[rule] ?? rule;
}
