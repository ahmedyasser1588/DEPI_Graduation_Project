"""
Structured Data Parsing & Deterministic Query Service
-----------------------------------------------------
Keeps tabular business files (.csv, .xlsx, .xls, Google Sheets) OUT of raw vector chunking
so numeric tables, pricing matrices, and sales sheets never break across chunks or get
approximated by LLM generation.

Instead:
1. Parses tables into normalized JSON records under `data/documents/structured/<workspace_id>/`.
2. Builds a concise Schema & Overview Document for ChromaDB discovery only.
3. Executes deterministic Pandas/Python filtering and aggregations via `run_structured_query`.
"""

import csv
import io
import json
import logging
import re
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from xml.etree import ElementTree as ET

import pandas as pd
from langchain_core.documents import Document

from app.rag.configuration.settings import settings as rag_settings

logger = logging.getLogger(__name__)

_TABULAR_EXTENSIONS = {".csv", ".xlsx", ".xls"}


def is_tabular_filename(filename: str) -> bool:
    return Path(filename).suffix.lower() in _TABULAR_EXTENSIONS


def structured_storage_dir(workspace_id: str) -> Path:
    target = rag_settings.data_dir / "structured" / str(workspace_id)
    target.mkdir(parents=True, exist_ok=True)
    return target


def _clean_column_name(col: Any, idx: int) -> str:
    text = str(col).strip() if col is not None else ""
    text = re.sub(r"\s+", "_", text)
    return text or f"column_{idx + 1}"


def _read_xlsx_fallback(raw_bytes: bytes) -> pd.DataFrame:
    """Zero-dependency pure-Python .xlsx parser using zipfile + ElementTree."""
    ns_main = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
        shared_strings: List[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in root.findall(f"{ns_main}si"):
                parts = [t.text or "" for t in si.iter(f"{ns_main}t")]
                shared_strings.append("".join(parts))

        sheet_names = sorted(
            n for n in zf.namelist()
            if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")
        )
        if not sheet_names:
            return pd.DataFrame()

        sheet_root = ET.fromstring(zf.read(sheet_names[0]))
        rows: List[List[Any]] = []
        for row_el in sheet_root.findall(f".//{ns_main}row"):
            row_vals: List[Any] = []
            for cell in row_el.findall(f"{ns_main}c"):
                ref = cell.attrib.get("r", "")
                col_letters = re.match(r"([A-Z]+)", ref)
                if col_letters:
                    col_idx = 0
                    for ch in col_letters.group(1):
                        col_idx = col_idx * 26 + (ord(ch) - ord("A") + 1)
                    col_idx -= 1
                    while len(row_vals) < col_idx:
                        row_vals.append(None)

                cell_type = cell.attrib.get("t", "")
                val_el = cell.find(f"{ns_main}v")
                inline_el = cell.find(f"{ns_main}is")
                val: Any = None
                if cell_type == "s" and val_el is not None and val_el.text is not None:
                    s_idx = int(val_el.text)
                    val = shared_strings[s_idx] if s_idx < len(shared_strings) else val_el.text
                elif cell_type == "inlineStr" and inline_el is not None:
                    val = "".join(t.text or "" for t in inline_el.iter(f"{ns_main}t"))
                elif val_el is not None and val_el.text is not None:
                    raw_val = val_el.text
                    try:
                        val = float(raw_val) if "." in raw_val else int(raw_val)
                    except ValueError:
                        val = raw_val
                row_vals.append(val)
            if any(v is not None and str(v).strip() != "" for v in row_vals):
                rows.append(row_vals)

        if not rows:
            return pd.DataFrame()
        max_len = max(len(r) for r in rows)
        padded = [r + [None] * (max_len - len(r)) for r in rows]
        headers = [_clean_column_name(h, i) for i, h in enumerate(padded[0])]
        return pd.DataFrame(padded[1:], columns=headers)


def parse_tabular_bytes(raw_bytes: bytes, filename: str) -> pd.DataFrame:
    """Parses CSV or Excel bytes into a clean Pandas DataFrame."""
    ext = Path(filename).suffix.lower()
    if ext == ".csv":
        text = raw_bytes.decode("utf-8-sig", errors="replace")
        try:
            dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
            df = pd.read_csv(io.StringIO(text), sep=dialect.delimiter)
        except Exception:
            df = pd.read_csv(io.StringIO(text))
    elif ext in {".xlsx", ".xls"}:
        try:
            df = pd.read_excel(io.BytesIO(raw_bytes))
        except ImportError:
            if ext == ".xlsx":
                df = _read_xlsx_fallback(raw_bytes)
            else:
                raise ValueError("Reading legacy .xls files requires 'openpyxl' or 'xlrd'; please save as .xlsx or .csv.")
    else:
        raise ValueError(f"Unsupported tabular format: {ext}")

    df = df.dropna(how="all")
    df.columns = [_clean_column_name(c, idx) for idx, c in enumerate(df.columns)]
    return df


def save_structured_table(
    workspace_id: str,
    dataset_id: str,
    df: pd.DataFrame,
    filename: str,
) -> Dict[str, Any]:
    """Persists a DataFrame to workspace JSON storage and computes schema summary."""
    target_path = structured_storage_dir(workspace_id) / f"{dataset_id}.json"
    records = json.loads(df.to_json(orient="records", date_format="iso"))
    columns = [str(c) for c in df.columns]
    numeric_cols = [str(c) for c in df.select_dtypes(include=["number"]).columns]

    stats_lines: List[str] = []
    for col in numeric_cols[:8]:
        series = df[col].dropna()
        if not series.empty:
            stats_lines.append(
                f"- `{col}`: sum={round(float(series.sum()), 4)}, "
                f"avg={round(float(series.mean()), 4)}, "
                f"min={round(float(series.min()), 4)}, "
                f"max={round(float(series.max()), 4)}"
            )

    sample_rows = records[:3]
    summary_md = (
        f"Structured Dataset: {filename}\n"
        f"Dataset ID: {dataset_id}\n"
        f"Rows: {len(records)} | Columns ({len(columns)}): {', '.join(columns)}\n"
        f"Numeric Columns: {', '.join(numeric_cols) if numeric_cols else 'None'}\n"
        + ("Numeric Overview:\n" + "\n".join(stats_lines) + "\n" if stats_lines else "")
        + f"Sample Rows (first {len(sample_rows)}): {json.dumps(sample_rows, ensure_ascii=False)}\n"
        "NOTE: Use `query_structured_workspace_data` tool for exact filtering, sums, averages, or lookups."
    )

    payload = {
        "dataset_id": dataset_id,
        "workspace_id": str(workspace_id),
        "filename": filename,
        "columns": columns,
        "numeric_columns": numeric_cols,
        "row_count": len(records),
        "records": records,
    }
    target_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    return {
        "storage_path": str(target_path),
        "columns": columns,
        "numeric_columns": numeric_cols,
        "row_count": len(records),
        "summary_markdown": summary_md,
    }


def build_structured_schema_document(
    *,
    workspace_id: str,
    document_id: str,
    filename: str,
    summary_markdown: str,
) -> Document:
    """Builds a single concise schema card for ChromaDB (never raw row dumps)."""
    return Document(
        page_content=summary_markdown,
        metadata={
            "workspace_id": str(workspace_id),
            "document_id": str(document_id),
            "source": filename,
            "title": f"Table Schema: {Path(filename).stem}",
            "type": "structured_dataset_schema",
            "section": "Structured Tables",
        },
    )


def _load_workspace_datasets(workspace_id: str) -> List[Dict[str, Any]]:
    base = structured_storage_dir(workspace_id)
    datasets: List[Dict[str, Any]] = []
    for fp in sorted(base.glob("*.json")):
        try:
            datasets.append(json.loads(fp.read_text(encoding="utf-8")))
        except Exception as exc:
            logger.warning("Skipping corrupt structured table %s: %s", fp, exc)
    return datasets


def delete_structured_dataset_file(workspace_id: str, dataset_id: str) -> bool:
    fp = structured_storage_dir(workspace_id) / f"{dataset_id}.json"
    if fp.exists():
        fp.unlink(missing_ok=True)
        return True
    return False


def run_structured_query(
    *,
    workspace_id: str,
    dataset_name: Optional[str] = None,
    dataset_id: Optional[str] = None,
    operation: str = "summary",
    column: Optional[str] = None,
    filter_column: Optional[str] = None,
    filter_value: Optional[str] = None,
    group_by: Optional[str] = None,
    limit: int = 20,
) -> Dict[str, Any]:
    """
    Deterministically inspects or aggregates workspace structured datasets (.csv/.xlsx/Sheets).
    Operations: list | summary | filter | sum | avg | min | max | count | group_sum | group_count
    """
    datasets = _load_workspace_datasets(str(workspace_id))
    if not datasets:
        return {
            "status": "empty",
            "message": "No structured CSV/Excel/Sheets datasets found in this workspace yet.",
            "datasets": [],
        }

    op = (operation or "summary").strip().lower()
    if op == "list":
        return {
            "status": "ok",
            "datasets": [
                {
                    "dataset_id": d["dataset_id"],
                    "filename": d["filename"],
                    "row_count": d["row_count"],
                    "columns": d["columns"],
                    "numeric_columns": d["numeric_columns"],
                }
                for d in datasets
            ],
        }

    target = None
    if dataset_id:
        target = next((d for d in datasets if d.get("dataset_id") == str(dataset_id)), None)
    if target is None and dataset_name:
        needle = dataset_name.strip().lower()
        target = next(
            (d for d in datasets if needle in str(d.get("filename", "")).lower()),
            None,
        )
    if target is None:
        target = datasets[-1]

    df = pd.DataFrame(target.get("records", []))
    if df.empty:
        return {
            "status": "ok",
            "filename": target.get("filename"),
            "row_count": 0,
            "message": "Dataset is empty.",
        }

    if filter_column and filter_value is not None:
        if filter_column not in df.columns:
            return {
                "status": "error",
                "message": f"Filter column '{filter_column}' not found. Available columns: {list(df.columns)}",
            }
        mask = df[filter_column].astype(str).str.lower().str.contains(str(filter_value).strip().lower(), na=False)
        df = df[mask]

    safe_limit = max(1, min(int(limit or 20), 100))

    if op == "summary":
        numeric = [str(c) for c in df.select_dtypes(include=["number"]).columns]
        agg = {
            c: {
                "sum": round(float(df[c].sum()), 4),
                "avg": round(float(df[c].mean()), 4),
                "min": round(float(df[c].min()), 4),
                "max": round(float(df[c].max()), 4),
            }
            for c in numeric[:10]
            if not df[c].dropna().empty
        }
        return {
            "status": "ok",
            "dataset_id": target["dataset_id"],
            "filename": target["filename"],
            "filtered_row_count": int(len(df)),
            "columns": list(df.columns),
            "numeric_summary": agg,
            "sample_rows": json.loads(df.head(min(safe_limit, 10)).to_json(orient="records")),
        }

    if op == "filter":
        return {
            "status": "ok",
            "dataset_id": target["dataset_id"],
            "filename": target["filename"],
            "matched_rows": int(len(df)),
            "rows": json.loads(df.head(safe_limit).to_json(orient="records")),
        }

    if op == "count":
        return {
            "status": "ok",
            "dataset_id": target["dataset_id"],
            "filename": target["filename"],
            "count": int(len(df)),
        }

    if op in {"sum", "avg", "min", "max"}:
        if not column or column not in df.columns:
            return {
                "status": "error",
                "message": f"Valid numeric 'column' required for '{op}'. Available columns: {list(df.columns)}",
            }
        series = pd.to_numeric(df[column], errors="coerce").dropna()
        if series.empty:
            return {"status": "error", "message": f"Column '{column}' has no numeric values after filtering."}
        val = {
            "sum": float(series.sum()),
            "avg": float(series.mean()),
            "min": float(series.min()),
            "max": float(series.max()),
        }[op]
        return {
            "status": "ok",
            "dataset_id": target["dataset_id"],
            "filename": target["filename"],
            "operation": op,
            "column": column,
            "row_count": int(len(series)),
            "value": round(val, 4),
        }

    if op in {"group_sum", "group_count"}:
        if not group_by or group_by not in df.columns:
            return {
                "status": "error",
                "message": f"Valid 'group_by' column required. Available columns: {list(df.columns)}",
            }
        if op == "group_count":
            grouped = df.groupby(group_by, dropna=False).size().reset_index(name="count")
            grouped = grouped.sort_values("count", ascending=False).head(safe_limit)
            return {
                "status": "ok",
                "dataset_id": target["dataset_id"],
                "filename": target["filename"],
                "operation": op,
                "groups": json.loads(grouped.to_json(orient="records")),
            }
        if not column or column not in df.columns:
            return {
                "status": "error",
                "message": f"Valid numeric 'column' required for 'group_sum'. Available: {list(df.columns)}",
            }
        work_df = df.copy()
        work_df[column] = pd.to_numeric(work_df[column], errors="coerce")
        grouped = work_df.groupby(group_by, dropna=False)[column].sum().reset_index()
        grouped = grouped.sort_values(column, ascending=False).head(safe_limit)
        return {
            "status": "ok",
            "dataset_id": target["dataset_id"],
            "filename": target["filename"],
            "operation": op,
            "groups": json.loads(grouped.to_json(orient="records")),
        }

    return {
        "status": "error",
        "message": f"Unsupported operation '{operation}'. Choose from: list, summary, filter, count, sum, avg, min, max, group_sum, group_count.",
    }
