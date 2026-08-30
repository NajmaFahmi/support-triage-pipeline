# FILE: src/gates/gate5_ge_post.py
# LIBRARY: yes — pure gate logic, no I/O side effects
# CONFIG: none — all inputs passed as parameters
# __main__: none
# CALLER: run_pipeline.py

from dataclasses import dataclass, field

import pandas as pd
import great_expectations as gx

from src.gates.contract_loader import DataContract


@dataclass 
class Gate5Result:
    passed: bool
    df_clean: pd.DataFrame
    halt_reason: str = ""
    validation_summary: dict = field(default_factory=dict)


def run_gate5(df: pd.DataFrame, contract: DataContract) -> Gate5Result:
    """
    Gate 5 — Silver GE validation.
    Last hard stop before embedding generation.
    Validates Silver output: all contract columns present,
    no nulls in non-nullable columns, quality_score and
    quality_label columns attached by Gate 4.
    Always halts on failure — no partial/row quarantine.
    """
    context = gx.get_context(mode="ephemeral")
    source = context.data_sources.add_pandas("gate5_source")
    asset = source.add_dataframe_asset("gate5_asset")
    batch = asset.add_batch_definition_whole_dataframe("gate5_batch")

    suite = context.suites.add(gx.ExpectationSuite(name="gate5_suite"))

    # 1. All contract columns should present
    for col in contract.columns:
        suite.add_expectation(
            gx.expectations.ExpectColumnToExist(column=col.name)
        )

    # 2. Quality columns should present
    suite.add_expectation(
        gx.expectations.ExpectColumnToExist(column="quality_score")
    )
    suite.add_expectation(
        gx.expectations.ExpectColumnToExist(column="quality_label")
    )

    # 3. Non-nullable columns should not have null
    for col in contract.columns:
        if not col.nullable:
            suite.add_expectation(
                gx.expectations.ExpectColumnValuesToNotBeNull(column=col.name)
            )


    definition = context.validation_definitions.add(
        gx.ValidationDefinition(
            name="gate5_validation",
            data=batch,
            suite=suite,
        )
    )

    result = definition.run(batch_parameters={"dataframe": df})

    summary = {
        "success": result.success,
        "statistics": result.statistics,
        "failures": [str(r) for r in result.results if not r.success]
    }

    if not result.success:
        return Gate5Result(
            passed=False,
            df_clean=pd.DataFrame(),
            halt_reason=f"Silver validation failed: {summary['failures']}",
            validation_summary=summary,
        )

    return Gate5Result(
        passed=True,
        df_clean=df.copy(),
        validation_summary=summary,
    )