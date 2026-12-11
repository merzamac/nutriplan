import type { components } from "./schema";

export type DietRequestDocument = components["schemas"]["DietRequestDocument"];
export type GeneratePlanRequest = components["schemas"]["GeneratePlanRequest"];
export type InterpretRequest = components["schemas"]["InterpretRequest"];
export type ModelsResponse = components["schemas"]["ModelsResponse"];
export type NutritionConstraints = components["schemas"]["NutritionConstraints"];
export type NutritionProfile = components["schemas"]["NutritionProfile"];
export type NutritionTargets = components["schemas"]["NutritionTargets"];
export type NutritionTotals = components["schemas"]["NutritionTotals"];
export type ProfileValidationReport = components["schemas"]["ProfileValidationReport"];
export type Provider = NonNullable<InterpretRequest["provider"]>;
export type ProviderModels = components["schemas"]["ProviderModels"];
export type RuleCheckResult = components["schemas"]["RuleCheckResult"];
export type SolverMetadata = components["schemas"]["SolverMetadata"];
export type VerificationReport = components["schemas"]["VerificationReport"];
export type WeeklyPlan = components["schemas"]["WeeklyPlan"];
export type DayPlan = components["schemas"]["DayPlan"];
export type MealPlan = components["schemas"]["MealPlan"];
export type PlanItem = components["schemas"]["PlanItem"];

export type AppStep = "request" | "review" | "plan";

export type ReviewSource =
  | { kind: "llm"; document: DietRequestDocument }
  | { kind: "demo"; rawText: string; profile: NutritionProfile };
