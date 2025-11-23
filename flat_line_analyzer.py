"""
Flat Line Usage Analyzer.

Identifies consistent baseline usage patterns for RI recommendations.
"""

import polars as pl


class FlatLineAnalyzer:
    """
    Find flat line usage patterns for EC2 instances.
    
    A "flat line" is the maximum baseline capacity that runs at least N% of hours.
    
    Example: If usage is [5,5,5,5,5,5,5,5,5,4] (9 hours ≥5, 1 hour at 4),
    then flat line = 5 instances at 90% → recommend 5 RIs for guaranteed coverage.
    """

    def __init__(self, threshold_pct: float = 0.90):
        """
        Initialize analyzer.
        
        Args:
            threshold_pct: Required percentage (default 0.90 = 90%)
        """
        self.threshold_pct = threshold_pct
        self.threshold_hours = int(threshold_pct * 365 * 24)  # 7884 hours
    
    def find_flat_lines(self, cur_df: pl.DataFrame) -> pl.DataFrame:
        """
        Find flat line usage for each EC2 instance type in each region.
        
        Returns DataFrame with:
        - region: AWS region
        - instance_type: EC2 instance type (e.g., t2.micro)
        - flat_line_instances: Baseline number of instances
        - hours_at_flat_line: Hours at or above this level
        - total_hours: Total hours observed
        - flat_line_pct: Percentage of hours at flat line
        """
        # Filter to EC2 On-Demand usage only
        ec2_df = cur_df.filter(
            (pl.col("line_item_product_code") == "AmazonEC2") &
            (pl.col("pricing_model") == "On Demand")
        )
        
        if ec2_df.is_empty():
            return self._empty_result()
        
        # Group by region, instance type, and hour
        hourly_usage = (
            ec2_df
            .group_by([
                "product_region_code",
                "product_instance_type",
                "line_item_usage_start_date"
            ])
            .agg([
                pl.col("usage_baseline").sum().alias("instances")
            ])
            .with_columns([
                pl.col("instances").round(0).cast(pl.Int64).alias("instances_rounded")
            ])
        )
        
        # Find flat lines for each region/instance type combination
        flat_lines = []
        
        for (region, instance_type), group in hourly_usage.group_by([
            "product_region_code", 
            "product_instance_type"
        ], maintain_order=True):
            
            if region is None or instance_type is None:
                continue
            
            flat_line = self._find_flat_line(group)
            
            if flat_line:
                flat_lines.append({
                    "region": region,
                    "instance_type": instance_type,
                    "flat_line_instances": flat_line["instances"],
                    "hours_at_flat_line": flat_line["hours"],
                    "total_hours": flat_line["total_hours"],
                    "flat_line_pct": flat_line["pct"],
                })
        
        if not flat_lines:
            return self._empty_result()
        
        return pl.DataFrame(flat_lines).sort(["region", "instance_type"])
    
    def _find_flat_line(self, group: pl.DataFrame) -> dict | None:
        """
        Find flat line for a single region/instance type.
        
        Algorithm:
        1. Start with min = 1
        2. Count hours where usage >= min (at least this many instances)
        3. If count >= 90% of hours, continue to min + 1
        4. Stop when condition fails
        5. Return highest min that met the condition
        
        This finds the maximum baseline that's guaranteed 90% of the time.
        """
        instances = group["instances_rounded"].to_list()
        total_hours = len(instances)
        
        # Need at least threshold hours of data
        if total_hours < self.threshold_hours:
            return None
        
        min_instances = 1
        last_valid_flat_line = None
        
        # Keep increasing until condition fails
        max_instances = max(instances) if instances else 0
        
        while min_instances <= max_instances:
            # Count hours where usage >= min_instances (AT LEAST this many)
            hours_equal = sum(1 for i in instances if i >= min_instances)
            
            if hours_equal >= self.threshold_hours:
                # This level meets threshold
                last_valid_flat_line = {
                    "instances": min_instances,
                    "hours": hours_equal,
                    "total_hours": total_hours,
                    "pct": hours_equal / total_hours,
                }
                min_instances += 1
            else:
                # Condition failed, stop
                break
        
        return last_valid_flat_line
    
    def _empty_result(self) -> pl.DataFrame:
        """Empty DataFrame with correct schema."""
        return pl.DataFrame(schema={
            "region": pl.Utf8,
            "instance_type": pl.Utf8,
            "flat_line_instances": pl.Int64,
            "hours_at_flat_line": pl.Int64,
            "total_hours": pl.Int64,
            "flat_line_pct": pl.Float64,
        })