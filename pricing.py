import polars as pl
from pathlib import Path
import httpx


class Pricing:
    
    def __init__(self, data_dir: str = "data"):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
    
    def get_pricing(self, service_code: str, region: str) -> Path:
        """Download pricing CSV for any service."""
        out_path = self.data_dir / f"{service_code}_{region}.csv"
        
        if out_path.exists():
            return out_path
        
        url = f"https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/{service_code}/current/region_index.json"
        region_index = httpx.get(url).json()
        
        suffix = next(
            (values["currentVersionUrl"].replace(".json", ".csv")
             for r, values in region_index["regions"].items()
             if values["regionCode"] == region),
            None
        )
        
        if not suffix:
            raise ValueError(f"Region {region} not found for {service_code}")
        
        url = f"https://pricing.us-east-1.amazonaws.com{suffix}"
        out_path.write_bytes(httpx.get(url).content)
        
        return out_path
    
    def get_savings_plans_pricing(self, region: str) -> Path:
        """Download Savings Plans pricing CSV."""
        out_path = self.data_dir / f"sp_{region}.csv"
        
        if out_path.exists():
            return out_path
        
        url = "https://pricing.us-east-1.amazonaws.com/savingsPlan/v1.0/aws/AWSComputeSavingsPlan/current/region_index.json"
        region_index = httpx.get(url).json()
        
        suffix = next(
            (r["versionUrl"].replace(".json", ".csv") 
             for r in region_index["regions"] 
             if r["regionCode"] == region),
            None
        )
        
        if not suffix:
            raise ValueError(f"Region {region} not found")
        
        url = f"https://pricing.us-east-1.amazonaws.com{suffix}"
        out_path.write_bytes(httpx.get(url).content)
        
        return out_path

    def add_composite_key_pricing(self, df: pl.LazyFrame) -> pl.LazyFrame:
        """Add composite key to pricing data (OD/RI)."""
        return df.with_columns([
            pl.concat_str([
                pl.col("Region Code").fill_null(""),
                pl.col("serviceCode").fill_null(""),
                pl.col("operation").fill_null(""),
                pl.col("usageType").fill_null(""),
            ], separator="|").alias("composite_key")
        ])

    def add_composite_key_sp(self, df: pl.LazyFrame) -> pl.LazyFrame:
        """Add composite key to Savings Plans pricing data."""
        return df.with_columns([
            pl.concat_str([
                pl.col("DiscountedRegionCode").fill_null(""),
                pl.col("DiscountedServiceCode").fill_null(""),
                pl.col("DiscountedOperation").fill_null(""),
                pl.col("DiscountedUsageType").fill_null(""),
            ], separator="|").alias("composite_key")
        ])

    def load_on_demand_pricing(self, unique_combos: pl.DataFrame) -> pl.DataFrame:
        """Load On-Demand pricing for all services in CUR."""
        cur_keys = set(unique_combos["composite_key"].to_list())
        
        # Get unique service+region combinations from CUR
        service_regions = (
            unique_combos
            .select(["product_servicecode", "product_region_code"])
            .unique()
        )
        
        lazy_frames = []
        for row in service_regions.iter_rows(named=True):
            service = row["product_servicecode"]
            region = row["product_region_code"]
            
            try:
                path = self.get_pricing(service, region)
                lf = (
                    pl.scan_csv(path, skip_rows=5, infer_schema_length=0)
                    .filter(pl.col("TermType") == "OnDemand")
                    .pipe(self.add_composite_key_pricing)
                    .filter(pl.col("composite_key").is_in(cur_keys))
                )
                lazy_frames.append(lf)
            except Exception as e:
                print(f"Warning: Could not load pricing for {service} in {region}: {e}")
                continue
        
        if not lazy_frames:
            return pl.DataFrame()
        
        return pl.concat(lazy_frames, how="diagonal").collect()

    def load_standard_ri_pricing(self, unique_combos: pl.DataFrame) -> pl.DataFrame:
        """Load Standard RI pricing (EC2 only)."""
        cur_keys = set(unique_combos["composite_key"].to_list())
        
        # Only EC2 has Reserved Instances
        service_regions = (
            unique_combos
            .filter(pl.col("product_servicecode") == "AmazonEC2")
            .select(["product_servicecode", "product_region_code"])
            .unique()
        )
        
        lazy_frames = []
        for row in service_regions.iter_rows(named=True):
            service = row["product_servicecode"]
            region = row["product_region_code"]
            
            try:
                path = self.get_pricing(service, region)
                lf = (
                    pl.scan_csv(path, skip_rows=5, infer_schema_length=0)
                    .filter(
                        (pl.col("TermType") == "Reserved") &
                        (pl.col("OfferingClass") == "standard")
                    )
                    .pipe(self.add_composite_key_pricing)
                    .filter(pl.col("composite_key").is_in(cur_keys))
                )
                lazy_frames.append(lf)
            except Exception as e:
                print(f"Warning: Could not load SRI for {service} in {region}: {e}")
                continue
        
        if not lazy_frames:
            return pl.DataFrame()
        
        return pl.concat(lazy_frames, how="diagonal").collect()

    def load_convertible_ri_pricing(self, unique_combos: pl.DataFrame) -> pl.DataFrame:
        """Load Convertible RI pricing (EC2 only)."""
        cur_keys = set(unique_combos["composite_key"].to_list())
        
        # Only EC2 has Reserved Instances
        service_regions = (
            unique_combos
            .filter(pl.col("product_servicecode") == "AmazonEC2")
            .select(["product_servicecode", "product_region_code"])
            .unique()
        )
        
        lazy_frames = []
        for row in service_regions.iter_rows(named=True):
            service = row["product_servicecode"]
            region = row["product_region_code"]
            
            try:
                path = self.get_pricing(service, region)
                lf = (
                    pl.scan_csv(path, skip_rows=5, infer_schema_length=0)
                    .filter(
                        (pl.col("TermType") == "Reserved") &
                        (pl.col("OfferingClass") == "convertible")
                    )
                    .pipe(self.add_composite_key_pricing)
                    .filter(pl.col("composite_key").is_in(cur_keys))
                )
                lazy_frames.append(lf)
            except Exception as e:
                print(f"Warning: Could not load CRI for {service} in {region}: {e}")
                continue
        
        if not lazy_frames:
            return pl.DataFrame()
        
        return pl.concat(lazy_frames, how="diagonal").collect()

    def load_compute_sp_pricing(self, unique_combos: pl.DataFrame) -> pl.DataFrame:
        """Load Compute Savings Plans pricing."""
        # Filter out null regions
        regions = (
            unique_combos
            .filter(pl.col("product_region_code").is_not_null())
            .select("product_region_code")
            .unique()
            .to_series()
            .to_list()
        )
        
        cur_keys = set(unique_combos["composite_key"].to_list())
        
        lazy_frames = []
        for region in regions:
            try:
                path = self.get_savings_plans_pricing(region)
                lf = (
                    pl.scan_csv(path, skip_rows=5, infer_schema_length=0)
                    .filter(pl.col("Product Family") == "ComputeSavingsPlans")
                    .pipe(self.add_composite_key_sp)
                    .filter(pl.col("composite_key").is_in(cur_keys))
                )
                lazy_frames.append(lf)
            except Exception as e:
                print(f"Warning: Could not load CSP for {region}: {e}")
                continue
        
        if not lazy_frames:
            return pl.DataFrame()
        
        return pl.concat(lazy_frames, how="diagonal").collect()

    def load_ec2_instance_sp_pricing(self, unique_combos: pl.DataFrame) -> pl.DataFrame:
        """Load EC2 Instance Savings Plans pricing."""
        regions = unique_combos["product_region_code"].unique().to_list()
        cur_keys = set(unique_combos["composite_key"].to_list())
        
        lazy_frames = []
        for region in regions:
            try:
                path = self.get_savings_plans_pricing(region)
                lf = (
                    pl.scan_csv(path, skip_rows=5, infer_schema_length=0)
                    .filter(pl.col("Product Family") == "EC2InstanceSavingsPlans")
                    .pipe(self.add_composite_key_sp)
                    .filter(pl.col("composite_key").is_in(cur_keys))
                )
                lazy_frames.append(lf)
            except Exception as e:
                print(f"Warning: Could not load EC2SP for {region}: {e}")
                continue
        
        if not lazy_frames:
            return pl.DataFrame()
        
        return pl.concat(lazy_frames, how="diagonal").collect()

    def load_all_pricing(self, unique_combos: pl.LazyFrame | pl.DataFrame) -> dict[str, pl.DataFrame]:
        """Load all pricing types filtered by unique combos."""
        if isinstance(unique_combos, pl.LazyFrame):
            unique_combos = unique_combos.collect()
        
        # Add composite key if not present (matching CUR logic)
        schema = unique_combos.columns
        if "composite_key" not in schema:
            unique_combos = unique_combos.with_columns([
                pl.when(
                    (pl.col("product_servicecode") == "AWSLambda") |
                    pl.col("line_item_usage_type").fill_null("").str.contains("(?i)Fargate")
                )
                .then(pl.lit(""))
                .otherwise(pl.col("line_item_operation").fill_null(""))
                .alias("_operation_key")
            ]).with_columns([
                pl.concat_str([
                    pl.col("product_region_code").fill_null(""),
                    pl.col("product_servicecode").fill_null(""),
                    pl.col("_operation_key"),
                    pl.col("line_item_usage_type").fill_null(""),
                ], separator="|").alias("composite_key")
            ]).drop("_operation_key")
        
        return {
            "od": self.load_on_demand_pricing(unique_combos),
            "sri": self.load_standard_ri_pricing(unique_combos),
            "cri": self.load_convertible_ri_pricing(unique_combos),
            "csp": self.load_compute_sp_pricing(unique_combos),
            "ec2sp": self.load_ec2_instance_sp_pricing(unique_combos),
        }