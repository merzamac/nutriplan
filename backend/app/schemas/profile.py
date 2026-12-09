"""Contratos del interprete de solicitudes (Fase 2)."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    model_validator,
)

from app.schemas.food import FoodCategory, MealSlot

Provider = Literal["gemini", "openrouter"]
RequestStatus = Literal["interpreted", "needs_review", "confirmed"]
StructuredOutputMode = Literal["json_schema", "json_object", "text"]

Tag = Literal[
    "sin-gluten",
    "vegano",
    "vegetariano",
    "fuente-de-proteina",
    "alto-en-fibra",
    "alto-en-grasa",
    "alto-en-carbohidratos",
    "grasa-saludable",
]

REQUEST_ID_PATTERN = r"^req_[a-f0-9]{12}$"


def clean_number(value: object) -> object:
    """Normaliza numeros que los modelos abiertos devuelven como texto."""
    if value is None or isinstance(value, (int, float)):
        return value
    if isinstance(value, str):
        text = value.strip().lower()
        for unit in ("kcal", "calorias", "calorías", "gramos", "gr", "g", "%"):
            text = text.replace(unit, "")
        text = text.replace(" ", "")
        if not text:
            return None
        if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", text):
            return float(text.replace(".", "").replace(",", ""))
        if "," in text and "." in text:
            if text.rfind(",") > text.rfind("."):
                text = text.replace(".", "").replace(",", ".")
            else:
                text = text.replace(",", "")
        elif "," in text:
            text = text.replace(",", ".")
        try:
            return float(text)
        except ValueError as error:
            raise ValueError(f"valor numerico no reconocido: {value!r}") from error
    raise ValueError(f"valor numerico no reconocido: {value!r}")


Number = Annotated[float | None, BeforeValidator(clean_number)]


class AmbiguityItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    fragment: str = Field(min_length=1, max_length=300)
    reason: str = Field(min_length=1, max_length=300)
    field: str | None = Field(default=None, max_length=80)
    options: list[str] = Field(default_factory=list)


class PreferredRule(BaseModel):
    model_config = ConfigDict(extra="ignore")

    item: str = Field(min_length=1, max_length=80)
    meal_slot: MealSlot | None = None


class FrequencyLimit(BaseModel):
    model_config = ConfigDict(extra="ignore")

    target: str = Field(min_length=1, max_length=80)
    kind: Literal["food", "tag", "category"] = "food"
    max_per_week: int = Field(ge=1, le=21)


class LLMProfileDraft(BaseModel):
    """Salida tolerante del LLM.

    Acepta campos extra, numeros como texto y listas incompletas. Nunca se usa
    como entrada del optimizador: primero se convierte a `NutritionProfile`.
    """

    model_config = ConfigDict(extra="ignore")

    target_kcal: Number = None
    protein_g: Number = None
    carbs_g: Number = None
    fat_g: Number = None

    excluded_categories: list[FoodCategory] = Field(default_factory=list)
    excluded_tags: list[Tag] = Field(default_factory=list)
    excluded_foods: list[str] = Field(default_factory=list)
    preferred_items: list[PreferredRule] = Field(default_factory=list)
    frequency_limits: list[FrequencyLimit] = Field(default_factory=list)

    ambiguities: list[AmbiguityItem] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)
    detected_conflicts: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def normalize_lists(self) -> LLMProfileDraft:
        self.excluded_foods = [
            item.strip() for item in self.excluded_foods if item and item.strip()
        ]
        self.missing_fields = [item.strip() for item in self.missing_fields if item.strip()]
        self.detected_conflicts = [
            item.strip() for item in self.detected_conflicts if item.strip()
        ]
        for field_name in ("target_kcal", "protein_g", "carbs_g", "fat_g"):
            value: float | None = getattr(self, field_name)
            if value is not None and value <= 0:
                setattr(self, field_name, None)
                if field_name not in self.missing_fields:
                    self.missing_fields.append(field_name)
                note = f"{field_name} no positivo en la solicitud"
                if note not in self.detected_conflicts:
                    self.detected_conflicts.append(note)
        return self

    def to_profile(self) -> NutritionProfile:
        return NutritionProfile(
            targets=NutritionTargets(
                target_kcal=self.target_kcal,
                protein_g=self.protein_g,
                carbs_g=self.carbs_g,
                fat_g=self.fat_g,
            ),
            constraints=NutritionConstraints(
                excluded_categories=self.excluded_categories,
                excluded_tags=self.excluded_tags,
                excluded_foods=self.excluded_foods,
                preferred_items=self.preferred_items,
                frequency_limits=self.frequency_limits,
            ),
            signals=SemanticSignals(
                ambiguities=self.ambiguities,
                missing_fields=self.missing_fields,
                detected_conflicts=self.detected_conflicts,
            ),
        )


class NutritionTargets(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    target_kcal: float | None = Field(default=None, gt=0, le=6000)
    kcal_tolerance_pct: float = Field(default=0.05, ge=0, le=0.2)
    protein_g: float | None = Field(default=None, ge=0, le=400)
    carbs_g: float | None = Field(default=None, ge=0, le=600)
    fat_g: float | None = Field(default=None, ge=0, le=300)
    macro_tolerance_pct: float = Field(default=0.10, ge=0, le=0.3)


class NutritionConstraints(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    excluded_categories: list[FoodCategory] = Field(default_factory=list)
    excluded_tags: list[Tag] = Field(default_factory=list)
    excluded_foods: list[str] = Field(default_factory=list)
    preferred_items: list[PreferredRule] = Field(default_factory=list)
    frequency_limits: list[FrequencyLimit] = Field(default_factory=list)


class SemanticSignals(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    ambiguities: list[AmbiguityItem] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)
    detected_conflicts: list[str] = Field(default_factory=list)


class NutritionProfile(BaseModel):
    """Perfil canonico y estricto; unica entrada valida del optimizador.

    Es inmutable a proposito: el perfil interpretado por el LLM nunca se
    modifica; la revision humana produce un `confirmed_profile` aparte.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    targets: NutritionTargets
    constraints: NutritionConstraints
    signals: SemanticSignals


class EnergyCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")

    declared_kcal: float
    estimated_kcal: float
    deviation_pct: float
    within_tolerance: bool


class RadmCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nutrient: Literal["protein", "fat", "carbs"]
    value_pct_energy: float
    min_pct: float
    max_pct: float
    within_range: bool


class ResolvedTerm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    term: str
    food_ids: list[str]
    ambiguous: bool


class GroundingReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resolved: list[ResolvedTerm] = Field(default_factory=list)
    unresolved: list[str] = Field(default_factory=list)


class ProfileValidationReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ready_for_optimization: bool
    missing_fields: list[str] = Field(default_factory=list)
    energy: EnergyCheck | None = None
    radm: list[RadmCheck] = Field(default_factory=list)
    grounding: GroundingReport
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class TokenUsage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    total_tokens: int = Field(default=0, ge=0)


class LLMAudit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: Provider
    requested_model: str
    resolved_model: str | None = None
    prompt_version: str
    temperature: float = Field(default=0.0, ge=0, le=2)
    structured_output_mode: StructuredOutputMode
    latency_ms: int = Field(ge=0)
    token_usage: TokenUsage = Field(default_factory=TokenUsage)
    models_snapshot_hash: str
    raw_response: str


class DietRequestDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=REQUEST_ID_PATTERN)
    created_at: datetime
    raw_text: str
    interpreted_profile: NutritionProfile
    validation_report: ProfileValidationReport
    confirmed_profile: NutritionProfile | None = None
    reviewed_by: str | None = None
    confirmed_at: datetime | None = None
    status: RequestStatus
    llm_audit: LLMAudit

    @model_validator(mode="after")
    def check_confirmation(self) -> DietRequestDocument:
        if self.status == "confirmed" and (
            self.confirmed_profile is None or not self.reviewed_by
        ):
            raise ValueError("una solicitud confirmada requiere perfil y revisor")
        return self


class InterpretRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    raw_text: str = Field(min_length=10, max_length=4000)
    provider: Provider | None = None
    model: str | None = Field(default=None, max_length=120)


class ConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    profile: NutritionProfile
    reviewed_by: str = Field(min_length=2, max_length=120)


class ModelOption(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    default: bool


class ProviderModels(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: Provider
    configured: bool
    default_model: str
    models: list[ModelOption]


class ModelsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    default_provider: Provider
    providers: list[ProviderModels]
