import polars as pl


class FlatLineAnalyzer:
    """
    Detects the flat baseline EC2 usage (guaranteed minimum) per (region, instance_type).

    Flat line:
        highest N such that usage >= N for at least threshold_pct of hours.
    """

    def __init__(self, threshold_pct: float = 0.90):
        self.threshold_pct = threshold_pct

    def find_flat_lines(self, cur_df: pl.DataFrame) -> pl.DataFrame:
        # 1) Filter EC2
        ec2 = cur_df.filter(pl.col("line_item_product_code") == "AmazonEC2")
        if ec2.is_empty():
            return self._empty_result()

        # 2) Aggregate hourly usage per (region, instance_type, hour)
        #    Assumes `usage_baseline` is already normalized to "instances per hour".
        hourly = (
            ec2
            .group_by(
                [
                    "product_region_code",
                    "product_instance_type",
                    "line_item_usage_start_date",
                ]
            )
            .agg(
                pl.col("usage_baseline")
                .sum()
                .round(0)
                .cast(pl.Int64)
                .alias("instances")
            )
        )

        if hourly.is_empty():
            return self._empty_result()

        # 3) Build distribution: for each instances value, how many hours?
        dist = (
            hourly
            .group_by(["product_region_code", "product_instance_type", "instances"])
            .agg(
                hours = pl.len()
            )
        )

        # 4) Total hours per (region, instance_type)
        dist = dist.with_columns(
            total_hours = pl.col("hours").sum().over(
                ["product_region_code", "product_instance_type"]
            )
        )

        # 5) Sort by instances DESC and compute cumulative hours >= N
        dist = (
            dist
            .sort(
                ["product_region_code", "product_instance_type", "instances"],
                descending=[False, False, True],
            )
            .with_columns(
                hours_geq = pl.col("hours").cum_sum().over(
                    ["product_region_code", "product_instance_type"]
                )
            )
            .with_columns(
                coverage = pl.col("hours_geq") / pl.col("total_hours")
            )
        )

        # 6) Keep candidates where coverage >= threshold
        candidates = dist.filter(pl.col("coverage") >= self.threshold_pct)

        if candidates.is_empty():
            return self._empty_result()

        # 7) For each group, pick the max N with coverage >= threshold
        result = (
            candidates
            .group_by(["product_region_code", "product_instance_type"])
            .agg(
                flat_line_instances = pl.col("instances").max(),
                hours_at_flat_line = pl.col("hours_geq").max(),
                total_hours = pl.col("total_hours").max(),
            )
            .with_columns(
                flat_line_pct = (pl.col("hours_at_flat_line") / pl.col("total_hours")) * 100.0
            )
            .rename(
                {
                    "product_region_code": "region",
                    "product_instance_type": "instance_type",
                }
            )
            .select(
                [
                    "region",
                    "instance_type",
                    "flat_line_instances",
                    "hours_at_flat_line",
                    "total_hours",
                    "flat_line_pct",
                ]
            )
            .sort(["region", "instance_type"])
        )

        return result

    def _empty_result(self) -> pl.DataFrame:
        return pl.DataFrame(
            {
                "region": pl.Series([], dtype=pl.Utf8),
                "instance_type": pl.Series([], dtype=pl.Utf8),
                "flat_line_instances": pl.Series([], dtype=pl.Int64),
                "hours_at_flat_line": pl.Series([], dtype=pl.Int64),
                "total_hours": pl.Series([], dtype=pl.Int64),
                "flat_line_pct": pl.Series([], dtype=pl.Float64),
            }
        )
