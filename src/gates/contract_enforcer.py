# FILE: src/gates/contract_enforcer.py
# LIBRARY: yes — pure checker, no I/O, no side effects
# CONFIG: none — all inputs passed as parameters
# __main__: none
# CALLER: gate1_contract.py

from dataclasses import dataclass, field
import pandas as pd
from src.gates.contract_loader import DataContract


@dataclass
class EnforcementResult:
    pipeline_halted: bool 
    missing_columns: list[str]
    extra_columns: list[str]
    row_count: int 
    min_rows_required: int 
    violations: list[str]


class ContractEnforcer:
    """
    Checks a DataFrame against a DataContract.
    Returns EnforcementResult — caller decides what to do with it.
    """
    def enforce(self, df: pd.DataFrame, contract: DataContract) -> EnforcementResult:
        violations = []

        # 1. Check required columns in Data Contract must appear in dataset
        contract_columns = {col.name for col in contract.columns}
        df_columns = set(df.columns)

        missing_columns = sorted(contract_columns - df_columns)
        extra_columns = sorted(df_columns - contract_columns)

        if missing_columns:
            violations.append(f"Missing required columns: {missing_columns}")

        if extra_columns:
            violations.append(f"Extra columns not in contract (will be dropped / excluded): {extra_columns}")

        # 2. Check the number of rows must exceed minimum rows SLA
        row_count = len(df)
        min_rows_required = contract.sla.min_rows_per_run

        if row_count < min_rows_required:
            violations.append(f"Row count {row_count} below SLA minimum {min_rows_required}")

        # 3. Stopping pipeline if violate one of the rules
        pipeline_halted = bool(missing_columns) or (row_count < min_rows_required)

        return EnforcementResult(
            pipeline_halted=pipeline_halted,
            missing_columns=missing_columns,
            extra_columns=extra_columns,
            row_count=row_count,
            min_rows_required=min_rows_required,
            violations=violations
        )