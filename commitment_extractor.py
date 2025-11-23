"""
RI/SP Commitment Extractor - simplified version.
"""

import polars as pl
from datetime import datetime


class CommitmentExtractor:
    """Extract RI/SP commitments with essential fields only."""
    
    def extract_all_commitments(self, cur_df: pl.DataFrame) -> pl.DataFrame:
        """
        Extract all commitments with columns:
        - commitment_type: Standard RI / Convertible RI / EC2 SP / Compute SP
        - start_date
        - end_date
        - term_years: 1.0 or 3.0
        - payment_option: No Upfront / Partial Upfront / All Upfront
        - region
        - instance_type: only for RI and EC2 SP
        - instances_count: only for RI
        - hourly_commitment: only for SP
        """
        if cur_df.is_empty():
            return self._empty_df()
        
        commitments = []
        
        # Extract RIs
        ri_df = cur_df.filter(
            pl.col("line_item_line_item_type").is_in(["DiscountedUsage", "RIFee"])
        )
        
        if not ri_df.is_empty() and "reservation_reservation_a_r_n" in ri_df.columns:
            for arn, group in ri_df.group_by("reservation_reservation_a_r_n", maintain_order=True):
                if arn is None or str(arn).strip() == "":
                    continue
                
                ri = self._extract_ri(arn, group)
                if ri:
                    commitments.append(ri)
        
        # Extract SPs
        sp_df = cur_df.filter(
            pl.col("line_item_line_item_type").is_in([
                "SavingsPlanCoveredUsage",
                "SavingsPlanUpfrontFee",
                "SavingsPlanRecurringFee"
            ])
        )
        
        if not sp_df.is_empty() and "savings_plan_savings_plan_a_r_n" in sp_df.columns:
            for arn, group in sp_df.group_by("savings_plan_savings_plan_a_r_n", maintain_order=True):
                if arn is None or str(arn).strip() == "":
                    continue
                
                sp = self._extract_sp(arn, group)
                if sp:
                    commitments.append(sp)
        
        if not commitments:
            return self._empty_df()
        
        return pl.DataFrame(commitments).unique(subset=["arn"], keep="first")
    
    def _extract_ri(self, arn, group) -> dict | None:
        """Extract RI details."""
        # Commitment type
        offering = self._get_first(group, "pricing_offering_class", "")
        if offering.lower() == "standard":
            commitment_type = "Standard RI"
        elif offering.lower() == "convertible":
            commitment_type = "Convertible RI"
        else:
            commitment_type = "Reserved Instance"
        
        # Dates and term
        start_date = self._get_first(group, "reservation_start_time")
        end_date = self._get_first(group, "reservation_end_time")
        term_years = self._compute_term_years(start_date, end_date)
        
        # Payment option
        payment_option = self._get_first(group, "pricing_purchase_option")
        
        # Region from ARN
        region = self._arn_region(arn)
        
        # Instance type from usage
        instance_type = None
        if "line_item_usage_type" in group.columns:
            for usage in group["line_item_usage_type"]:
                if usage and "HeavyUsage:" in str(usage):
                    instance_type = str(usage).split("HeavyUsage:")[1]
                    break
                elif usage and "BoxUsage:" in str(usage):
                    instance_type = str(usage).split("BoxUsage:")[1]
                    break
        
        # Number of instances from RIFee rows
        instances_count = 1
        ri_fee_rows = group.filter(pl.col("line_item_line_item_type") == "RIFee")
        if not ri_fee_rows.is_empty() and "reservation_number_of_reservations" in ri_fee_rows.columns:
            count_val = ri_fee_rows[0, "reservation_number_of_reservations"]
            if count_val is not None:
                try:
                    instances_count = int(float(count_val))
                except:
                    instances_count = 1
        
        return {
            "arn": arn,
            "commitment_type": commitment_type,
            "start_date": start_date,
            "end_date": end_date,
            "term_years": term_years,
            "payment_option": payment_option,
            "region": region,
            "instance_type": instance_type,
            "instances_count": instances_count,
            "hourly_commitment": None,
        }
    
    def _extract_sp(self, arn, group) -> dict | None:
        """Extract SP details."""
        # Commitment type
        offering = self._get_first(group, "savings_plan_offering_type")
        if offering == "EC2InstanceSavingsPlans":
            commitment_type = "EC2 SP"
            region = self._get_first(group, "product_region_code")
            # Get instance type from instance family
            instance_family = self._get_first(group, "savings_plan_instance_type_family")
            instance_type = instance_family  # For EC2 SP, we only have family
        elif offering == "ComputeSavingsPlans":
            commitment_type = "Compute SP"
            region = None  # Compute SPs are region-flexible
            instance_type = None
            instance_family = None
        else:
            commitment_type = offering
            region = self._get_first(group, "product_region_code")
            instance_type = None
            instance_family = None
        
        # Dates and term
        start_date = self._get_first(group, "savings_plan_start_time")
        end_date = self._get_first(group, "savings_plan_end_time")
        term_years = self._compute_term_years(start_date, end_date)
        
        # Payment option
        payment_option = self._get_first(group, "savings_plan_payment_option")
        
        # Hourly commitment calculation
        upfront_rows = group.filter(pl.col("line_item_line_item_type") == "SavingsPlanUpfrontFee")
        recurring_rows = group.filter(pl.col("line_item_line_item_type") == "SavingsPlanRecurringFee")
        
        upfront_payment = 0.0
        if not upfront_rows.is_empty() and "line_item_unblended_cost" in upfront_rows.columns:
            val = upfront_rows[0, "line_item_unblended_cost"]
            upfront_payment = float(val) if val is not None else 0.0
        
        recurring_rate = 0.0
        if not recurring_rows.is_empty() and "line_item_unblended_rate" in recurring_rows.columns:
            val = recurring_rows[0, "line_item_unblended_rate"]
            recurring_rate = float(val) if val is not None else 0.0
        
        # Total hourly commitment = upfront amortized + recurring hourly
        hours_in_term = term_years * 365 * 24 if term_years else 0
        upfront_hourly = upfront_payment / hours_in_term if hours_in_term > 0 else 0.0
        hourly_commitment = upfront_hourly + recurring_rate
        
        return {
            "arn": arn,
            "commitment_type": commitment_type,
            "start_date": start_date,
            "end_date": end_date,
            "term_years": term_years,
            "payment_option": payment_option,
            "region": region,
            "instance_type": instance_type,
            "instance_type_family": instance_family,
            "instances_count": None,
            "hourly_commitment": hourly_commitment,
        }
    
    def _get_first(self, df, col_name, default=None):
        """Safely get first value from column."""
        if col_name not in df.columns:
            return default
        val = df[0, col_name] if len(df) > 0 else default
        return val if val is not None else default
    
    def _compute_term_years(self, start_date, end_date) -> float | None:
        """Calculate term in years, round to 1.0 or 3.0."""
        if start_date is None or end_date is None:
            return None
        
        try:
            start_dt = datetime.fromisoformat(str(start_date).replace("Z", "+00:00"))
            end_dt = datetime.fromisoformat(str(end_date).replace("Z", "+00:00"))
            years = (end_dt - start_dt).days / 365.0
            
            # Round to nearest 1 or 3 years
            if years < 2:
                return 1.0
            else:
                return 3.0
        except:
            return None
    
    def _arn_region(self, arn: str) -> str | None:
        """Extract region from ARN."""
        if arn is None:
            return None
        parts = str(arn).split(":")
        return parts[3] if len(parts) > 3 else None
    
    def _empty_df(self) -> pl.DataFrame:
        """Empty DataFrame with correct schema."""
        return pl.DataFrame(schema={
            "arn": pl.Utf8,
            "commitment_type": pl.Utf8,
            "start_date": pl.Utf8,
            "end_date": pl.Utf8,
            "term_years": pl.Float64,
            "payment_option": pl.Utf8,
            "region": pl.Utf8,
            "instance_type": pl.Utf8,
            "instances_count": pl.Int64,
            "hourly_commitment": pl.Float64,
        })