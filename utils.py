"""
Utilities for adding pricing rates to CUR data.
"""

import polars as pl


def _add_pricing_rates_helper(
    df: pl.DataFrame,
    options: list[tuple[str, str, str]],
    lease_col: str,
    purchase_col: str,
    price_col: str,
    use_description_match: bool = False,
    unit_filter: str = None  # Add this for RI filtering
) -> pl.DataFrame:
    """Helper to extract pricing rates for different term/payment combinations."""
    if df.is_empty():
        return pl.DataFrame(schema={"composite_key": pl.Utf8, "rate_type": pl.Utf8, "rate_value": pl.Float64})
    
    frames = []
    for lease, purchase, col_name in options:
        # Build base filter
        if use_description_match:
            base_filter = (
                (pl.col(lease_col) == lease) &
                pl.col(purchase_col).str.contains(purchase)
            )
        else:
            base_filter = (
                (pl.col(lease_col) == lease) &
                (pl.col(purchase_col) == purchase)
            )
        
        # Add unit filter for RI (to get hourly rates only)
        if unit_filter:
            base_filter = base_filter & (pl.col("Unit") == unit_filter)
        
        subset = df.filter(base_filter).select([
            "composite_key",
            pl.lit(col_name).alias("rate_type"),
            pl.col(price_col).cast(pl.Float64).alias("rate_value")
        ])
        
        if not subset.is_empty():
            frames.append(subset)
    
    if not frames:
        return pl.DataFrame(schema={"composite_key": pl.Utf8, "rate_type": pl.Utf8, "rate_value": pl.Float64})
    
    return pl.concat(frames)


def add_rates_to_cur(
    cur_df: pl.DataFrame,
    od_df: pl.DataFrame,
    sri_df: pl.DataFrame,
    cri_df: pl.DataFrame,
    csp_df: pl.DataFrame,
    ec2sp_df: pl.DataFrame,
) -> pl.DataFrame:
    """Add rates without pivot - memory efficient."""
    result = cur_df
    
    # Add OD rate
    if not od_df.is_empty():
        od_rate = od_df.select([
            "composite_key",
            pl.col("PricePerUnit").cast(pl.Float64).alias("od_hourly_rate")
        ])
        result = result.join(od_rate, on="composite_key", how="left")
    
    # Add SRI rates
    if not sri_df.is_empty():
        for lease, payment in [("1yr", "No Upfront"), ("1yr", "Partial Upfront"), ("1yr", "All Upfront"),
                                ("3yr", "No Upfront"), ("3yr", "Partial Upfront"), ("3yr", "All Upfront")]:
            col_name = f"sri_{lease}_{payment.lower().replace(' ', '_')}_hourly_rate"
            rate = sri_df.filter(
                (pl.col("LeaseContractLength") == lease) &
                (pl.col("PurchaseOption") == payment) &
                (pl.col("Unit") == "Hrs")
            ).select([
                "composite_key",
                pl.col("PricePerUnit").cast(pl.Float64).alias(col_name)
            ])
            if not rate.is_empty():
                result = result.join(rate, on="composite_key", how="left")
    
    # Add CRI rates
    if not cri_df.is_empty():
        for lease, payment in [("1yr", "No Upfront"), ("1yr", "Partial Upfront"), ("1yr", "All Upfront"),
                                ("3yr", "No Upfront"), ("3yr", "Partial Upfront"), ("3yr", "All Upfront")]:
            col_name = f"cri_{lease}_{payment.lower().replace(' ', '_')}_hourly_rate"
            rate = cri_df.filter(
                (pl.col("LeaseContractLength") == lease) &
                (pl.col("PurchaseOption") == payment) &
                (pl.col("Unit") == "Hrs")
            ).select([
                "composite_key",
                pl.col("PricePerUnit").cast(pl.Float64).alias(col_name)
            ])
            if not rate.is_empty():
                result = result.join(rate, on="composite_key", how="left")
    
    # Add CSP rates
    if not csp_df.is_empty():
        for years, payment in [
            ("1", "No Upfront"), ("1", "Partial Upfront"), ("1", "All Upfront"),
            ("3", "No Upfront"), ("3", "Partial Upfront"), ("3", "All Upfront"),
        ]:
            col_name = f"csp_{years}yr_{payment.lower().replace(' ', '_')}_rate"

            rate = ec2sp_df.filter(
                (pl.col("LeaseContractLength") == years) &
                (pl.col("PurchaseOption") == payment) &
                (pl.col("Granularity") == "hourly")
            ).select([
                "composite_key",
                pl.col("DiscountedRate").cast(pl.Float64).alias(col_name)
            ])

            if not rate.is_empty():
                result = result.join(rate, on="composite_key", how="left")
    

    """
    "SKU", "RateCode", "Unit", "EffectiveDate", "DiscountedRate", "Currency", "DiscountedSKU", 
    "DiscountedServiceCode", "DiscountedUsageType", "DiscountedOperation", "PurchaseOption", "LeaseContractLength", 
    "LeaseContractLengthUnit", "ServiceCode", "UsageType", "Operation", "Description", "Instance Family", 
    "Location", "Location Type", "Granularity", "Product Family", "DiscountedRegionCode", "DiscountedInstanceType", 
    "composite_key"
    
    """
    # Add EC2SP rates
    # Add EC2SP rates
    # Add EC2SP rates
    if not ec2sp_df.is_empty():
        for years, payment in [
            ("1", "No Upfront"), ("1", "Partial Upfront"), ("1", "All Upfront"),
            ("3", "No Upfront"), ("3", "Partial Upfront"), ("3", "All Upfront"),
        ]:
            col_name = f"ec2sp_{years}yr_{payment.lower().replace(' ', '_')}_rate"

            rate = ec2sp_df.filter(
                (pl.col("LeaseContractLength") == years) &
                (pl.col("PurchaseOption") == payment) &
                (pl.col("Granularity") == "hourly")
            ).select([
                "composite_key",
                pl.col("DiscountedRate").cast(pl.Float64).alias(col_name)
            ])

            if not rate.is_empty():
                result = result.join(rate, on="composite_key", how="left")


    
    return result


def add_discount_availability(df: pl.DataFrame) -> pl.DataFrame:
    """
    Add discounted_rate_available column and filter to only rows with discounts.
    
    Returns only rows where at least one discount rate (SRI/CRI/CSP/EC2SP) is available.
    """
    # All discount rate columns
    discount_cols = [
        # SRI
        "sri_1yr_no_upfront_hourly_rate", "sri_1yr_partial_upfront_hourly_rate", "sri_1yr_all_upfront_hourly_rate",
        "sri_3yr_no_upfront_hourly_rate", "sri_3yr_partial_upfront_hourly_rate", "sri_3yr_all_upfront_hourly_rate",
        # CRI
        "cri_1yr_no_upfront_hourly_rate", "cri_1yr_partial_upfront_hourly_rate", "cri_1yr_all_upfront_hourly_rate",
        "cri_3yr_no_upfront_hourly_rate", "cri_3yr_partial_upfront_hourly_rate", "cri_3yr_all_upfront_hourly_rate",
        # CSP
        "csp_1yr_no_upfront_rate", "csp_1yr_partial_upfront_rate", "csp_1yr_all_upfront_rate",
        "csp_3yr_no_upfront_rate", "csp_3yr_partial_upfront_rate", "csp_3yr_all_upfront_rate",
        # EC2SP
        "ec2sp_1yr_no_upfront_rate", "ec2sp_1yr_partial_upfront_rate", "ec2sp_1yr_all_upfront_rate",
        "ec2sp_3yr_no_upfront_rate", "ec2sp_3yr_partial_upfront_rate", "ec2sp_3yr_all_upfront_rate",
    ]
    
    # Only check columns that exist in the dataframe
    existing_discount_cols = [col for col in discount_cols if col in df.columns]
    
    if not existing_discount_cols:
        # No discount columns exist, all False
        return df.with_columns(
            pl.lit(False).alias("discounted_rate_available")
        ).filter(pl.col("discounted_rate_available"))
    
    # Check if at least one discount column is not null
    result = df.with_columns(
        pl.any_horizontal([pl.col(col).is_not_null() for col in existing_discount_cols])
        .alias("discounted_rate_available")
    )
    
    # Filter to only rows with available discounts
    return result.filter(pl.col("discounted_rate_available"))