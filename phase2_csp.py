"""
Phase 2: Compute Savings Plan (CSP) optimization.

This module implements the CSP optimization process:
1. Calculate normalized compute usage (EC2 + Fargate + Lambda)
2. Apply haircut to forecasted usage
3. Build dataset #6 (including Phase 1 EC2SP results)
4. Optimize CSP commitment level
5. Run final simulation with actual usage (no haircut)
6. Calculate consolidated annual metrics
"""

from typing import Any, Dict, List, Tuple
import polars as pl
from simulator import Instrument, create_instruments_from_df, simulate_full_period
from optimizer import optimize_commitment, create_csp_instrument_template, OptimizationResult
from normalizer import add_normalized_compute_units


def filter_compute_usage(usage_df: pl.DataFrame) -> pl.DataFrame:
    """
    Filter to compute services eligible for CSP (EC2, Fargate, Lambda).

    Args:
        usage_df: DataFrame with all usage data

    Returns:
        DataFrame with only compute usage
    """
    return usage_df.filter(
        pl.col("line_item_product_code").is_in(["AmazonEC2", "AmazonECS", "AWSLambda"])
    )


def apply_haircut(usage_df: pl.DataFrame, haircut_factor: float = 0.70) -> pl.DataFrame:
    """
    Apply haircut to forecasted usage to reduce overcommitment risk.

    Args:
        usage_df: DataFrame with usage data
        haircut_factor: Factor to multiply usage (default 0.70 = 30% haircut)

    Returns:
        DataFrame with forecasted usage columns added
    """
    return usage_df.with_columns([
        (pl.col("usage_baseline") * haircut_factor).alias("forecasted_usage_baseline"),
        (pl.col("cost_baseline") * haircut_factor).alias("forecasted_cost_baseline"),
        (pl.col("normalized_compute_units") * haircut_factor).alias("forecasted_normalized_units"),
    ])


def build_dataset_6(
    cur_df: pl.DataFrame,
    active_commitments_df: pl.DataFrame,
    new_ec2sp_instruments: List[Instrument],
    haircut_factor: float = 0.70,
) -> Tuple[pl.DataFrame, List[Instrument]]:
    """
    Build dataset #6 for CSP optimization.

    Includes:
    - Compute usage from CUR (EC2, Fargate, Lambda)
    - L12M historical usage
    - Normalized compute units
    - Forecasted usage (with haircut)
    - Active RI/SP commitments
    - New EC2SP commitments from Phase 1

    Args:
        cur_df: Full CUR DataFrame with rates added
        active_commitments_df: DataFrame with active RI/SP commitments
        new_ec2sp_instruments: List of new EC2SP instruments from Phase 1
        haircut_factor: Haircut factor for forecasted usage (default 0.70)

    Returns:
        Tuple of (dataset DataFrame, list of all active Instrument objects including new EC2SP)
    """
    print("\n" + "="*80)
    print("Building Dataset #6 for CSP Optimization")
    print("="*80)

    # Step 1: Filter to compute services only
    print("\n[1/5] Filtering to compute services (EC2, Fargate, Lambda)...")
    compute_usage = filter_compute_usage(cur_df)
    print(f"  Filtered to {compute_usage.height:,} compute usage line items")

    service_breakdown = (
        compute_usage
        .group_by("line_item_product_code")
        .agg([
            pl.count().alias("line_items"),
            pl.col("cost_baseline").sum().alias("total_cost"),
        ])
        .sort("total_cost", descending=True)
    )
    print(f"\n  Service breakdown:")
    for row in service_breakdown.iter_rows(named=True):
        print(f"    - {row['line_item_product_code']}: "
              f"{row['line_items']:,} items, "
              f"${row['total_cost']:,.2f}")

    # Step 2: Add normalized compute units
    print("\n[2/5] Calculating normalized compute units...")
    compute_usage = add_normalized_compute_units(compute_usage)
    total_normalized = compute_usage["normalized_compute_units"].sum()
    print(f"  Total normalized compute units: {total_normalized:,.2f}")

    # Step 3: Apply haircut to forecasted usage
    print(f"\n[3/5] Applying haircut factor: {haircut_factor} (keeping {haircut_factor*100}% of usage)...")
    compute_usage = apply_haircut(compute_usage, haircut_factor)
    original_cost = compute_usage["cost_baseline"].sum()
    forecasted_cost = compute_usage["forecasted_cost_baseline"].sum()
    print(f"  Original baseline cost: ${original_cost:,.2f}")
    print(f"  Forecasted cost (after haircut): ${forecasted_cost:,.2f}")
    print(f"  Reduction: ${original_cost - forecasted_cost:,.2f} ({(1-haircut_factor)*100:.0f}%)")

    # Step 4: Create Instrument objects from active commitments
    print("\n[4/5] Loading active RI/SP commitments...")
    active_instruments = create_instruments_from_df(active_commitments_df)
    print(f"  Loaded {len(active_instruments)} active instruments")

    # Step 5: Add new EC2SP instruments from Phase 1
    print("\n[5/5] Adding new EC2SP instruments from Phase 1...")
    print(f"  Adding {len(new_ec2sp_instruments)} new EC2SP instrument(s)")
    for inst in new_ec2sp_instruments:
        print(f"    - {inst.commitment_type}: ${inst.hourly_commitment:.2f}/hr "
              f"({inst.region}/{inst.instance_family})")

    # Combine all instruments
    all_instruments = active_instruments + new_ec2sp_instruments

    print("\n" + "="*80)
    print(f"Dataset #6 built successfully: {compute_usage.height:,} line items")
    print(f"Total instruments: {len(all_instruments)} (active + new EC2SP)")
    print("="*80 + "\n")

    return compute_usage, all_instruments


def run_final_simulation(
    cur_df: pl.DataFrame,
    all_instruments: List[Instrument],
) -> Tuple[pl.DataFrame, Dict[str, float]]:
    """
    Run final simulation with actual usage (no haircut) to calculate real expected savings.

    Args:
        cur_df: Full CUR DataFrame with actual usage
        all_instruments: All instruments (active RI/SP + new EC2SP + new CSP)

    Returns:
        Tuple of (simulation result DataFrame, metrics dictionary)
    """
    print("\n" + "="*80)
    print("Running Final Simulation (Actual Usage - No Haircut)")
    print("="*80)

    # Filter to compute usage
    compute_usage = filter_compute_usage(cur_df)
    print(f"\nProcessing {compute_usage.height:,} actual usage line items")

    # Add normalized compute units (needed for CSP matching)
    compute_usage = add_normalized_compute_units(compute_usage)

    # Run simulation
    result_df, metrics = simulate_full_period(compute_usage, all_instruments)

    print("\nFinal Simulation Results:")
    print(f"  Baseline cost: ${metrics['total_baseline_cost']:,.2f}")
    print(f"  Final cost: ${metrics['total_final_cost']:,.2f}")
    print(f"  Total savings: ${metrics['total_savings']:,.2f}")
    print(f"  Savings %: {metrics['savings_pct']:.2f}%")

    print("\n" + "="*80 + "\n")

    return result_df, metrics


def calculate_consolidated_metrics(
    final_result_df: pl.DataFrame,
    all_instruments: List[Instrument],
) -> Dict[str, Any]:
    """
    Calculate consolidated annual metrics by instrument type.

    Args:
        final_result_df: Result DataFrame from final simulation
        all_instruments: All instruments used in optimization

    Returns:
        Dictionary with consolidated metrics
    """
    print("\n" + "="*80)
    print("Calculating Consolidated Annual Metrics")
    print("="*80)

    metrics = {
        "by_instrument_type": {},
        "by_instrument_arn": {},
        "total_annual_savings": 0.0,
        "total_annual_cost": 0.0,
        "total_baseline_annual_cost": 0.0,
    }

    # Calculate totals
    total_baseline = final_result_df["cost_baseline"].sum()
    total_final = final_result_df["cost_final"].sum() if "cost_final" in final_result_df.columns else 0.0
    total_savings = final_result_df["savings_vs_baseline_cost"].sum() if "savings_vs_baseline_cost" in final_result_df.columns else 0.0

    # Annualize (multiply by hours in year)
    hours_per_year = 8760
    metrics["total_baseline_annual_cost"] = total_baseline * hours_per_year
    metrics["total_annual_cost"] = total_final * hours_per_year
    metrics["total_annual_savings"] = total_savings * hours_per_year

    print(f"\nCompany-wide Annual Metrics:")
    print(f"  Baseline annual cost: ${metrics['total_baseline_annual_cost']:,.2f}")
    print(f"  Optimized annual cost: ${metrics['total_annual_cost']:,.2f}")
    print(f"  Total annual savings: ${metrics['total_annual_savings']:,.2f}")
    print(f"  Savings %: {(metrics['total_annual_savings'] / metrics['total_baseline_annual_cost'] * 100):.2f}%")

    # Calculate per-instrument metrics
    print(f"\nPer-Instrument Metrics:")
    for inst in all_instruments:
        arn = inst.arn
        commit_col = f"{arn}_commit_usd_start"
        used_col = f"{arn}_commit_usd_used"
        cost_col = f"{arn}_cost_effective"

        if commit_col in final_result_df.columns and used_col in final_result_df.columns:
            total_commit = final_result_df[commit_col].sum()
            total_used = final_result_df[used_col].sum()
            total_cost = final_result_df[cost_col].sum() if cost_col in final_result_df.columns else 0.0

            utilization = (total_used / total_commit * 100) if total_commit > 0 else 0.0
            annual_cost = total_cost * hours_per_year

            inst_type = inst.commitment_type
            if inst_type not in metrics["by_instrument_type"]:
                metrics["by_instrument_type"][inst_type] = {
                    "count": 0,
                    "total_commitment": 0.0,
                    "total_used": 0.0,
                    "avg_utilization": 0.0,
                    "annual_cost": 0.0,
                }

            metrics["by_instrument_type"][inst_type]["count"] += 1
            metrics["by_instrument_type"][inst_type]["total_commitment"] += total_commit * hours_per_year
            metrics["by_instrument_type"][inst_type]["total_used"] += total_used * hours_per_year
            metrics["by_instrument_type"][inst_type]["annual_cost"] += annual_cost

            metrics["by_instrument_arn"][arn] = {
                "type": inst_type,
                "commitment_hourly": inst.hourly_commitment,
                "commitment_annual": (inst.hourly_commitment or 0.0) * hours_per_year,
                "utilization": utilization,
                "annual_cost": annual_cost,
            }

            print(f"  {inst_type} ({arn[:50]}...):")
            print(f"    Commitment: ${inst.hourly_commitment:.2f}/hr (${(inst.hourly_commitment or 0.0) * hours_per_year:,.2f}/yr)")
            print(f"    Utilization: {utilization:.2f}%")
            print(f"    Annual cost: ${annual_cost:,.2f}")

    # Calculate average utilization by type
    for inst_type, type_metrics in metrics["by_instrument_type"].items():
        if type_metrics["total_commitment"] > 0:
            type_metrics["avg_utilization"] = (
                type_metrics["total_used"] / type_metrics["total_commitment"] * 100
            )

    print("\nBy Instrument Type Summary:")
    for inst_type, type_metrics in metrics["by_instrument_type"].items():
        print(f"  {inst_type}:")
        print(f"    Count: {type_metrics['count']}")
        print(f"    Total annual commitment: ${type_metrics['total_commitment']:,.2f}")
        print(f"    Avg utilization: {type_metrics['avg_utilization']:.2f}%")
        print(f"    Annual cost: ${type_metrics['annual_cost']:,.2f}")

    print("\n" + "="*80 + "\n")

    return metrics


def run_phase2_csp_optimization(
    cur_df: pl.DataFrame,
    active_commitments_df: pl.DataFrame,
    new_ec2sp_instruments: List[Instrument],
    haircut_factor: float = 0.70,
    min_utilization: float = 90.0,
    term_years: float = 1.0,
    payment_option: str = "No Upfront",
) -> Tuple[Instrument, Dict[str, Any]]:
    """
    Run complete Phase 2 CSP optimization.

    Args:
        cur_df: Full CUR DataFrame with rates
        active_commitments_df: Active RI/SP commitments
        new_ec2sp_instruments: New EC2SP instruments from Phase 1
        haircut_factor: Haircut for forecasted usage (default 0.70)
        min_utilization: Minimum utilization threshold (default 90%)
        term_years: Term length (default 1.0)
        payment_option: Payment option (default "No Upfront")

    Returns:
        Tuple of (new CSP instrument, consolidated metrics dictionary)
    """
    print("\n" + "#"*80)
    print("# PHASE 2: COMPUTE SAVINGS PLAN (CSP) OPTIMIZATION")
    print("#"*80 + "\n")

    # Step 1: Build dataset #6
    dataset, all_instruments = build_dataset_6(
        cur_df,
        active_commitments_df,
        new_ec2sp_instruments,
        haircut_factor,
    )

    # Step 2: Create CSP instrument template
    print("\n" + "="*80)
    print("Creating CSP Instrument Template")
    print("="*80)
    csp_template = create_csp_instrument_template(
        term_years=term_years,
        payment_option=payment_option,
    )
    print(f"  ARN: {csp_template.arn}")
    print(f"  Type: {csp_template.commitment_type}")
    print(f"  Term: {term_years} year(s)")
    print(f"  Payment: {payment_option}")
    print("="*80 + "\n")

    # Step 3: Optimize CSP commitment
    # Use forecasted usage for optimization
    optimization_df = dataset.with_columns([
        pl.col("forecasted_usage_baseline").alias("usage_baseline"),
        pl.col("forecasted_cost_baseline").alias("cost_baseline"),
    ])

    result = optimize_commitment(
        usage_df=optimization_df,
        active_instruments=all_instruments,
        candidate_instrument_template=csp_template,
        min_utilization=min_utilization,
    )

    # Step 4: Create new CSP instrument
    if result and result.optimal_commitment > 0:
        new_csp = create_csp_instrument_template(
            term_years=term_years,
            payment_option=payment_option,
        )
        new_csp.hourly_commitment = result.optimal_commitment

        print(f"\nNew CSP Commitment Found:")
        print(f"  Commitment: ${new_csp.hourly_commitment:.2f}/hr")
        print(f"  Estimated annual savings (on forecasted usage): ${result.total_savings * 8760:,.2f}")
        print(f"  Utilization (on forecasted usage): {result.utilization:.2f}%")
    else:
        print("\n[WARNING] No optimal CSP commitment found")
        new_csp = None

    # Step 5: Run final simulation with actual usage (no haircut)
    if new_csp:
        final_instruments = all_instruments + [new_csp]
    else:
        final_instruments = all_instruments

    final_result_df, final_metrics = run_final_simulation(
        cur_df,
        final_instruments,
    )

    # Step 6: Calculate consolidated annual metrics
    consolidated_metrics = calculate_consolidated_metrics(
        final_result_df,
        final_instruments,
    )

    # Add final simulation metrics
    consolidated_metrics["final_simulation"] = final_metrics

    print("\n" + "#"*80)
    print("# PHASE 2 COMPLETE")
    if new_csp:
        print(f"# New CSP Recommendation:")
        print(f"#   Commitment: ${new_csp.hourly_commitment:.2f}/hr")
        print(f"#   Annual Commitment: ${new_csp.hourly_commitment * 8760:,.2f}")
        print(f"#   Actual Annual Savings: ${consolidated_metrics['total_annual_savings']:,.2f}")
    else:
        print("# No CSP recommendation")
    print("#"*80 + "\n")

    return new_csp, consolidated_metrics
