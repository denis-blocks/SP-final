"""
Phase 1: EC2 Savings Plan (EC2SP) optimization.

This module implements the EC2SP optimization process:
1. Filter to EC2-only usage
2. Apply haircut to forecasted usage
3. Build dataset #5
4. Optimize commitment level
5. Return new EC2SP instrument
"""

from typing import List, Tuple
import polars as pl
from simulator import Instrument, create_instruments_from_df
from optimizer import optimize_commitment, create_ec2sp_instrument_template, OptimizationResult
from normalizer import get_instance_family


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
    ])


def filter_ec2_usage(usage_df: pl.DataFrame) -> pl.DataFrame:
    """
    Filter to EC2-only usage for EC2SP optimization.

    Args:
        usage_df: DataFrame with all usage data

    Returns:
        DataFrame with only EC2 usage
    """
    return usage_df.filter(
        (pl.col("line_item_product_code") == "AmazonEC2") &
        (pl.col("line_item_usage_type").str.contains("BoxUsage|DedicatedUsage"))
    )


def add_instance_family_column(usage_df: pl.DataFrame) -> pl.DataFrame:
    """
    Add instance family column for grouping.

    Args:
        usage_df: DataFrame with EC2 usage

    Returns:
        DataFrame with 'instance_family' column added
    """
    # Extract instance family from instance_type
    def extract_family(instance_type: str | None) -> str:
        if not instance_type:
            return "unknown"
        parts = instance_type.split(".")
        return parts[0] if parts else "unknown"

    return usage_df.with_columns([
        pl.col("product_instance_type")
        .map_elements(extract_family, return_dtype=pl.Utf8)
        .alias("instance_family")
    ])


def build_dataset_5(
    cur_df: pl.DataFrame,
    active_commitments_df: pl.DataFrame,
    flat_lines_df: pl.DataFrame,
    haircut_factor: float = 0.70,
) -> Tuple[pl.DataFrame, List[Instrument]]:
    """
    Build dataset #5 for EC2SP optimization.

    Includes:
    - EC2 usage from CUR
    - L12M historical usage
    - Forecasted usage (with haircut)
    - Active RI/SP commitments
    - Flat line baseline recommendations

    Args:
        cur_df: Full CUR DataFrame with rates added
        active_commitments_df: DataFrame with active RI/SP commitments
        flat_lines_df: DataFrame with flat line analysis results
        haircut_factor: Haircut factor for forecasted usage (default 0.70)

    Returns:
        Tuple of (dataset DataFrame, list of active Instrument objects)
    """
    print("\n" + "="*80)
    print("Building Dataset #5 for EC2SP Optimization")
    print("="*80)

    # Step 1: Filter to EC2-only usage
    print("\n[1/5] Filtering to EC2-only usage...")
    ec2_usage = filter_ec2_usage(cur_df)
    print(f"  Filtered to {ec2_usage.height:,} EC2 usage line items")

    # Step 2: Add instance family column
    print("\n[2/5] Adding instance family column...")
    ec2_usage = add_instance_family_column(ec2_usage)
    families = ec2_usage["instance_family"].unique().to_list()
    print(f"  Found {len(families)} unique instance families: {families[:10]}...")

    # Step 3: Apply haircut to forecasted usage
    print(f"\n[3/5] Applying haircut factor: {haircut_factor} (keeping {haircut_factor*100}% of usage)...")
    ec2_usage = apply_haircut(ec2_usage, haircut_factor)
    original_cost = ec2_usage["cost_baseline"].sum()
    forecasted_cost = ec2_usage["forecasted_cost_baseline"].sum()
    print(f"  Original baseline cost: ${original_cost:,.2f}")
    print(f"  Forecasted cost (after haircut): ${forecasted_cost:,.2f}")
    print(f"  Reduction: ${original_cost - forecasted_cost:,.2f} ({(1-haircut_factor)*100:.0f}%)")

    # Step 4: Create Instrument objects from active commitments
    print("\n[4/5] Loading active RI/SP commitments...")
    active_instruments = create_instruments_from_df(active_commitments_df)
    print(f"  Loaded {len(active_instruments)} active instruments:")
    for inst in active_instruments[:5]:
        print(f"    - {inst.commitment_type}: {inst.arn}")
    if len(active_instruments) > 5:
        print(f"    ... and {len(active_instruments) - 5} more")

    # Step 5: Incorporate flat line recommendations (optional enhancement)
    print("\n[5/5] Incorporating flat line recommendations...")
    print(f"  Found {flat_lines_df.height} flat line segments")
    if flat_lines_df.height > 0:
        print(f"  Flat lines summary:")
        for row in flat_lines_df.head(5).iter_rows(named=True):
            print(f"    - {row['region']} {row['instance_type']}: "
                  f"{row['flat_line_instances']} instances, "
                  f"{row['flat_line_pct']:.1f}% flat")

    print("\n" + "="*80)
    print(f"Dataset #5 built successfully: {ec2_usage.height:,} line items")
    print("="*80 + "\n")

    return ec2_usage, active_instruments


def optimize_ec2sp_by_region_family(
    dataset: pl.DataFrame,
    active_instruments: List[Instrument],
    region: str,
    instance_family: str,
    term_years: float = 1.0,
    payment_option: str = "No Upfront",
    min_utilization: float = 90.0,
) -> OptimizationResult:
    """
    Optimize EC2SP commitment for a specific region and instance family.

    Args:
        dataset: Dataset #5 with EC2 usage and forecasted usage
        active_instruments: List of active RI/SP instruments
        region: AWS region to optimize for
        instance_family: EC2 instance family to optimize for
        term_years: Term length (1.0 or 3.0)
        payment_option: Payment option
        min_utilization: Minimum utilization threshold

    Returns:
        OptimizationResult with optimal commitment
    """
    print(f"\n{'='*80}")
    print(f"Optimizing EC2SP for: {region} / {instance_family}")
    print(f"  Term: {term_years} year(s)")
    print(f"  Payment: {payment_option}")
    print(f"{'='*80}")

    # Filter dataset to specific region and family
    filtered = dataset.filter(
        (pl.col("product_region_code") == region) &
        (pl.col("instance_family") == instance_family)
    )

    print(f"\nFiltered to {filtered.height:,} line items for this combination")

    if filtered.height == 0:
        print("[WARNING] No usage found for this region/family combination. Skipping.")
        return None

    # Create EC2SP instrument template
    template = create_ec2sp_instrument_template(
        region=region,
        instance_family=instance_family,
        term_years=term_years,
        payment_option=payment_option,
    )

    # Run optimization
    # Use forecasted_usage_baseline for optimization (with haircut)
    optimization_df = filtered.with_columns([
        pl.col("forecasted_usage_baseline").alias("usage_baseline"),
        pl.col("forecasted_cost_baseline").alias("cost_baseline"),
    ])

    result = optimize_commitment(
        usage_df=optimization_df,
        active_instruments=active_instruments,
        candidate_instrument_template=template,
        min_utilization=min_utilization,
    )

    return result


def run_phase1_ec2sp_optimization(
    cur_df: pl.DataFrame,
    active_commitments_df: pl.DataFrame,
    flat_lines_df: pl.DataFrame,
    haircut_factor: float = 0.70,
    min_utilization: float = 90.0,
    term_years: float = 1.0,
    payment_option: str = "No Upfront",
) -> Tuple[List[Instrument], OptimizationResult]:
    """
    Run complete Phase 1 EC2SP optimization.

    Args:
        cur_df: Full CUR DataFrame with rates
        active_commitments_df: Active RI/SP commitments
        flat_lines_df: Flat line analysis results
        haircut_factor: Haircut for forecasted usage (default 0.70)
        min_utilization: Minimum utilization threshold (default 90%)
        term_years: Term length (default 1.0)
        payment_option: Payment option (default "No Upfront")

    Returns:
        Tuple of (new EC2SP instruments list, optimization result)
    """
    print("\n" + "#"*80)
    print("# PHASE 1: EC2 SAVINGS PLAN (EC2SP) OPTIMIZATION")
    print("#"*80 + "\n")

    # Build dataset #5
    dataset, active_instruments = build_dataset_5(
        cur_df,
        active_commitments_df,
        flat_lines_df,
        haircut_factor,
    )

    # Get unique region/family combinations
    combinations = (
        dataset
        .select(["product_region_code", "instance_family"])
        .unique()
        .sort(["product_region_code", "instance_family"])
    )

    print(f"\nFound {combinations.height} unique region/family combinations to optimize")
    print(f"Combinations preview:")
    for row in combinations.head(10).iter_rows(named=True):
        print(f"  - {row['product_region_code']} / {row['instance_family']}")

    # For now, optimize the top combination by usage volume
    # (In production, you might optimize all combinations or let user choose)
    top_combination = (
        dataset
        .group_by(["product_region_code", "instance_family"])
        .agg([
            pl.col("cost_baseline").sum().alias("total_cost"),
            pl.col("usage_baseline").sum().alias("total_usage"),
        ])
        .sort("total_cost", descending=True)
        .head(1)
    )

    if top_combination.height == 0:
        print("\n[ERROR] No valid combinations found for optimization")
        return [], None

    top_region = top_combination["product_region_code"][0]
    top_family = top_combination["instance_family"][0]
    top_cost = top_combination["total_cost"][0]

    print(f"\n{'='*80}")
    print(f"Optimizing top combination by cost:")
    print(f"  Region: {top_region}")
    print(f"  Family: {top_family}")
    print(f"  Total baseline cost: ${top_cost:,.2f}")
    print(f"{'='*80}")

    # Run optimization for top combination
    result = optimize_ec2sp_by_region_family(
        dataset=dataset,
        active_instruments=active_instruments,
        region=top_region,
        instance_family=top_family,
        term_years=term_years,
        payment_option=payment_option,
        min_utilization=min_utilization,
    )

    if result and result.optimal_commitment > 0:
        # Create the new EC2SP instrument
        new_ec2sp = create_ec2sp_instrument_template(
            region=top_region,
            instance_family=top_family,
            term_years=term_years,
            payment_option=payment_option,
        )
        new_ec2sp.hourly_commitment = result.optimal_commitment

        print("\n" + "#"*80)
        print("# PHASE 1 COMPLETE")
        print(f"# New EC2SP Recommendation:")
        print(f"#   Region: {top_region}")
        print(f"#   Instance Family: {top_family}")
        print(f"#   Commitment: ${result.optimal_commitment:.2f}/hr")
        print(f"#   Annual Savings: ${result.total_savings * 8760:.2f}")
        print(f"#   Utilization: {result.utilization:.2f}%")
        print("#"*80 + "\n")

        return [new_ec2sp], result
    else:
        print("\n" + "#"*80)
        print("# PHASE 1 COMPLETE")
        print("# No optimal EC2SP commitment found")
        print("#"*80 + "\n")
        return [], None
