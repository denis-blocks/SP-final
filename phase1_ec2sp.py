"""
Phase 1: EC2 Savings Plan (EC2SP) optimization.

This module implements the EC2SP optimization process:
1. Filter to EC2-only usage
2. Apply haircut to forecasted usage
3. Build dataset #5
4. Optimize commitment level
5. Return new EC2SP instrument
"""

from typing import List, Tuple, Dict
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
    usage_patterns = (
        pl.col("line_item_usage_type").str.contains("BoxUsage:")
        | pl.col("line_item_usage_type").str.contains("RunInstances:")
        | pl.col("line_item_usage_type").str.contains("InstanceUsage:")
        | pl.col("line_item_usage_type").str.contains("DedicatedUsage")
        | pl.col("line_item_usage_type").str.contains("Hours:")
    )

    return usage_df.filter(
        (pl.col("line_item_product_code") == "AmazonEC2") & usage_patterns
    )


def build_dataset_5(
    cur_df: pl.DataFrame,
    active_commitments_df: pl.DataFrame,
    flat_lines_df: pl.DataFrame,
    haircut_factor: float = 0.70,
) -> Tuple[pl.DataFrame, List[Instrument], pl.DataFrame]:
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
        Tuple of (dataset DataFrame, list of active Instrument objects, flat_lines_df)
    """
    print("\n" + "="*80)
    print("Building Dataset #5 for EC2SP Optimization")
    print("="*80)

    # Step 1: Filter to EC2-only usage
    print("\n[1/5] Filtering to EC2-only usage...")
    ec2_usage = filter_ec2_usage(cur_df)
    print(f"  Filtered to {ec2_usage.height:,} EC2 usage line items")


    # Step 3: Apply haircut to forecasted usage
    print(f"\n[2/4] Applying haircut factor: {haircut_factor} (keeping {haircut_factor*100}% of usage)...")
    ec2_usage = apply_haircut(ec2_usage, haircut_factor)
    original_cost = ec2_usage["cost_baseline"].sum()
    forecasted_cost = ec2_usage["forecasted_cost_baseline"].sum()
    print(f"  Original baseline cost: ${original_cost:,.2f}")
    print(f"  Forecasted cost (after haircut): ${forecasted_cost:,.2f}")
    # print(f"  Reduction: ${original_cost - forecasted_cost:,.2f} ({(1-haircut_factor)*100:.0f}%)")

    # Step 4: Create Instrument objects from active commitments
    print("\n[3/4] Loading active RI/SP commitments...")
    active_instruments = create_instruments_from_df(active_commitments_df)
    print(f"  Loaded {len(active_instruments)} active instruments:")
    for inst in active_instruments[:5]:
        print(f"    - {inst.commitment_type}: {inst.arn}")
    if len(active_instruments) > 5:
        print(f"    ... and {len(active_instruments) - 5} more")

    # Step 5: Get flat line recommendations (keep at instance-type level)
    print(f"\n[4/4] Get flat line instances...")
    print(f"  Found {flat_lines_df.height} flat line segments")
    if flat_lines_df.height > 0:
        print(f"  Flat lines summary (instance-type level):")
        for row in flat_lines_df.iter_rows(named=True):
            print(f"    - {row['region']} {row['instance_type']}: "
                  f"{row['flat_line_instances']} instances, "
                  f"{row['flat_line_pct']:.1f}% flat")

    print("\n" + "="*80)
    print(f"Dataset #5 built successfully: {ec2_usage.height:,} line items")
    print("="*80 + "\n")

    return ec2_usage, active_instruments, flat_lines_df


def optimize_ec2sp_by_region_family(
    dataset: pl.DataFrame,
    active_instruments: List[Instrument],
    region: str,
    instance_family: str,
    instance_type: str,
    term_years: float = 1.0,
    payment_option: str = "No Upfront",
    min_utilization: float = 90.0,
) -> OptimizationResult:
    """
    Optimize EC2SP commitment for a specific region and instance type.

    Args:
        dataset: Dataset #5 with EC2 usage and forecasted usage
        active_instruments: List of active RI/SP instruments
        region: AWS region to optimize for
        instance_family: EC2 instance family for EC2SP creation
        instance_type: Specific EC2 instance type to filter for
        term_years: Term length (1.0 or 3.0)
        payment_option: Payment option
        min_utilization: Minimum utilization threshold

    Returns:
        OptimizationResult with optimal commitment
    """
    print(f"\n{'='*80}")
    print(f"Optimizing EC2SP for: {region} / {instance_type} (Family: {instance_family})")
    print(f"  Term: {term_years} year(s)")
    print(f"  Payment: {payment_option}")
    print(f"{'='*80}")

    # Filter dataset to specific region and instance type
    filtered = dataset.filter(
        (pl.col("product_region_code") == region) &
        (pl.col("product_instance_type") == instance_type)
    )

    print(f"\nFiltered to {filtered.height:,} line items for {instance_type}")

    if filtered.height == 0:
        print(f"[WARNING] No usage found for {region} / {instance_type}. Skipping.")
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
) -> Tuple[List[Instrument], Dict[str, OptimizationResult]]:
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
        Tuple of (new EC2SP instruments list, dict mapping ARN to OptimizationResult)
    """
    print("\n" + "#"*80)
    print("# PHASE 1: EC2 SAVINGS PLAN (EC2SP) OPTIMIZATION")
    print("#"*80 + "\n")

    # Build dataset #5
    dataset, active_instruments, flat_lines_df = build_dataset_5(
        cur_df,
        active_commitments_df,
        flat_lines_df,
        haircut_factor,
    )

    # Check if we have any flat lines to optimize
    if flat_lines_df.height == 0:
        print("\n[WARNING] No flat line usage found. No EC2SP recommendations will be generated.")
        return [], {}

    print(f"\nProcessing {flat_lines_df.height} flat line findings...")

    # Optimize each flat line finding separately
    all_new_instruments = []
    results_by_arn = {}  # Map ARN -> OptimizationResult

    print(f"\n{'='*80}")
    print(f"Optimizing each flat line finding separately")
    print(f"{'='*80}\n")

    for flat_line_row in flat_lines_df.iter_rows(named=True):
        region = flat_line_row['region']
        instance_type = flat_line_row['instance_type']
        flat_instances = flat_line_row['flat_line_instances']
        flat_pct = flat_line_row['flat_line_pct']

        # Extract instance family from instance type (e.g., "t3.micro" -> "t3")
        instance_family = instance_type.split('.')[0] if '.' in instance_type else instance_type

        print(f"\n{'='*80}")
        print(f"Processing flat line: {region} / {instance_type}")
        print(f"  Flat line: {flat_instances} instances%")
        print(f"  Instance family: {instance_family}")
        print(f"{'='*80}")

        # Run optimization for this specific instance type
        result = optimize_ec2sp_by_region_family(
            dataset=dataset,
            active_instruments=active_instruments,
            region=region,
            instance_family=instance_family,
            instance_type=instance_type,
            term_years=term_years,
            payment_option=payment_option,
            min_utilization=min_utilization,
        )

        if result and result.optimal_commitment > 0:
            # Create the new EC2SP instrument 
            new_ec2sp = create_ec2sp_instrument_template(
                region=region,
                instance_family=instance_family,
                term_years=term_years,
                payment_option=payment_option,
            )
            new_ec2sp.hourly_commitment = result.optimal_commitment

            # Make ARN unique by including the instance type that triggered it
            # This prevents ARN collisions when multiple instance types in the same family have flat lines
            payment_str = payment_option.replace(' ', '_').lower()
            new_ec2sp.arn = f"new_ec2sp:{region}:{instance_family}:{instance_type}:{term_years}yr:{payment_str}"

            # Store metadata about which instance type triggered this
            new_ec2sp.metadata = {
                'triggered_by_instance_type': instance_type,
                'flat_line_instances': flat_instances,
                'flat_line_pct': flat_pct,
            }

            all_new_instruments.append(new_ec2sp)
            results_by_arn[new_ec2sp.arn] = result

            print(f"\n[SUCCESS] EC2SP Recommendation:")
            print(f"  ARN: {new_ec2sp.arn}")
            print(f"  Region: {region}")
            print(f"  Instance Family: {instance_family}")
            print(f"  Triggered by: {instance_type}")
            print(f"  Commitment: ${result.optimal_commitment:.2f}/hr")
            print(f"  Annualized Savings: ${result.total_savings:,.2f}")
            print(f"  Utilization: {result.utilization:.2f}%")
        else:
            print(f"\n[NO RECOMMENDATION] No valid commitment found for {region} / {instance_type}")

    print("\n" + "#"*80)
    print("# PHASE 1 COMPLETE")
    if all_new_instruments:
        print(f"# Total EC2SP Recommendations: {len(all_new_instruments)}")
        for inst in all_new_instruments:
            triggered_by = inst.metadata.get('triggered_by_instance_type', 'unknown') if hasattr(inst, 'metadata') else 'unknown'
            print(f"#   - {inst.region} / {inst.instance_family} (triggered by {triggered_by}): ${inst.hourly_commitment:.2f}/hr")
    else:
        print("# No optimal EC2SP commitments found")
    print("#"*80 + "\n")

    return all_new_instruments, results_by_arn
