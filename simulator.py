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
        inst_type = row["commitment_type"]
        instance_type = row.get("instance_type")
        instance_family = None  # default

        # Standard RI → exact instance_type match, family NOT used
        if inst_type == "Standard RI":
            pass  # instance_type is used as-is, no family

        # Convertible RI → matches by family
        elif inst_type == "Convertible RI":
            if instance_type:
                instance_family = instance_type.split(".")[0]

        # EC2 Savings Plan → MUST have family, not full instance_type
        elif inst_type == "EC2 SP":
            if instance_type:
                instance_family = instance_type.split(".")[0]
            else:
                raise ValueError("EC2 SP requires instance_type to derive family")

            # EC2SP shouldn't use exact instance_type
            instance_type = None

        # Compute Savings Plan → matches ANY compute, no type/family
        elif inst_type == "Compute SP":
            instance_type = None
            instance_family = None

        instrument = Instrument(
            arn=row["arn"],
            commitment_type=inst_type,
            start_date=row["start_date"],
            end_date=row["end_date"],
            term_years=row["term_years"],
            payment_option=row["payment_option"],
            region=row.get("region"),
            instance_type=instance_type,
            instance_family=instance_family,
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
    product_region = str(line_item.get("product_region_code") or "").lower()
    inst_region = str(instrument.region or "").lower()

    li_instance = line_item.get("product_instance_type") or ""
    li_family = li_instance.split(".")[0].lower() if "." in li_instance else ""

    # --- Standard RI ---
    if instrument.commitment_type == "Standard RI":
        if inst_region and product_region != inst_region:
            return False, "region_mismatch"
        if instrument.instance_type and li_instance != instrument.instance_type:
            return False, "instance_type_mismatch"
        return True, "eligible"

    # --- Convertible RI ---
    elif instrument.commitment_type == "Convertible RI":
        if inst_region and product_region != inst_region:
            return False, "region_mismatch"
        if instrument.instance_family and li_family != instrument.instance_family:
            return False, "instance_family_mismatch"
        return True, "eligible"

    # --- EC2 Savings Plan ---
    elif instrument.commitment_type == "EC2 SP":
        if inst_region and product_region != inst_region:
            return False, "region_mismatch"
        if instrument.instance_family and li_family != instrument.instance_family:
            return False, "instance_family_mismatch"
        if line_item.get("line_item_product_code") != "AmazonEC2":
            return False, "not_ec2"
        return True, "eligible"

    # --- Compute Savings Plan ---
    elif instrument.commitment_type == "Compute SP":
        usage_type = line_item.get("line_item_usage_type") or ""
        if usage_type.startswith("Lambda"):
            return True, "eligible"
        if "Fargate" in usage_type:
            return True, "eligible"
        if line_item.get("line_item_product_code") == "AmazonEC2":
            return True, "eligible"
        return False, "not_compute"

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

    type_map = {
        "standardri": "sri",
        "convertibleri": "cri",
        "ec2sp": "ec2sp",
        "computesp": "csp",
    }

    prefix = type_map.get(commitment_type)
    if not prefix:
        raise KeyError(f"Unknown instrument type: {instrument.commitment_type}")

    if prefix in ["sri", "cri"]:
        rate_col = f"{prefix}_{term_str}_{payment_str}_hourly_rate"
    else:
        rate_col = f"{prefix}_{term_str}_{payment_str}_rate"

    if rate_col not in line_item:
        raise KeyError(f"Missing pricing column: {rate_col}")

    return line_item[rate_col]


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

    line_items = usage_df.to_dicts()

    # Initialize tracking columns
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

    on_demand_usage_qty_used = []
    on_demand_cost = []
    cost_final = []
    savings_vs_baseline_cost = []

    # 🔹 FIX: one instrument_state per HOUR, not per line
    instrument_state = {}
    for inst in instruments:
        if inst.is_ri():
            capacity = inst.instances_count or 0.0
        else:
            capacity = 0.0  # SP capacity will still be derived per line from commit/rate

        instrument_state[inst.arn] = {
            "capacity_remaining": capacity,
            "commit_remaining": inst.hourly_commitment or 0.0,
        }

    # Process each line item through the waterfall
    for line_item in line_items:
        usage_remaining = line_item["usage_baseline"]
        baseline_cost = line_item["cost_baseline"]
        accumulated_cost = 0.0

        for inst in instruments:
            arn = inst.arn
            rate = get_rate_for_instrument(line_item, inst)
            od_rate = line_item.get("od_hourly_rate", 0.0)
            discount_pct = ((od_rate - rate) / od_rate * 100) if od_rate > 0 else 0.0

            eligible, reason = check_eligibility(line_item, inst)

            if not eligible:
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

            # 🔹 use shared instrument_state (not reinitialized per line)
            commit_start = instrument_state[arn]["commit_remaining"]

            if inst.is_sp():
                capacity_start = commit_start / rate if rate > 0 else 0.0
            else:
                capacity_start = instrument_state[arn]["capacity_remaining"]

            usage_start = usage_remaining
            usage_used = min(usage_start, capacity_start)
            usage_remaining_after = usage_start - usage_used

            capacity_used = usage_used
            capacity_remaining_after = capacity_start - capacity_used

            commit_used = capacity_used * rate
            commit_remaining_after = commit_start - commit_used

            cost_effective = commit_used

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

            # 🔹 update shared state across this hour
            usage_remaining = usage_remaining_after
            instrument_state[arn]["capacity_remaining"] = capacity_remaining_after
            instrument_state[arn]["commit_remaining"] = commit_remaining_after
            accumulated_cost += cost_effective

        on_demand_usage = usage_remaining
        on_demand_rate = line_item.get("od_hourly_rate", 0.0)
        on_demand_cost_value = on_demand_usage * on_demand_rate

        on_demand_usage_qty_used.append(on_demand_usage)
        on_demand_cost.append(on_demand_cost_value)

        final_cost = accumulated_cost + on_demand_cost_value
        savings = baseline_cost - final_cost

        cost_final.append(final_cost)
        savings_vs_baseline_cost.append(savings)

    result_dict = {**arn_columns}
    result_dict["on_demand_usage_qty_used"] = on_demand_usage_qty_used
    result_dict["on_demand_cost"] = on_demand_cost
    result_dict["cost_final"] = cost_final
    result_dict["savings_vs_baseline_cost"] = savings_vs_baseline_cost

    result_df = pl.DataFrame(result_dict)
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
    sorted_instruments = sort_instruments(instruments)

    df = usage_df.with_columns(
        pl.col("line_item_usage_start_date").alias("billing_hour")
    )

    hour_blocks = []
    for hour in df["billing_hour"].unique().sort():
        block = df.filter(pl.col("billing_hour") == hour)
        hour_blocks.append(simulate_hour_block(block, sorted_instruments, hour))

    result_df = pl.concat(hour_blocks, how="vertical") if hour_blocks else df

    total_baseline_cost = result_df["cost_baseline"].sum()
    total_final_cost = result_df["cost_final"].sum()
    total_savings = result_df["savings_vs_baseline_cost"].sum()

    utilization = {}
    hours = df["billing_hour"].n_unique()

    for inst in sorted_instruments:
        arn = inst.arn
        used_col = f"{arn}_commit_usd_used"

        if used_col in result_df.columns:
            total_used = result_df[used_col].sum()
            total_commit = inst.hourly_commitment * hours
            util_pct = (total_used / total_commit * 100) if total_commit > 0 else 0.0
            utilization[arn] = util_pct

    newest_arn = sorted_instruments[-1].arn if sorted_instruments else None
    overall_utilization = utilization.get(newest_arn, 0.0)

    metrics = {
        "total_baseline_cost": total_baseline_cost,
        "total_final_cost": total_final_cost,
        "total_savings": total_savings,
        "savings_pct": (total_savings / total_baseline_cost * 100) if total_baseline_cost else 0.0,
        "utilization": overall_utilization,
        "instrument_utilization": utilization,
    }

    return result_df, metrics
