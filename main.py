"""
Main orchestration for RI/SP optimization.

Runs Phase 1 (EC2SP optimization) and Phase 2 (CSP optimization).
"""

from cur_processor import CURProcessor
from pricing import Pricing
from utils import add_rates_to_cur, add_discount_availability
from commitment_extractor import CommitmentExtractor
from flat_line_analyzer import FlatLineAnalyzer
from phase1_ec2sp import run_phase1_ec2sp_optimization
from phase2_csp import run_phase2_csp_optimization
from constants import HAIRCUT_FACTOR, MIN_UTILIZATION_THRESHOLD
import polars as pl
import json


def main():
    """Main entry point for RI/SP optimization."""

    # print("\n" + "#"*80)
    # print("# AWS RI/SP OPTIMIZATION PIPELINE")
    # print("# Phase 1: EC2 Savings Plan (EC2SP) Optimization")
    # print("# Phase 2: Compute Savings Plan (CSP) Optimization")
    # print("#"*80 + "\n")

    # =========================================================================
    # DATA LOADING AND PREPROCESSING
    # =========================================================================

    # print("\n" + "="*80)
    # print("STEP 1: Loading and Processing CUR Data")
    # print("="*80 + "\n")

    processor = CURProcessor()
    files = processor.discover_cur_files("./data/appspotr")
    print(f"Discovered {len(files)} CUR files")

    lf = processor.load_and_process_cur_files(files)
    cur_df = lf.collect()
    print(f"Loaded {cur_df.height:,} line items")

    # =========================================================================
    # PRICING DATA
    # =========================================================================

    # print("\n" + "="*80)
    # print("STEP 2: Loading Pricing Data")
    # print("="*80 + "\n")

    unique_combos = processor.scan_unique_pricing_combos(lf)
    # print(f"Found {len(unique_combos)} unique pricing combinations")

    pricing = Pricing()
    all_pricing = pricing.load_all_pricing(unique_combos)
    # print(f"Loaded pricing data:")
    # print(f"  - On-Demand: {len(all_pricing['od'])} rates")
    # print(f"  - Standard RI: {len(all_pricing['sri'])} rates")
    # print(f"  - Convertible RI: {len(all_pricing['cri'])} rates")
    # print(f"  - Compute SP: {len(all_pricing['csp'])} rates")
    # print(f"  - EC2 SP: {len(all_pricing['ec2sp'])} rates")

    # =========================================================================
    # ADD RATES TO CUR
    # =========================================================================

    print("\n" + "="*80)
    print("STEP 3: Adding Rates to CUR Data")
    print("="*80 + "\n")

    cur_with_rates = add_rates_to_cur(
        cur_df,
        all_pricing["od"],
        all_pricing["sri"],
        all_pricing["cri"],
        all_pricing["csp"],
        all_pricing["ec2sp"]
    )
    print(f"Added discount rates to {cur_with_rates.height:,} line items")

    # Add discount availability flag
    cur_with_discounts = add_discount_availability(cur_with_rates)
    print(cur_with_discounts.columns)

    # print(cur_with_discounts.columns)

    # =========================================================================
    # EXTRACT ACTIVE COMMITMENTS
    # =========================================================================

    print("\n" + "="*80)
    print("STEP 4: Extracting Active RI/SP Commitments")
    print("="*80 + "\n")

    extractor = CommitmentExtractor()
    commitments = extractor.extract_all_commitments(cur_df)
    print(f"Extracted {commitments.height} active commitments:")

    if commitments.height > 0:
        commitment_summary = (
            commitments
            .group_by("commitment_type")
            .agg([
                pl.count().alias("count"),
            ])
        )
        for row in commitment_summary.iter_rows(named=True):
            print(f"  - {row['commitment_type']}: {row['count']}")
    else:
        print("  No active commitments found")

    # =========================================================================
    # FLAT LINE ANALYSIS
    # =========================================================================

    print("\n" + "="*80)
    print("STEP 5: Analyzing Flat Line Usage Patterns")
    print("="*80 + "\n")

    analyzer = FlatLineAnalyzer(threshold_pct=0.95)
    flat_lines = analyzer.find_flat_lines(cur_df)
    print(f"Found {flat_lines.height} flat line segments")

    if flat_lines.height > 0:
        print("\nTop flat lines by instance count:")
        top_flat_lines = flat_lines.sort("flat_line_instances", descending=True).head(5)
        for row in top_flat_lines.iter_rows(named=True):
            print(f"  - {row['region']} {row['instance_type']}: "
                  f"{row['flat_line_instances']} instances ")
                #   f"({row['flat_line_pct']:.1f}% flat)")

    # # =========================================================================
    # # PHASE 1: EC2SP OPTIMIZATION
    # # =========================================================================

    # print("\n\n")
    # new_ec2sp_instruments, phase1_result = run_phase1_ec2sp_optimization(
    #     cur_df=cur_with_discounts,
    #     active_commitments_df=commitments,
    #     flat_lines_df=flat_lines,
    #     haircut_factor=HAIRCUT_FACTOR,
    #     min_utilization=MIN_UTILIZATION_THRESHOLD,
    #     term_years=1.0,
    #     payment_option="No Upfront",
    # )

    # =========================================================================
    # PHASE 2: CSP OPTIMIZATION
    # =========================================================================

    # print("\n\n")
    # new_csp, consolidated_metrics = run_phase2_csp_optimization(
    #     cur_df=cur_with_discounts,
    #     active_commitments_df=commitments,
    #     new_ec2sp_instruments=new_ec2sp_instruments,
    #     haircut_factor=HAIRCUT_FACTOR,
    #     min_utilization=MIN_UTILIZATION_THRESHOLD,
    #     term_years=1.0,
    #     payment_option="No Upfront",
    # )

    # # =========================================================================
    # # FINAL SUMMARY
    # # =========================================================================

    # print("\n" + "#"*80)
    # print("# OPTIMIZATION COMPLETE - FINAL SUMMARY")
    # print("#"*80 + "\n")

    # print("="*80)
    # print("RECOMMENDATIONS")
    # print("="*80)

    # if new_ec2sp_instruments:
    #     print("\nPhase 1 - EC2 Savings Plans:")
    #     for inst in new_ec2sp_instruments:
    #         print(f"  ✓ {inst.region} / {inst.instance_family}")
    #         print(f"    Commitment: ${inst.hourly_commitment:.2f}/hr (${inst.hourly_commitment * 8760:,.2f}/year)")
    #         print(f"    Term: {inst.term_years} year(s), {inst.payment_option}")
    # else:
    #     print("\nPhase 1 - EC2 Savings Plans:")
    #     print("  ✗ No EC2SP recommendation")

#     if new_csp:
#         print("\nPhase 2 - Compute Savings Plan:")
#         print(f"  ✓ Compute SP (region-flexible)")
#         print(f"    Commitment: ${new_csp.hourly_commitment:.2f}/hr (${new_csp.hourly_commitment * 8760:,.2f}/year)")
#         print(f"    Term: {new_csp.term_years} year(s), {new_csp.payment_option}")
#     else:
#         print("\nPhase 2 - Compute Savings Plan:")
#         print("  ✗ No CSP recommendation")

#     print("\n" + "="*80)
#     print("FINANCIAL IMPACT")
#     print("="*80)

#     print(f"\nAnnual Metrics:")
#     print(f"  Baseline annual cost: ${consolidated_metrics['total_baseline_annual_cost']:,.2f}")
#     print(f"  Optimized annual cost: ${consolidated_metrics['total_annual_cost']:,.2f}")
#     print(f"  Total annual savings: ${consolidated_metrics['total_annual_savings']:,.2f}")

#     savings_pct = (
#         consolidated_metrics['total_annual_savings'] /
#         consolidated_metrics['total_baseline_annual_cost'] * 100
#         if consolidated_metrics['total_baseline_annual_cost'] > 0 else 0.0
#     )
#     print(f"  Savings percentage: {savings_pct:.2f}%")

#     print("\n" + "="*80)
#     print("BY INSTRUMENT TYPE")
#     print("="*80)

#     for inst_type, metrics in consolidated_metrics['by_instrument_type'].items():
#         print(f"\n{inst_type}:")
#         print(f"  Count: {metrics['count']}")
#         print(f"  Annual commitment: ${metrics['total_commitment']:,.2f}")
#         print(f"  Avg utilization: {metrics['avg_utilization']:.2f}%")
#         print(f"  Annual cost: ${metrics['annual_cost']:,.2f}")

#     print("\n" + "#"*80)
#     print("# PIPELINE COMPLETE")
#     print("#"*80 + "\n")

#     # Save results to JSON
#     output = {
#         "recommendations": {
#             "ec2sp": [
#                 {
#                     "region": inst.region,
#                     "instance_family": inst.instance_family,
#                     "commitment_hourly": inst.hourly_commitment,
#                     "commitment_annual": inst.hourly_commitment * 8760,
#                     "term_years": inst.term_years,
#                     "payment_option": inst.payment_option,
#                 }
#                 for inst in new_ec2sp_instruments
#             ] if new_ec2sp_instruments else [],
#             "csp": {
#                 "commitment_hourly": new_csp.hourly_commitment if new_csp else 0.0,
#                 "commitment_annual": new_csp.hourly_commitment * 8760 if new_csp else 0.0,
#                 "term_years": new_csp.term_years if new_csp else 0.0,
#                 "payment_option": new_csp.payment_option if new_csp else "",
#             } if new_csp else None,
#         },
#         "metrics": {
#             "baseline_annual_cost": consolidated_metrics['total_baseline_annual_cost'],
#             "optimized_annual_cost": consolidated_metrics['total_annual_cost'],
#             "total_annual_savings": consolidated_metrics['total_annual_savings'],
#             "savings_percentage": savings_pct,
#             "by_instrument_type": consolidated_metrics['by_instrument_type'],
#         }
#     }

#     with open("optimization_results.json", "w") as f:
#         json.dump(output, f, indent=2)

#     print("\nResults saved to: optimization_results.json\n")


if __name__ == "__main__":
    main()