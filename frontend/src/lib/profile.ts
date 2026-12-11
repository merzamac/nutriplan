import type {
  NutritionConstraints,
  NutritionProfile,
  NutritionTargets,
} from "../api/types";

export const CATEGORIES = [
  "cereal",
  "tuberculo",
  "leguminosa",
  "carne",
  "pescado",
  "huevo",
  "lacteo",
  "vegetal",
  "fruta",
  "grasa",
  "fruto_seco",
  "preparacion",
] as const;

export const TAGS = [
  "sin-gluten",
  "vegano",
  "vegetariano",
  "fuente-de-proteina",
  "alto-en-fibra",
  "alto-en-grasa",
  "alto-en-carbohidratos",
  "grasa-saludable",
] as const;

export type Category = (typeof CATEGORIES)[number];
export type Tag = (typeof TAGS)[number];

export const CATEGORY_LABELS: Record<Category, string> = {
  cereal: "Cereales",
  tuberculo: "Tuberculos",
  leguminosa: "Leguminosas",
  carne: "Carnes",
  pescado: "Pescados",
  huevo: "Huevos",
  lacteo: "Lacteos",
  vegetal: "Vegetales",
  fruta: "Frutas",
  grasa: "Grasas",
  fruto_seco: "Frutos secos",
  preparacion: "Preparaciones",
};

export const TAG_LABELS: Record<Tag, string> = {
  "sin-gluten": "Sin gluten",
  vegano: "Vegano",
  vegetariano: "Vegetariano",
  "fuente-de-proteina": "Fuente de proteina",
  "alto-en-fibra": "Alto en fibra",
  "alto-en-grasa": "Alto en grasa",
  "alto-en-carbohidratos": "Alto en carbohidratos",
  "grasa-saludable": "Grasa saludable",
};

export interface ProfileForm {
  targetKcal: string;
  proteinG: string;
  carbsG: string;
  fatG: string;
  kcalTolerancePct: string;
  macroTolerancePct: string;
  excludedFoods: string;
  preferredItems: string;
  excludedCategories: Category[];
  excludedTags: Tag[];
}

export const EMPTY_FORM: ProfileForm = {
  targetKcal: "",
  proteinG: "",
  carbsG: "",
  fatG: "",
  kcalTolerancePct: "5",
  macroTolerancePct: "10",
  excludedFoods: "",
  preferredItems: "",
  excludedCategories: [],
  excludedTags: [],
};

function numberToInput(value: number | null | undefined): string {
  return value === null || value === undefined ? "" : String(value);
}

function percentageToInput(value: number): string {
  return String(Math.round(value * 1000) / 10);
}

export function formFromProfile(profile: NutritionProfile): ProfileForm {
  const targets = profile.targets;
  const constraints = profile.constraints;
  return {
    targetKcal: numberToInput(targets.target_kcal),
    proteinG: numberToInput(targets.protein_g),
    carbsG: numberToInput(targets.carbs_g),
    fatG: numberToInput(targets.fat_g),
    kcalTolerancePct: percentageToInput(targets.kcal_tolerance_pct),
    macroTolerancePct: percentageToInput(targets.macro_tolerance_pct),
    excludedFoods: (constraints.excluded_foods ?? []).join(", "),
    preferredItems: (constraints.preferred_items ?? []).map((item) => item.item).join(", "),
    excludedCategories: [...(constraints.excluded_categories ?? [])],
    excludedTags: [...(constraints.excluded_tags ?? [])],
  };
}

function optionalNumber(raw: string): number | null {
  const trimmed = raw.trim();
  if (!trimmed) {
    return null;
  }
  const value = Number(trimmed.replace(",", "."));
  return Number.isFinite(value) ? value : null;
}

function percentage(raw: string, fallback: number): number {
  const value = optionalNumber(raw);
  return value === null ? fallback : value / 100;
}

function splitList(raw: string): string[] {
  return raw
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
}

export function profileFromForm(
  form: ProfileForm,
  base: NutritionProfile,
): NutritionProfile {
  const targets: NutritionTargets = {
    ...base.targets,
    target_kcal: optionalNumber(form.targetKcal),
    protein_g: optionalNumber(form.proteinG),
    carbs_g: optionalNumber(form.carbsG),
    fat_g: optionalNumber(form.fatG),
    kcal_tolerance_pct: percentage(form.kcalTolerancePct, base.targets.kcal_tolerance_pct),
    macro_tolerance_pct: percentage(form.macroTolerancePct, base.targets.macro_tolerance_pct),
  };
  const constraints: NutritionConstraints = {
    ...base.constraints,
    excluded_categories: [...form.excludedCategories],
    excluded_tags: [...form.excludedTags],
    excluded_foods: splitList(form.excludedFoods),
    preferred_items: splitList(form.preferredItems).map((item) => ({ item })),
  };
  return {
    ...base,
    targets,
    constraints,
  };
}

export function normalizeText(text: string): string {
  return text
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase();
}

function firstNumber(text: string, pattern: RegExp): number | null {
  const match = pattern.exec(text);
  if (!match) {
    return null;
  }
  const value = Number(match[1]);
  return Number.isFinite(value) && value > 0 ? value : null;
}

/**
 * Interpretacion local y determinista para el modo demo.
 *
 * No sustituye al interprete LLM: permite recorrer el flujo completo en local
 * cuando no hay claves configuradas. Todo lo que produce queda marcado como
 * demo en la interfaz.
 */
export function demoProfile(rawText: string): NutritionProfile {
  const text = normalizeText(rawText);
  const targetKcal = firstNumber(text, /(\d{3,4})\s*(?:kcal|calorias?|cal)\b/) ?? 2000;
  const proteinG = firstNumber(
    text,
    /(\d{1,3})\s*g(?:ramos)?\s*(?:de\s*)?protein/,
  );
  const carbsG = firstNumber(
    text,
    /(\d{1,3})\s*g(?:ramos)?\s*(?:de\s*)?(?:carbohidratos?|hidratos?)/,
  );
  const fatG = firstNumber(
    text,
    /(\d{1,3})\s*g(?:ramos)?\s*(?:de\s*)?(?:grasas?|lipidos?)/,
  );

  const excludedCategories = new Set<Category>();
  if (/\bvegan[oa]s?\b/.test(text)) {
    excludedCategories.add("carne");
    excludedCategories.add("pescado");
    excludedCategories.add("huevo");
    excludedCategories.add("lacteo");
  } else if (/\bvegetarian[oa]s?\b/.test(text)) {
    excludedCategories.add("carne");
    excludedCategories.add("pescado");
  }
  if (/sin\s+lacteos?|intoleran(?:cia|te)\s+a\s+la\s+lactosa/.test(text)) {
    excludedCategories.add("lacteo");
  }
  if (/sin\s+pescado/.test(text)) {
    excludedCategories.add("pescado");
  }

  return {
    targets: {
      target_kcal: targetKcal,
      kcal_tolerance_pct: 0.05,
      protein_g: proteinG,
      carbs_g: carbsG,
      fat_g: fatG,
      macro_tolerance_pct: 0.1,
    },
    constraints: {
      excluded_categories: [...excludedCategories],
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
}

export function hasLimits(form: ProfileForm): boolean {
  return (
    form.excludedFoods.trim().length > 0 ||
    form.preferredItems.trim().length > 0 ||
    form.excludedCategories.length > 0 ||
    form.excludedTags.length > 0
  );
}
