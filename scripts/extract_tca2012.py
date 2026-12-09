"""Extrae la Tabla de Composicion de Alimentos (INN, revision 2012) a CSV.

Estrategia
----------
La TCA usa tablas verticales con encabezados jerarquicos ("Arroz:", "Cerdo:").
Una extraccion por texto plano desalinea columnas y fragmenta nombres, por eso
aqui se usa la deteccion de tablas de PyMuPDF y se resuelve cada columna por
contenido, no por posicion fija.

Las tablas de energia/macros y las de carbohidratos/fibra/minerales estan en
paginas alternas y se unen por el numero de alimento (columna "Nº").
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PDF = PROJECT_ROOT / "docs" / "referencias" / "TCA_2012.pdf"
DEFAULT_OUT = PROJECT_ROOT / "data" / "raw" / "tca2012_extracted.csv"
DEFAULT_ISSUES = PROJECT_ROOT / "data" / "raw" / "tca2012_issues.csv"

# La tabla principal de la TCA ocupa las paginas 28-127 del PDF. A partir de la
# pagina 129 comienza un anexo (CAICET) con numeracion propia que no debe mezclarse.
MAIN_TABLE_START = 27
MAIN_TABLE_END = 127

GROUP_PATTERNS = [
    (r"aut[oó]ctonos|amazonas", "Alimentos autoctonos del estado Amazonas"),
    (r"cereales", "Cereales y derivados"),
    (r"tub[eé]rculos|ra[ií]ces", "Tuberculos y raices"),
    (r"legumbres|leguminosas", "Legumbres y leguminosas"),
    (r"carnes", "Carnes y productos carnicos"),
    (r"pescados|mariscos", "Pescados y mariscos"),
    (r"huevos", "Huevos"),
    (r"leche|l[aá]cteos", "Leche y productos lacteos"),
    (r"grasas|aceites", "Grasas y aceites"),
    (r"frutas", "Frutas y derivados"),
    (r"nueces", "Nueces y afines"),
    (r"bebidas", "Bebidas alcoholicas y analcoholicas"),
    (r"preparados", "Alimentos preparados"),
    (r"alimentos varios", "Alimentos varios"),
]

FRAGMENT_PREFIXES = ("de ", "del ", "con ", "sin ", "en ", "al ", "a la ", "a los ")


@dataclass
class Record:
    code: int
    name_raw: str = ""
    heading: str = ""
    group: str = ""
    page: int = 0
    kcal: float | None = None
    protein_g: float | None = None
    fat_g: float | None = None
    carbs_avail_g: float | None = None
    carbs_total_g: float | None = None
    fiber_g: float | None = None
    calcium_mg: float | None = None
    phosphorus_mg: float | None = None
    iron_mg: float | None = None
    flags: list[str] = field(default_factory=list)

    @property
    def name(self) -> str:
        raw = re.sub(r"\s+", " ", self.name_raw).strip(" ,;.")
        heading = re.sub(r"\s+", " ", self.heading).strip(" :")
        if heading and heading.lower() not in raw.lower():
            return f"{heading} {raw}".strip()
        return raw


def parse_num(token: object) -> float | None:
    """Convierte numeros en formato venezolano ("41,3", "1.893") a float."""
    if token is None:
        return None
    text = str(token).strip()
    if not text or text in {"-", "--", "---"}:
        return None
    calculated = text.startswith("(") and text.endswith(")")
    text = text.strip("()").strip()
    if not text:
        return None
    if re.fullmatch(r"\d{1,3}(\.\d{3})+", text):
        value = float(text.replace(".", ""))
    elif re.fullmatch(r"\d{1,3}(,\d{3})+", text):
        value = float(text.replace(",", ""))
    else:
        text = text.replace(".", "").replace(",", ".")
        try:
            value = float(text)
        except ValueError:
            return None
    return value if not calculated or value >= 0 else None


def numbers_in(token: object) -> list[float]:
    if token is None:
        return []
    found = re.findall(r"\d+(?:[.,]\d+)*", str(token))
    return [v for v in (parse_num(f) for f in found) if v is not None]


def detect_group(page: pymupdf.Page) -> str | None:
    """Detecta el titulo de grupo (p. ej. "CARNES Y PRODUCTOS CARNICOS").

    El titulo siempre precede a la linea "Valores nutritivos por 100g", asi que
    se usa esa linea como ancla en lugar de buscar palabras sueltas, que
    confundirian la columna "Grasas" con el grupo "Grasas y aceites".
    """
    lines = [line.strip() for line in page.get_text("text").splitlines() if line.strip()]
    for index, line in enumerate(lines):
        if "valores nutritivos por 100" not in line.lower():
            continue
        for candidate in reversed(lines[max(0, index - 3) : index]):
            low = candidate.lower()
            if "tabla" in low or "composici" in low:
                continue
            for pattern, label in GROUP_PATTERNS:
                if re.search(pattern, low):
                    return label
    return None


def dense(rows: list[list[object]], index: int, low: float, high: float) -> int:
    count = 0
    for row in rows:
        if len(row) <= index:
            continue
        value = parse_num(row[index])
        if value is not None and low <= value <= high:
            count += 1
    return count


def resolve_numeric_col(
    rows: list[list[object]], declared: int | None, candidates: list[int], low: float, high: float
) -> int | None:
    """Elige la columna real de un nutriente cuando el PDF corre las celdas."""
    usable = [c for c in candidates if c < max((len(r) for r in rows), default=0)]
    if not usable:
        return None
    scores = {c: dense(rows, c, low, high) for c in usable}
    if declared is not None and scores.get(declared, 0) >= max(scores.values()) * 0.5:
        return declared
    best = max(scores, key=lambda c: (scores[c], -c))
    return best if scores[best] > 0 else declared


def extract_energy_tables(doc: pymupdf.Document, records: dict[int, Record]) -> None:
    group = ""
    heading = ""
    for page in doc:
        if page.number < MAIN_TABLE_START or page.number >= MAIN_TABLE_END:
            continue
        page_group = detect_group(page)
        if page_group and page_group != group:
            group = page_group
            heading = ""
        for table in page.find_tables().tables:
            data = table.extract()
            if not data or len(data) < 2:
                continue
            header = [str(c or "").strip().lower() for c in data[0]]
            if not any("calor" in c for c in header) or not any("prote" in c for c in header):
                continue
            rows = [r for r in data[2:] if r and str(r[0] or "").strip().isdigit()]
            if not rows:
                continue

            kcal_declared = next(i for i, c in enumerate(header) if "calor" in c)
            merged_name = kcal_declared == 1
            if merged_name:
                trailing = sum(
                    1
                    for r in rows
                    if len(r) > 1 and re.search(r"\s\d+(?:[.,]\d+)?$", str(r[1] or ""))
                )
                in_col2 = dense(rows, 2, 1, 900)
                merged_name = trailing >= in_col2
                kcal_col = None if merged_name else resolve_numeric_col(rows, 2, [2], 1, 900)
            else:
                kcal_col = resolve_numeric_col(
                    rows, kcal_declared, [kcal_declared, kcal_declared + 1], 1, 900
                )

            protein_declared = next((i for i, c in enumerate(header) if "prote" in c), None)
            fat_declared = next((i for i, c in enumerate(header) if "gras" in c), None)
            protein_col = resolve_numeric_col(
                rows,
                protein_declared,
                [protein_declared] if protein_declared is not None else [],
                0,
                100,
            )
            fat_col = resolve_numeric_col(
                rows, fat_declared, [fat_declared] if fat_declared is not None else [], 0, 100
            )

            for row in data[1:]:
                if not row or len(row) < 2:
                    continue
                code_raw = str(row[0] or "").strip()
                label = str(row[1] or "").strip()
                if not code_raw and label:
                    # Los encabezados de subgrupo ("Arroz:", "Cerdo:") terminan en
                    # dos puntos; las notas al pie y las lineas de continuacion no.
                    if label.endswith(":") and len(label) < 50 and not re.search(r"\d", label):
                        heading = label.rstrip(":").strip()
                    continue
                if not code_raw.isdigit():
                    continue
                code = int(code_raw)
                if code in records and records[code].page == page.number + 1:
                    # El PDF imprime un codigo repetido en el anexo amazonico.
                    code = max(records) + 1
                record = records.get(code) or Record(code=code)
                if record.kcal is None:
                    record.page = page.number + 1
                    record.group = group
                    record.heading = heading
                    record.name_raw = label
                    if merged_name:
                        match = re.match(r"^(.*?)\s+(\d+(?:[.,]\d+)?)$", label)
                        if match:
                            record.name_raw = match.group(1).strip()
                            record.kcal = parse_num(match.group(2))
                    elif kcal_col is not None and kcal_col < len(row):
                        record.kcal = parse_num(row[kcal_col])
                    if protein_col is not None and protein_col < len(row):
                        record.protein_g = parse_num(row[protein_col])
                    if fat_col is not None and fat_col < len(row):
                        record.fat_g = parse_num(row[fat_col])
                records[code] = record


def extract_carb_tables(doc: pymupdf.Document, records: dict[int, Record]) -> None:
    for page in doc:
        if page.number < MAIN_TABLE_START or page.number >= MAIN_TABLE_END:
            continue
        for table in page.find_tables().tables:
            data = table.extract()
            if not data or len(data) < 2:
                continue
            header = [str(c or "").strip().lower() for c in data[0]]
            sub = [str(c or "").strip().lower() for c in data[1]]
            carb_idx = next((i for i, c in enumerate(header) if "carbohidrato" in c), None)
            if carb_idx is None:
                continue
            fiber_idx = next((i for i, c in enumerate(header) if "fibra" in c), None)
            calcium_idx = next((i for i, c in enumerate(header) if "calcio" in c), None)
            phos_idx = next((i for i, c in enumerate(header) if "f" in c and "foro" in c), None)
            iron_idx = next((i for i, c in enumerate(header) if "hierro" in c), None)

            separate_fiber = (
                fiber_idx is not None
                and fiber_idx + 1 < len(sub)
                and "total" in sub[fiber_idx]
                and "insoluble" in sub[fiber_idx + 1]
            )
            separate_carbs = (
                carb_idx + 1 < len(sub)
                and "dispon" in sub[carb_idx]
                and sub[carb_idx + 1].strip() in {"totales", "total"}
            )

            for row in data[2:]:
                if not row or len(row) < 2:
                    continue
                code_raw = str(row[0] or "").strip()
                if not code_raw.isdigit():
                    continue
                record = records.get(int(code_raw))
                if record is None:
                    continue
                # "Dispon." y "Totales" pueden venir en celdas separadas o
                # concatenadas ("41,3 60,7") segun la pagina.
                if separate_carbs:
                    if carb_idx + 1 < len(row):
                        record.carbs_avail_g = parse_num(row[carb_idx])
                        record.carbs_total_g = parse_num(row[carb_idx + 1])
                else:
                    values = numbers_in(row[carb_idx]) if carb_idx < len(row) else []
                    if len(values) >= 2:
                        record.carbs_avail_g, record.carbs_total_g = values[0], values[1]
                    elif len(values) == 1:
                        record.carbs_avail_g = record.carbs_total_g = values[0]
                if fiber_idx is not None and fiber_idx < len(row):
                    if separate_fiber and fiber_idx + 1 < len(row):
                        record.fiber_g = parse_num(row[fiber_idx])
                    else:
                        values = numbers_in(row[fiber_idx])
                        if values:
                            record.fiber_g = values[0]
                for index, attr in (
                    (calcium_idx, "calcium_mg"),
                    (phos_idx, "phosphorus_mg"),
                    (iron_idx, "iron_mg"),
                ):
                    if index is not None and index < len(row) and getattr(record, attr) is None:
                        values = numbers_in(row[index])
                        if values:
                            setattr(record, attr, values[0])


def add_flags(record: Record) -> None:
    flags: list[str] = []
    if record.kcal is None:
        flags.append("sin_kcal")
    if record.protein_g is None:
        flags.append("sin_proteina")
    if record.fat_g is None:
        flags.append("sin_grasa")
    if record.carbs_total_g is None:
        flags.append("sin_carbohidratos")
    if record.kcal is not None and record.protein_g is not None and record.fat_g is not None:
        carbs = record.carbs_avail_g if record.carbs_avail_g is not None else 0.0
        estimate = 4 * record.protein_g + 4 * carbs + 9 * record.fat_g
        if record.kcal > 0 and abs(estimate - record.kcal) / record.kcal > 0.35:
            flags.append(f"kcal_incoherente_estimado_{estimate:.0f}")
    if len(record.name.split()) <= 1:
        flags.append("nombre_una_palabra")
    if record.name.lower().startswith(FRAGMENT_PREFIXES):
        flags.append("nombre_fragmento")
    if not record.group:
        flags.append("sin_grupo")
    record.flags = flags


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", type=Path, default=DEFAULT_PDF)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--issues", type=Path, default=DEFAULT_ISSUES)
    args = parser.parse_args(argv)

    if not args.pdf.exists():
        print(f"No existe el PDF: {args.pdf}", file=sys.stderr)
        return 1

    doc = pymupdf.open(args.pdf)
    records: dict[int, Record] = {}
    extract_energy_tables(doc, records)
    extract_carb_tables(doc, records)
    for record in records.values():
        add_flags(record)

    ordered = [records[code] for code in sorted(records)]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "tca_code", "tca_group", "name", "name_raw", "heading", "page",
        "kcal", "protein_g", "fat_g", "carbs_avail_g", "carbs_total_g", "fiber_g",
        "calcium_mg", "phosphorus_mg", "iron_mg", "flags",
    ]
    with args.out.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for record in ordered:
            writer.writerow(
                {
                    "tca_code": record.code,
                    "tca_group": record.group,
                    "name": record.name,
                    "name_raw": record.name_raw,
                    "heading": record.heading,
                    "page": record.page,
                    "kcal": record.kcal,
                    "protein_g": record.protein_g,
                    "fat_g": record.fat_g,
                    "carbs_avail_g": record.carbs_avail_g,
                    "carbs_total_g": record.carbs_total_g,
                    "fiber_g": record.fiber_g,
                    "calcium_mg": record.calcium_mg,
                    "phosphorus_mg": record.phosphorus_mg,
                    "iron_mg": record.iron_mg,
                    "flags": "|".join(record.flags),
                }
            )

    with_issues = [record for record in ordered if record.flags]
    with args.issues.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for record in with_issues:
            writer.writerow(
                {
                    "tca_code": record.code,
                    "tca_group": record.group,
                    "name": record.name,
                    "name_raw": record.name_raw,
                    "heading": record.heading,
                    "page": record.page,
                    "kcal": record.kcal,
                    "protein_g": record.protein_g,
                    "fat_g": record.fat_g,
                    "carbs_avail_g": record.carbs_avail_g,
                    "carbs_total_g": record.carbs_total_g,
                    "fiber_g": record.fiber_g,
                    "calcium_mg": record.calcium_mg,
                    "phosphorus_mg": record.phosphorus_mg,
                    "iron_mg": record.iron_mg,
                    "flags": "|".join(record.flags),
                }
            )

    missing_kcal = sum(1 for record in ordered if record.kcal is None)
    print(f"Extraidos {len(ordered)} alimentos")
    print(f"  sin kcal: {missing_kcal}")
    print(f"  con observaciones: {len(with_issues)}")
    print(f"  CSV: {args.out}")
    print(f"  observaciones: {args.issues}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
