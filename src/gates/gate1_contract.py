# FILE: src/gates/gate1_contract.py
# LIBRARY: yes — pure gate logic, no I/O side effects
# CONFIG: none — contract_path passed by caller
# __main__: none
# CALLER: run_pipeline.py

from dataclasses import dataclass, field
from pathlib import Path
import pandas as pd

from src.gates.contract_loader import ContractLoader
from src.gates.contract_enforcer import ContractEnforcer, EnforcementResult



@dataclass 
class Gate1Result:
    passed: bool 
    df_clean: pd.DataFrame
    df_quarantine: pd.DataFrame
    result: EnforcementResult


def run_gate1(df: pd.DataFrame, contract_path: str | Path) -> Gate1Result:
    """
    Gate 1 — Contract enforcement.
    Loads contract, enforces it against df, returns Gate1Result.
    """
    contract = ContractLoader(contract_path).load()
    enforcer = ContractEnforcer()
    enforcement = enforcer.enforce(df, contract)

    # if pipeline halted, stop
    if enforcement.pipeline_halted:
        return Gate1Result(
            passed=False,
            df_clean=pd.DataFrame(),
            df_quarantine=df.copy(),
            result=enforcement,
        )

    # if pipeline continue, throw the extra columns
    df_clean = df.drop(columns=enforcement.extra_columns, errors="ignore")

    return Gate1Result(
        passed=True,
        df_clean=df_clean,
        df_quarantine=pd.DataFrame(),
        result=enforcement,
    )