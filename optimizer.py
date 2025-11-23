"""
Optimizer for finding optimal RI/SP commitment levels.

This module implements the iterative search algorithm to find the optimal
commitment level that maximizes savings while maintaining utilization above threshold.
"""

from datetime import datetime
from typing import Dict, List, Tuple
import polars as pl
from simulator import Instrument, simulate_full_period


class OptimizationResult:
    """Container for optimization results."""

    def __init__(
        self,
        optimal_commitment: float,
        total_savings: float,
        total_cost: float,
        baseline_cost: float,
        utilization: float,
        iterations: int,
        result_df: pl.DataFrame,
        metrics: Dict[str, float],
    ):
        self.optimal_commitment = optimal_commitment
        self.total_savings = total_savings
        self.total_cost = total_cost
        self.baseline_cost = baseline_cost
        self.utilization = utilization
        self.iterations = iterations
        self.result_df = result_df
        self.metrics = metrics

    def __repr__(self):
        return (
            f"OptimizationResult(\n"
            f"  commitment=${self.optimal_commitment:.2f}/hr,\n"
            f"  savings=${self.total_savings:.2f},\n"
            f"  utilization={self.utilization:.2f}%,\n"
            f"  iterations={self.iterations}\n"
            f")"
        )


def optimize_commitment(
    usage_df: pl.DataFrame,
    active_instruments: List[Instrument],
    candidate_instrument_template: Instrument,
    min_utilization: float = 90.0,
    commitment_increment: float = 0.1,
    max_iterations: int = 10000,
) -> OptimizationResult:
    """
    Find the optimal commitment level for a new instrument.

    The optimizer starts at $0.10/hr and incrementally increases the commitment,
    running simulations at each level. It stops when:
    1. Savings stop improving (plateau), OR
    2. Utilization drops below the minimum threshold

    Args:
        usage_df: DataFrame with usage data (with haircut applied)
        active_instruments: List of existing active RI/SP instruments
        candidate_instrument_template: Template instrument to optimize (commitment will be updated)
        min_utilization: Minimum utilization threshold (default 90%)
        commitment_increment: Increment for commitment search (default $0.10/hr)
        max_iterations: Maximum iterations to prevent infinite loops

    Returns:
        OptimizationResult with optimal commitment and metrics
    """
    print(f"\n{'='*80}")
    print(f"Starting optimization for {candidate_instrument_template.commitment_type}")
    print(f"Min utilization threshold: {min_utilization}%")
    print(f"Commitment increment: ${commitment_increment}/hr")
    print(f"{'='*80}\n")

    # Initialize search
    current_commitment = commitment_increment  # Start at $0.10/hr
    best_commitment = 0.0
    best_savings = 0.0
    best_result_df = None
    best_metrics = None
    iteration = 0

    previous_savings = -float('inf')

    while iteration < max_iterations:
        iteration += 1

        # Create candidate instrument with current commitment
        candidate = Instrument(
            arn=candidate_instrument_template.arn,
            commitment_type=candidate_instrument_template.commitment_type,
            start_date=candidate_instrument_template.start_date,
            end_date=candidate_instrument_template.end_date,
            term_years=candidate_instrument_template.term_years,
            payment_option=candidate_instrument_template.payment_option,
            region=candidate_instrument_template.region,
            instance_type=candidate_instrument_template.instance_type,
            instance_family=candidate_instrument_template.instance_family,
            instances_count=candidate_instrument_template.instances_count,
            hourly_commitment=current_commitment,
        )

        # Build full instrument list: active + candidate
        all_instruments = active_instruments + [candidate]

        # Run simulation
        result_df, metrics = simulate_full_period(usage_df, all_instruments)

        current_savings = metrics["total_savings"]
        current_utilization = metrics["utilization"]

        print(f"Iteration {iteration}: "
              f"Commitment=${current_commitment:.2f}/hr, "
              f"Savings=${current_savings:.2f}, "
              f"Utilization={current_utilization:.2f}%")

        # Check stopping criteria

        # Criterion 1: Savings plateau (no improvement)
        if current_savings <= previous_savings:
            print(f"\n[STOP] Savings plateau detected:")
            print(f"  Current savings: ${current_savings:.2f}")
            print(f"  Previous savings: ${previous_savings:.2f}")
            print(f"  No improvement - stopping optimization.")
            break

        # Criterion 2: Utilization below threshold
        if current_utilization < min_utilization:
            print(f"\n[STOP] Utilization below threshold:")
            print(f"  Current utilization: {current_utilization:.2f}%")
            print(f"  Threshold: {min_utilization}%")
            print(f"  Stopping optimization.")
            break

        # Update best results
        best_commitment = current_commitment
        best_savings = current_savings
        best_result_df = result_df
        best_metrics = metrics
        previous_savings = current_savings

        # Increment commitment for next iteration
        current_commitment += commitment_increment

    # If we never found a valid result, return zero commitment
    if best_commitment == 0.0:
        print(f"\n[WARNING] No valid commitment found. Returning zero commitment.")
        baseline_cost = usage_df["cost_baseline"].sum() if "cost_baseline" in usage_df.columns else 0.0
        return OptimizationResult(
            optimal_commitment=0.0,
            total_savings=0.0,
            total_cost=baseline_cost,
            baseline_cost=baseline_cost,
            utilization=0.0,
            iterations=iteration,
            result_df=usage_df,
            metrics={"total_savings": 0.0, "total_cost": baseline_cost},
        )

    print(f"\n{'='*80}")
    print(f"Optimization complete!")
    print(f"  Optimal commitment: ${best_commitment:.2f}/hr")
    print(f"  Total savings: ${best_savings:.2f}")
    print(f"  Utilization: {best_metrics['utilization']:.2f}%")
    print(f"  Iterations: {iteration}")
    print(f"{'='*80}\n")

    return OptimizationResult(
        optimal_commitment=best_commitment,
        total_savings=best_savings,
        total_cost=best_metrics["total_final_cost"],
        baseline_cost=best_metrics["total_baseline_cost"],
        utilization=best_metrics["utilization"],
        iterations=iteration,
        result_df=best_result_df,
        metrics=best_metrics,
    )


def create_ec2sp_instrument_template(
    region: str,
    instance_family: str,
    term_years: float = 1.0,
    payment_option: str = "No Upfront",
) -> Instrument:
    """
    Create an EC2 SP instrument template for optimization.

    Args:
        region: AWS region (e.g., "us-east-1")
        instance_family: EC2 instance family (e.g., "m5")
        term_years: Term length in years (1.0 or 3.0)
        payment_option: Payment option ("No Upfront", "Partial Upfront", "All Upfront")

    Returns:
        Instrument template with hourly_commitment=0 (to be optimized)
    """
    # Generate a unique ARN for this new instrument
    arn = f"new_ec2sp:{region}:{instance_family}:{term_years}yr:{payment_option.replace(' ', '_').lower()}"

    start_date = datetime.now()
    end_date = datetime(start_date.year + int(term_years), start_date.month, start_date.day)

    return Instrument(
        arn=arn,
        commitment_type="EC2 SP",
        start_date=start_date,
        end_date=end_date,
        term_years=term_years,
        payment_option=payment_option,
        region=region,
        instance_family=instance_family,
        hourly_commitment=0.0,  # Will be optimized
    )


def create_csp_instrument_template(
    term_years: float = 1.0,
    payment_option: str = "No Upfront",
) -> Instrument:
    """
    Create a Compute SP instrument template for optimization.

    Args:
        term_years: Term length in years (1.0 or 3.0)
        payment_option: Payment option ("No Upfront", "Partial Upfront", "All Upfront")

    Returns:
        Instrument template with hourly_commitment=0 (to be optimized)
    """
    # Generate a unique ARN for this new instrument
    arn = f"new_csp:{term_years}yr:{payment_option.replace(' ', '_').lower()}"

    start_date = datetime.now()
    end_date = datetime(start_date.year + int(term_years), start_date.month, start_date.day)

    return Instrument(
        arn=arn,
        commitment_type="Compute SP",
        start_date=start_date,
        end_date=end_date,
        term_years=term_years,
        payment_option=payment_option,
        region=None,  # CSP is region-flexible
        hourly_commitment=0.0,  # Will be optimized
    )
