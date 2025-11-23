"""
CUR (Cost and Usage Report) Processor using Polars.
"""

import polars as pl
from pathlib import Path


class CURProcessor:
    """Processes AWS CUR data using Polars lazy evaluation."""

    def __init__(self, columns_to_keep: list[str] = None):
        """
        Initialize processor.
        
        Args:
            columns_to_keep: List of columns to keep. If None, keeps all.
        """
        self.columns_to_keep = columns_to_keep

    def load_cur(self, parquet_file_path: str) -> pl.LazyFrame:
        """Load CUR as LazyFrame."""
        return pl.scan_parquet(parquet_file_path)

    def filter_compute_services(self, df: pl.LazyFrame) -> pl.LazyFrame:
        """Filter to relevant compute services."""
        return df.filter(
            # EC2
            (
                (pl.col("line_item_product_code") == "AmazonEC2") &
                pl.col("line_item_operation").fill_null("").str.contains("(?i)RunInstances") &
                pl.col("line_item_usage_type").fill_null("").str.contains("(?i)(BoxUsage|DedicatedUsage|ReservedHostUsage|HeavyUsage)")
            ) |
            # ECS/EKS Fargate
            (
                pl.col("line_item_product_code").is_in(["AmazonEKS", "AmazonECS"]) &
                pl.col("line_item_usage_type").fill_null("").str.contains("(?i)Fargate")
            ) |
            # Lambda
            (
                (pl.col("line_item_product_code") == "AWSLambda") &
                pl.col("line_item_usage_type").fill_null("").str.contains("(?i)(Lambda|Request)")
            ) |
            # Savings Plans
            (pl.col("line_item_product_code") == "ComputeSavingsPlans")
        )

    def filter_line_item_types(self, df: pl.LazyFrame) -> pl.LazyFrame:
        """Filter to relevant line item types."""
        return df.filter(
            pl.col("line_item_line_item_type").fill_null("").str.contains("(?i)Usage") |
            pl.col("line_item_line_item_type").is_in([
                "SavingsPlanCoveredUsage",
                "DiscountedUsage",
                "RIFee", # Need those below for extracting RI/SP fees
                "SavingsPlanUpfrontFee",
                "SavingsPlanRecurringFee"
            ])
        )

    def filter_used_columns(self, df: pl.LazyFrame) -> pl.LazyFrame:
        """Keep only needed columns."""
        if self.columns_to_keep is None:
            return df
        
        schema = df.collect_schema()
        existing_columns = [col for col in self.columns_to_keep if col in schema]
        
        if not existing_columns:
            return df
        
        return df.select(existing_columns)

    def add_baseline_columns(self, df: pl.LazyFrame) -> pl.LazyFrame:
        """Add baseline pricing metadata."""
        return (
            df
            .with_columns([
                pl.col("line_item_unblended_rate")
                    .str.strip_chars("'")
                    .cast(pl.Float64, strict=False)
                    .fill_null(0)
                    .alias("_unblended_rate"),
                pl.col("line_item_usage_amount")
                    .cast(pl.Float64, strict=False)
                    .fill_null(0)
                    .alias("_usage_amount"),
                pl.col("savings_plan_savings_plan_rate")
                    .cast(pl.Float64, strict=False)
                    .fill_null(0)
                    .alias("_sp_rate"),
                pl.col("reservation_amortized_upfront_fee_for_billing_period")
                    .cast(pl.Float64, strict=False)
                    .fill_null(0)
                    .alias("_ri_upfront"),
                pl.col("reservation_recurring_fee_for_usage")
                    .cast(pl.Float64, strict=False)
                    .fill_null(0)
                    .alias("_ri_recurring"),
            ])
            .with_columns([
                (pl.col("_ri_upfront") + pl.col("_ri_recurring")).alias("_ri_rate")
            ])
            .with_columns([
                pl.when(pl.col("line_item_line_item_type") == "DiscountedUsage")
                    .then(pl.col("_usage_amount"))
                .when(pl.col("line_item_line_item_type") == "SavingsPlanCoveredUsage")
                    .then(pl.col("_usage_amount"))
                .when(
                    pl.col("line_item_line_item_type").fill_null("").str.contains("(?i)usage") &
                    (pl.col("_unblended_rate") != 0)
                )
                    .then(pl.col("_usage_amount"))
                .when(
                    (pl.col("_unblended_rate") == 0) &
                    pl.col("line_item_line_item_description").fill_null("").str.to_lowercase().str.contains("free")
                )
                    .then(pl.col("_usage_amount"))
                .otherwise(None)
                .alias("usage_baseline"),
                
                pl.when(pl.col("line_item_line_item_type") == "DiscountedUsage")
                    .then(pl.col("_ri_rate"))
                .when(pl.col("line_item_line_item_type") == "SavingsPlanCoveredUsage")
                    .then(pl.col("_sp_rate"))
                .when(
                    pl.col("line_item_line_item_type").fill_null("").str.contains("(?i)usage") &
                    (pl.col("_unblended_rate") != 0)
                )
                    .then(pl.col("_unblended_rate"))
                .when(
                    (pl.col("_unblended_rate") == 0) &
                    pl.col("line_item_line_item_description").fill_null("").str.to_lowercase().str.contains("free")
                )
                    .then(pl.lit(0.0))
                .otherwise(None)
                .alias("rate_baseline"),
                
                pl.when(pl.col("line_item_line_item_type") == "DiscountedUsage")
                    .then(pl.lit("Reserved Instance"))
                .when(pl.col("line_item_line_item_type") == "SavingsPlanCoveredUsage")
                    .then(pl.lit("Savings Plan"))
                .when(
                    pl.col("line_item_line_item_type").fill_null("").str.contains("(?i)usage") &
                    (pl.col("_unblended_rate") != 0)
                )
                    .then(pl.lit("On Demand"))
                .when(
                    (pl.col("_unblended_rate") == 0) &
                    pl.col("line_item_line_item_description").fill_null("").str.to_lowercase().str.contains("free")
                )
                    .then(pl.lit("Free"))
                .otherwise(None)
                .alias("pricing_model"),
                
                pl.when(pl.col("line_item_line_item_type") == "DiscountedUsage")
                    .then(pl.col("reservation_reservation_a_r_n"))
                .when(pl.col("line_item_line_item_type") == "SavingsPlanCoveredUsage")
                    .then(pl.col("savings_plan_savings_plan_a_r_n"))
                .otherwise(None)
                .alias("ri_sp_arn"),
            ])
            .with_columns([
                (pl.col("usage_baseline") * pl.col("rate_baseline")).alias("cost_baseline")
            ])
            .drop(["_unblended_rate", "_usage_amount", "_sp_rate", "_ri_upfront", "_ri_recurring", "_ri_rate"])
        )

    def add_composite_key(self, df: pl.LazyFrame) -> pl.LazyFrame:
        """Add composite key for pricing matching."""
        return (
            df
            .with_columns([
                pl.when(
                    (pl.col("line_item_product_code") == "AWSLambda") |
                    pl.col("line_item_usage_type").fill_null("").str.contains("(?i)Fargate")
                )
                .then(pl.lit(""))
                .otherwise(pl.col("line_item_operation").fill_null(""))
                .alias("_operation_key")
            ])
            .with_columns([
                pl.concat_str([
                    pl.col("product_region_code").fill_null(""),
                    pl.col("line_item_product_code").fill_null(""),
                    pl.col("_operation_key"),
                    pl.col("line_item_usage_type").fill_null(""),
                ], separator="|").alias("composite_key")
            ])
            .drop("_operation_key")
        )

    def discover_cur_files(self, directory_path: str) -> list[str]:
        """Discover all CUR parquet files."""
        cur_dir = Path(directory_path)
        if not cur_dir.exists():
            return []
        return sorted([str(p) for p in cur_dir.glob("*.parquet") if p.is_file()])

    def process_single_file(self, file_path: str) -> pl.LazyFrame:
        """Process a single CUR file."""
        return (
            self.load_cur(file_path)
            .pipe(self.filter_compute_services)
            .pipe(self.filter_line_item_types)
            .pipe(self.filter_used_columns)
            .pipe(self.add_baseline_columns)
            .pipe(self.add_composite_key)
            .with_row_index("row_id")
        )

    def load_and_process_cur_files(self, file_paths: list[str]) -> pl.LazyFrame:
        """Load and process multiple CUR files. Returns LazyFrame."""
        if not file_paths:
            raise ValueError("No parquet files found")
        
        lazy_frames = [self.process_single_file(fp) for fp in file_paths]
        return pl.concat(lazy_frames, how="vertical_relaxed")

    def scan_unique_pricing_combos(self, df: pl.LazyFrame) -> pl.DataFrame:
        """Get unique pricing combinations from processed data."""
        return df.select([
            "product_region_code",
            "product_servicecode",
            "line_item_operation",
            "line_item_usage_type",
        ]).unique().collect()
    

    