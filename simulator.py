"""
Simulation engine for RI/SP waterfall calculation.

This module implements the hourly waterfall calculation that applies RI and SP
commitments to usage data, calculating the effective cost and savings.
"""

from datetime import datetime
from typing import Dict, List, Tuple
import polars as pl
import numpy as np


class Instrument:
    """Represents a commitment instrument (RI or SP)."""

    def __init__(
        self,
        arn: str,
        commitment_type: str,
        start_date: datetime,
        end_date: datetime,
        term_years: float,
        payment_option: str,
        region: str | None = None,
        instance_type: str | None = None,
        instance_family: str | None = None,
        instances_count: int | None = None,
        hourly_commitment: float | None = None,
    ):
        self.arn = arn
        self.commitment_type = commitment_type
        self.start_date = start_date
        self.end_date = end_date
        self.term_years = term_years
        self.payment_option = payment_option
        self.region = region
        self.instance_type = instance_type
        self.instance_family = instance_family
        self.instances_count = instances_count
        self.hourly_commitment = hourly_commitment

        # Determine sort priority based on commitment type
        type_priority = {
            "Standard RI": 1,
            "Convertible RI": 2,
            "EC2 SP": 3,
            "Compute SP": 4,
        }
        self.sort_priority = type_priority.get(commitment_type, 99)

    def is_ri(self) -> bool:
        """Check if this is a Reserved Instance."""
        return "RI" in self.commitment_type

    def is_sp(self) -> bool:
        """Check if this is a Savings Plan."""
        return "SP" in self.commitment_type

    def __repr__(self):
        return f"Instrument(arn={self.arn}, type={self.commitment_type}, commitment=${self.hourly_commitment})"


def create_instruments_from_df(commitments_df: pl.DataFrame) -> List[Instrument]:
    """
    Convert commitments DataFrame to Instrument objects.

    Args:
        commitments_df: DataFrame with commitment data

    Returns:
        List of Instrument objects
    """
    instruments = []

    for row in commitments_df.iter_rows(named=True):
        instrument = Instrument(
            arn=row["arn"],
            commitment_type=row["commitment_type"],
            start_date=row["start_date"],
            end_date=row["end_date"],
            term_years=row["term_years"],
            payment_option=row["payment_option"],
            region=row.get("region"),
            instance_type=row.get("instance_type"),
            instance_family=row.get("instance_type_family"),  # For EC2SP
            instances_count=row.get("instances_count"),
            hourly_commitment=row.get("hourly_commitment"),
        )
        instruments.append(instrument)

    return instruments


def sort_instruments(instruments: List[Instrument]) -> List[Instrument]:
    """
    Sort instruments by type priority (SRI > CRI > EC2SP > CSP) and then by start_date.

    Args:
        instruments: List of Instrument objects

    Returns:
        Sorted list of Instrument objects
    """
    return sorted(
        instruments,
        key=lambda inst: (inst.sort_priority, inst.start_date)
    )


def check_eligibility(
    line_item: Dict,
    instrument: Instrument,
) -> Tuple[bool, str]:
    """
    Check if a line item is eligible for a given instrument.

    Args:
        line_item: Dictionary representing a usage line item
        instrument: Instrument to check eligibility against

    Returns:
        Tuple of (is_eligible: bool, reason: str)
    """
    # Standard RI eligibility
    if instrument.commitment_type == "Standard RI":
        # Must match: region, instance type exactly
        if instrument.region and line_item.get("product_region_code") != instrument.region:
            return False, "region_mismatch"
        if instrument.instance_type and line_item.get("product_instance_type") != instrument.instance_type:
            return False, "instance_type_mismatch"
        return True, "eligible"

    # Convertible RI eligibility
    elif instrument.commitment_type == "Convertible RI":
        # Must match: region, instance family (more flexible than SRI)
        if instrument.region and line_item.get("product_region_code") != instrument.region:
            return False, "region_mismatch"
        # For CRI, we match on instance family
        line_item_instance = line_item.get("product_instance_type", "")
        if line_item_instance and instrument.instance_type:
            line_family = line_item_instance.split(".")[0] if "." in line_item_instance else ""
            inst_family = instrument.instance_type.split(".")[0] if "." in instrument.instance_type else ""
            if line_family != inst_family:
                return False, "instance_family_mismatch"
        return True, "eligible"

    # EC2 SP eligibility
    elif instrument.commitment_type == "EC2 SP":
        # Must match: region, instance family
        # EC2 SP is region-specific but family-flexible
        if instrument.region and line_item.get("product_region_code") != instrument.region:
            return False, "region_mismatch"
        if instrument.instance_family:
            line_item_instance = line_item.get("product_instance_type", "")
            line_family = line_item_instance.split(".")[0] if "." in line_item_instance else ""
            if line_family != instrument.instance_family:
                return False, "instance_family_mismatch"
        # EC2 SP only covers EC2
        if line_item.get("line_item_product_code") != "AmazonEC2":
            return False, "not_ec2"
        return True, "eligible"

    # Compute SP eligibility
    elif instrument.commitment_type == "Compute SP":
        # Matches: EC2, Fargate, Lambda (region-flexible, family-flexible)
        product_code = line_item.get("line_item_product_code")
        if product_code not in ["AmazonEC2", "AmazonECS", "AWSLambda"]:
            return False, "not_compute"
        return True, "eligible"

    return False, "unknown_instrument_type"


def get_rate_for_instrument(
    line_item: Dict,
    instrument: Instrument,
) -> float:
    """
    Get the discounted rate for a line item under a given instrument.

    Args:
        line_item: Dictionary representing a usage line item
        instrument: Instrument to get rate for

    Returns:
        Discounted rate ($/hour or $/unit)
    """
    # Build rate column name based on instrument type
    commitment_type = instrument.commitment_type.lower().replace(" ", "")
    term_str = f"{int(instrument.term_years)}yr"
    payment_str = instrument.payment_option.lower().replace(" ", "_")

    # Map commitment types to rate column prefixes
    type_map = {
        "standardri": "sri",
        "convertibleri": "cri",
        "ec2sp": "ec2sp",
        "computesp": "csp",
    }

    prefix = type_map.get(commitment_type)
    if not prefix:
        # Fallback to on-demand rate
        return line_item.get("od_hourly_rate", 0.0)

    # Construct rate column name
    rate_col = f"{prefix}_{term_str}_{payment_str}_"
    if "ri" in prefix:
        rate_col += "hourly_rate"
    else:
        rate_col += "rate"

    return line_item.get(rate_col, line_item.get("od_hourly_rate", 0.0))


def simulate_hour_block(
    usage_df: pl.DataFrame,
    instruments: List[Instrument],
    billing_hour: datetime,
) -> pl.DataFrame:
    """
    Simulate RI/SP waterfall for a single billing hour.

    Args:
        usage_df: DataFrame with usage line items for this hour
        instruments: Sorted list of active instruments
        billing_hour: The billing hour being processed

    Returns:
        DataFrame with waterfall results including all ARN columns
    """
    if usage_df.height == 0:
        return usage_df

    # Convert to list of dicts for easier row-by-row processing
    line_items = usage_df.to_dicts()

    # Initialize tracking columns for each instrument
    arn_columns = {}
    for inst in instruments:
        arn = inst.arn
        arn_columns[f"{arn}_rate"] = []
        arn_columns[f"{arn}_rate_discount_pct"] = []
        arn_columns[f"{arn}_usage_qty_start"] = []
        arn_columns[f"{arn}_usage_qty_used"] = []
        arn_columns[f"{arn}_usage_qty_remaining"] = []
        arn_columns[f"{arn}_capacity_qty_start"] = []
        arn_columns[f"{arn}_capacity_qty_used"] = []
        arn_columns[f"{arn}_capacity_qty_remaining"] = []
        arn_columns[f"{arn}_commit_usd_start"] = []
        arn_columns[f"{arn}_commit_usd_used"] = []
        arn_columns[f"{arn}_commit_usd_remaining"] = []
        arn_columns[f"{arn}_cost_effective"] = []

    # Global leftover columns
    on_demand_usage_qty_used = []
    on_demand_cost = []
    cost_final = []
    savings_vs_baseline_cost = []

    # Process each line item through the waterfall
    for line_item in line_items:
        usage_remaining = line_item["usage_baseline"]
        baseline_cost = line_item["cost_baseline"]
        accumulated_cost = 0.0

        # Initialize commitment remaining for this line item
        instrument_state = {}
        for inst in instruments:
            if inst.is_ri():
                # RI: capacity is based on instance count and normalization
                capacity = inst.instances_count or 0.0
            else:
                # SP: capacity derived from commitment / rate
                capacity = 0.0  # Will be calculated per line item

            instrument_state[inst.arn] = {
                "capacity_remaining": capacity,
                "commit_remaining": inst.hourly_commitment or 0.0,
            }

        # Apply each instrument in order
        for inst in instruments:
            arn = inst.arn
            rate = get_rate_for_instrument(line_item, inst)
            od_rate = line_item.get("od_hourly_rate", 0.0)
            discount_pct = ((od_rate - rate) / od_rate * 100) if od_rate > 0 else 0.0

            # Check eligibility
            eligible, reason = check_eligibility(line_item, inst)

            if not eligible:
                # Not eligible - fill with zeros
                arn_columns[f"{arn}_rate"].append(0.0)
                arn_columns[f"{arn}_rate_discount_pct"].append(0.0)
                arn_columns[f"{arn}_usage_qty_start"].append(0.0)
                arn_columns[f"{arn}_usage_qty_used"].append(0.0)
                arn_columns[f"{arn}_usage_qty_remaining"].append(0.0)
                arn_columns[f"{arn}_capacity_qty_start"].append(0.0)
                arn_columns[f"{arn}_capacity_qty_used"].append(0.0)
                arn_columns[f"{arn}_capacity_qty_remaining"].append(0.0)
                arn_columns[f"{arn}_commit_usd_start"].append(0.0)
                arn_columns[f"{arn}_commit_usd_used"].append(0.0)
                arn_columns[f"{arn}_commit_usd_remaining"].append(0.0)
                arn_columns[f"{arn}_cost_effective"].append(0.0)
                continue

            # Calculate capacity for this line item
            if inst.is_sp():
                # SP: capacity = commit / rate
                capacity_start = instrument_state[arn]["commit_remaining"] / rate if rate > 0 else 0.0
            else:
                # RI: capacity is fixed
                capacity_start = instrument_state[arn]["capacity_remaining"]

            commit_start = instrument_state[arn]["commit_remaining"]

            # Calculate usage
            usage_start = usage_remaining
            usage_used = min(usage_start, capacity_start)
            usage_remaining_after = usage_start - usage_used

            # Calculate capacity
            capacity_used = usage_used
            capacity_remaining_after = capacity_start - capacity_used

            # Calculate commitment USD
            commit_used = capacity_used * rate
            commit_remaining_after = commit_start - commit_used

            # Calculate cost
            cost_effective = commit_used

            # Record values
            arn_columns[f"{arn}_rate"].append(rate)
            arn_columns[f"{arn}_rate_discount_pct"].append(discount_pct)
            arn_columns[f"{arn}_usage_qty_start"].append(usage_start)
            arn_columns[f"{arn}_usage_qty_used"].append(usage_used)
            arn_columns[f"{arn}_usage_qty_remaining"].append(usage_remaining_after)
            arn_columns[f"{arn}_capacity_qty_start"].append(capacity_start)
            arn_columns[f"{arn}_capacity_qty_used"].append(capacity_used)
            arn_columns[f"{arn}_capacity_qty_remaining"].append(capacity_remaining_after)
            arn_columns[f"{arn}_commit_usd_start"].append(commit_start)
            arn_columns[f"{arn}_commit_usd_used"].append(commit_used)
            arn_columns[f"{arn}_commit_usd_remaining"].append(commit_remaining_after)
            arn_columns[f"{arn}_cost_effective"].append(cost_effective)

            # Update state for next instrument
            usage_remaining = usage_remaining_after
            instrument_state[arn]["capacity_remaining"] = capacity_remaining_after
            instrument_state[arn]["commit_remaining"] = commit_remaining_after
            accumulated_cost += cost_effective

        # On-demand section
        on_demand_usage = usage_remaining
        on_demand_rate = line_item.get("od_hourly_rate", 0.0)
        on_demand_cost_value = on_demand_usage * on_demand_rate

        on_demand_usage_qty_used.append(on_demand_usage)
        on_demand_cost.append(on_demand_cost_value)

        # Final cost and savings
        final_cost = accumulated_cost + on_demand_cost_value
        savings = baseline_cost - final_cost

        cost_final.append(final_cost)
        savings_vs_baseline_cost.append(savings)

    # Build result DataFrame
    result_dict = {**arn_columns}
    result_dict["on_demand_usage_qty_used"] = on_demand_usage_qty_used
    result_dict["on_demand_cost"] = on_demand_cost
    result_dict["cost_final"] = cost_final
    result_dict["savings_vs_baseline_cost"] = savings_vs_baseline_cost

    # Convert to Polars DataFrame
    result_df = pl.DataFrame(result_dict)

    # Combine with original usage_df
    final_df = pl.concat([usage_df, result_df], how="horizontal")

    return final_df


def simulate_full_period(
    usage_df: pl.DataFrame,
    instruments: List[Instrument],
) -> Tuple[pl.DataFrame, Dict[str, float]]:
    """
    Simulate RI/SP waterfall for the entire usage period.

    Args:
        usage_df: DataFrame with all usage line items
        instruments: List of active instruments

    Returns:
        Tuple of:
        - DataFrame with simulation results
        - Dictionary of aggregate metrics (total_savings, total_cost, utilization, etc.)
    """
    # Sort instruments
    sorted_instruments = sort_instruments(instruments)

    # Group by billing hour
    usage_df = usage_df.with_columns(
        pl.col("line_item_usage_start_date").alias("billing_hour")
    )

    # Process each hour block
    hour_blocks = []
    for billing_hour in usage_df["billing_hour"].unique().sort():
        hour_usage = usage_df.filter(pl.col("billing_hour") == billing_hour)
        hour_result = simulate_hour_block(hour_usage, sorted_instruments, billing_hour)
        hour_blocks.append(hour_result)

    # Combine all hours
    if hour_blocks:
        result_df = pl.concat(hour_blocks, how="vertical")
    else:
        result_df = usage_df

    # Calculate aggregate metrics
    total_baseline_cost = usage_df["cost_baseline"].sum()
    total_final_cost = result_df["cost_final"].sum() if "cost_final" in result_df.columns else 0.0
    total_savings = result_df["savings_vs_baseline_cost"].sum() if "savings_vs_baseline_cost" in result_df.columns else 0.0

    # Calculate utilization for each instrument
    utilization = {}
    for inst in sorted_instruments:
        arn = inst.arn
        commit_col = f"{arn}_commit_usd_start"
        used_col = f"{arn}_commit_usd_used"

        if commit_col in result_df.columns and used_col in result_df.columns:
            total_commit = result_df[commit_col].sum()
            total_used = result_df[used_col].sum()
            util_pct = (total_used / total_commit * 100) if total_commit > 0 else 0.0
            utilization[arn] = util_pct

    # Overall utilization (across all new instruments)
    # For optimization, we focus on the newest instrument (last in list)
    overall_utilization = 0.0
    if sorted_instruments:
        newest_arn = sorted_instruments[-1].arn
        overall_utilization = utilization.get(newest_arn, 0.0)

    metrics = {
        "total_baseline_cost": total_baseline_cost,
        "total_final_cost": total_final_cost,
        "total_savings": total_savings,
        "savings_pct": (total_savings / total_baseline_cost * 100) if total_baseline_cost > 0 else 0.0,
        "utilization": overall_utilization,
        "instrument_utilization": utilization,
    }

    return result_df, metrics
