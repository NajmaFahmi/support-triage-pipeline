# FILE: src/gates/gate2_schema.py
# LIBRARY: yes — pure gate logic, no I/O side effects
# CONFIG: none — all inputs passed as parameters
# __main__: none
# CALLER: run_pipeline.py

from dataclasses import dataclass, field
import pandas as pd
import great_expectations as gx
from src.gates.contract_loader import DataContract, ColumnSpec


CONTRACT_TYPE_MAP = {
    "string":    "str",
    "timestamp": "datetime64[ns]",
    "integer":   "int64",
    "float":     "float64",
}


@dataclass
class Gate2Result:
    passed: bool
    df_clean: pd.DataFrame
    df_quarantine: pd.DataFrame
    quarantine_reasons: list[str]
    halt_reason: str = ""
    validation_summary: dict = field(default_factory=dict)


class FormatValidator:
    """
    Row-level format and value checks.
    Step 1: ticket_id regex
    Step 2: created_at parseability
    Step 3: allowed_values for categorical columns
    Does not halt — quarantines failing rows only.
    """

    TICKET_ID_PATTERN = r"^TKT-[A-Z0-9]{8}$"

    def validate(
        self, df: pd.DataFrame, columns: list[ColumnSpec]
    ) -> tuple[pd.DataFrame, pd.DataFrame, list[str]]:
        failed_mask = pd.Series(False, index=df.index)
        reasons = [""] * len(df)

        # Step 1: ticket_id format
        bad_ticket = ~df["ticket_id"].str.match(self.TICKET_ID_PATTERN, na=True)
        for idx in df[bad_ticket].index:
            reasons[idx] = (
                f"ticket_id format invalid: {repr(df.at[idx, 'ticket_id'])}"
            )
        failed_mask |= bad_ticket

        # Step 2: created_at parseability
        bad_ts = pd.to_datetime(df["created_at"], errors="coerce").isna()
        for idx in df[bad_ts & ~bad_ticket].index:
            reasons[idx] = (
                f"created_at not parseable: {repr(df.at[idx, 'created_at'])}"
            )
        failed_mask |= bad_ts

        # Step 3: allowed_values check untuk categorical columns
        for col in columns:
            if not col.allowed_values:
                continue
            already_flagged = failed_mask.copy()
            bad_val = ~df[col.name].isin(col.allowed_values)
            new_violations = bad_val & ~already_flagged
            for idx in df[new_violations].index:
                reasons[idx] = (
                    f"{col.name} value invalid: {repr(df.at[idx, col.name])} "
                    f"— allowed: {col.allowed_values}"
                )
            failed_mask |= new_violations

        df_clean = df[~failed_mask].reset_index(drop=True)
        df_failed = df[failed_mask].reset_index(drop=True)
        failed_reasons = [r for r, m in zip(reasons, failed_mask) if m]

        return df_clean, df_failed, failed_reasons


def _run_ge_type_suite(df: pd.DataFrame, contract: DataContract) -> dict:
    context = gx.get_context(mode="ephemeral")
    source = context.data_sources.add_pandas("gate2_source")
    asset = source.add_dataframe_asset("gate2_asset")
    batch = asset.add_batch_definition_whole_dataframe("gate2_batch")
    suite = context.suites.add(gx.ExpectationSuite(name="gate2_suite"))

    for col in contract.columns:
        expected_type = CONTRACT_TYPE_MAP.get(col.dtype)
        if expected_type:
            suite.add_expectation(
                gx.expectations.ExpectColumnValuesToBeOfType(
                    column=col.name,
                    type_=expected_type,
                )
            )

    definition = context.validation_definitions.add(
        gx.ValidationDefinition(
            name="gate2_validation",
            data=batch,
            suite=suite,
        )
    )
    result = definition.run(batch_parameters={"dataframe": df})
    return {
        "success": result.success,
        "statistics": result.statistics,
        "failures": [str(r) for r in result.results if not r.success],
    }


def run_gate2(df: pd.DataFrame, contract: DataContract) -> Gate2Result:
    """
    Gate 2 — Schema validation.
    Step 1: GE type check — halt if any column dtype wrong
    Step 2: FormatValidator — quarantine invalid ticket_id, created_at,
            and allowed_values violations
    """
    # Pre-parse timestamp columns before GE type check
    for col in contract.columns:
        if col.dtype == "timestamp":
            df[col.name] = pd.to_datetime(df[col.name], errors="coerce")

    # Step 1: GE type check
    summary = _run_ge_type_suite(df, contract)
    if not summary["success"]:
        return Gate2Result(
            passed=False,
            df_clean=pd.DataFrame(),
            df_quarantine=df.copy(),
            quarantine_reasons=[],
            halt_reason=f"GE type validation failed: {summary['failures']}",
            validation_summary=summary,
        )

    # Step 2: format + allowed_values validation
    validator = FormatValidator()
    df_clean, df_quarantine, reasons = validator.validate(df, contract.columns)

    return Gate2Result(
        passed=True,
        df_clean=df_clean,
        df_quarantine=df_quarantine,
        quarantine_reasons=reasons,
        validation_summary=summary,
    )