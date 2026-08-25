# FILE: src/gates/contract_loader.py
# LIBRARY: yes — pure parser, no I/O side effects after load
# CONFIG: none — contract path passed by caller
# __main__: none
# CALLER: run_pipeline.py

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
import yaml


@dataclass 
class ColumnSpec:
    name: str 
    dtype: str 
    nullable: bool 
    description: str = ""
    allowed_values: list[str] = field(default_factory=list)


@dataclass
class QualitySpec:
    min_completeness: float 
    max_duplicate_rate: float 
    min_text_length: dict[str, int] = field(default_factory=dict)


@dataclass 
class SLASpec:
    max_freshness_hours: int 
    min_rows_per_run: int


@dataclass 
class DataContract:
    version: str 
    dataset: str 
    owner: str 
    columns: list[ColumnSpec]
    quality: QualitySpec
    sla: SLASpec
    breaking_change: bool = False 
    previous_version: str = ""



class ContractLoader:
    """
    Parses a YAML contract file into a DataContract dataclass.
    Validates contract structure before parsing to catch malformed contracts early.
    """

    REQUIRED_TOP_LEVEL_KEYS = {"version", "dataset", "owner", "columns", "quality", "sla"}
    REQUIRED_COLUMN_KEYS = {"name", "type", "nullable"}  
    REQUIRED_QUALITY_KEYS = {"min_completeness", "max_duplicate_rate"}
    REQUIRED_SLA_KEYS = {"max_freshness_hours", "min_rows_per_run"}

    def __init__(self, contract_path: str | Path) -> None:
        self._path = Path(contract_path)

    # Mix of Read, Validate, Parse 
    def load(self) -> DataContract:
        """Load, validate structure, then parse into DataContract."""
        # 1. Read data contract
        raw = self._read_yaml()
        # 2. Validate data contract structure
        self._validate_structure(raw)
        # 3. Parse into DataContract class
        return self._parse(raw)

    # Read Data Contract
    def _read_yaml(self) -> dict:
        if not self._path.exists():
            raise FileNotFoundError(f"Contract not found: {self._path}")

        with open(self._path, encoding="utf-8") as f:
            return yaml.safe_load(f)

    # Validate Data Contract Structure
    def _validate_structure(self, raw: dict) -> None:
        """
        Validates that the YAML contract itself is well-formed.
        Catches missing keys before any parsing begins.
        This runs on the contract file, not on data.
        """
        # Check missing top-level keys
        missing_top_keys = self.REQUIRED_TOP_LEVEL_KEYS - set(raw.keys())
        if missing_top_keys:
            raise ValueError(f"Contract missing required top-level keys: {missing_top_keys}")

        # Check missing column keys
        for i, col in enumerate(raw.get("columns", [])):
            missing_col_keys = self.REQUIRED_COLUMN_KEYS - set(col.keys())
            if missing_col_keys:
                raise ValueError(
                    f"Column at index {i} missing required keys: {missing_col_keys}. "
                    f"Column name: {col.get('name', 'UNKNOWN')}"
                )

        # Check missing quality keys
        missing_quality_keys = self.REQUIRED_QUALITY_KEYS - set(raw.get("quality", {}).keys())
        if missing_quality_keys:
            raise ValueError(f"Contract 'quality' section missing keys: {missing_quality_keys}")

        # Check missing SLA keys
        missing_sla_keys = self.REQUIRED_SLA_KEYS - set(raw.get("sla", {}).keys())
        if missing_sla_keys:
            raise ValueError(f"Contract 'sla' section missing keys: {missing_sla_keys}")

    # Parse contract into DataContract class
    def _parse(self, raw: dict) -> DataContract:
        # parse column into ColumnSpec
        columns = [
            ColumnSpec(
                name=col["name"],
                dtype=col["type"],
                nullable=col["nullable"],
                description=col.get("description", ""),
                allowed_values=col.get("allowed_values", []),
            )
            for col in raw["columns"]
        ]

        # parse quality into QualitySpec
        quality = QualitySpec(
            min_completeness=raw["quality"]["min_completeness"],
            max_duplicate_rate=raw["quality"]["max_duplicate_rate"],
            min_text_length=raw["quality"].get("min_text_length", {}),
        )

        # parse sla into SLASpec
        sla = SLASpec(
            max_freshness_hours=raw["sla"]["max_freshness_hours"],
            min_rows_per_run=raw["sla"]["min_rows_per_run"],
        )

        # return DataContract
        return DataContract(
            version=raw["version"],
            dataset=raw["dataset"],
            owner=raw["owner"],
            columns=columns,
            quality=quality,
            sla=sla,
            breaking_change=raw.get("breaking_change", False),
            previous_version=raw.get("previous_version", ""),
        )
