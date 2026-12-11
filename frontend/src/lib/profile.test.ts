import { describe, expect, it } from "vitest";

import {
  demoProfile,
  EMPTY_FORM,
  formFromProfile,
  profileFromForm,
} from "./profile";

describe("demoProfile", () => {
  it("extrae calorias y macros del texto", () => {
    const profile = demoProfile(
      "Necesito 2200 kcal al dia con 120 g de proteina, 250 g de carbohidratos y 70 g de grasas.",
    );
    expect(profile.targets.target_kcal).toBe(2200);
    expect(profile.targets.protein_g).toBe(120);
    expect(profile.targets.carbs_g).toBe(250);
    expect(profile.targets.fat_g).toBe(70);
  });

  it("traduce dieta vegana en exclusiones de categorias", () => {
    const profile = demoProfile("Plan vegano de 1800 kcal para la semana.");
    expect(profile.constraints.excluded_categories).toEqual(
      expect.arrayContaining(["carne", "pescado", "huevo", "lacteo"]),
    );
  });

  it("usa 2000 kcal como objetivo por defecto", () => {
    const profile = demoProfile("Quiero un plan equilibrado para la semana.");
    expect(profile.targets.target_kcal).toBe(2000);
  });
});

describe("profileFromForm", () => {
  it("conserva el resto del perfil y aplica los cambios del formulario", () => {
    const base = demoProfile("Plan de 2000 kcal, sin pescado.");
    const form = formFromProfile(base);
    const updated = profileFromForm(
      {
        ...form,
        targetKcal: "2100",
        excludedCategories: ["carne"],
        preferredItems: "pollo, avena",
      },
      base,
    );

    expect(updated.targets.target_kcal).toBe(2100);
    expect(updated.constraints.excluded_categories).toEqual(["carne"]);
    expect(updated.constraints.preferred_items).toEqual([{ item: "pollo" }, { item: "avena" }]);
    expect(updated.constraints.excluded_tags).toEqual(base.constraints.excluded_tags);
  });

  it("interpreta tolerancias en porcentaje", () => {
    const base = demoProfile("Plan de 2000 kcal.");
    const updated = profileFromForm(
      { ...EMPTY_FORM, kcalTolerancePct: "7.5", macroTolerancePct: "12" },
      base,
    );
    expect(updated.targets.kcal_tolerance_pct).toBeCloseTo(0.075);
    expect(updated.targets.macro_tolerance_pct).toBeCloseTo(0.12);
  });
});
