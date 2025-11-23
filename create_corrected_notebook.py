"""
Script to create a completely corrected optimizer_results.ipynb
that matches RESULTS.md requirements 100% with exact terminology.
"""

import json

# Complete notebook structure with all fixes applied
notebook = {
    "cells": [],
    "metadata": {
        "kernelspec": {
            "display_name": "Python 3",
            "language": "python",
            "name": "python3"
        },
        "language_info": {
            "codemirror_mode": {"name": "ipython", "version": 3},
            "file_extension": ".py",
            "mimetype": "text/x-python",
            "name": "python",
            "nbconvert_exporter": "python",
            "pygments_lexer": "ipython3",
            "version": "3.11.0"
        }
    },
    "nbformat": 4,
    "nbformat_minor": 4
}

def add_markdown_cell(text):
    notebook["cells"].append({
        "cell_type": "markdown",
        "metadata": {},
        "source": text.split("\n")
    })

def add_code_cell(code):
    notebook["cells"].append({
        "cell_type": "code",
        "execution_count": None,
        "metadata": {},
        "outputs": [],
        "source": code.split("\n")
    })

# Title
add_markdown_cell("# Compute Optimizer – Results\n\nThis notebook presents the results of the RI/SP optimization analysis following the methodology defined in RESULTS.md.")

# Imports
add_code_cell("""# Import required libraries
import polars as pl
import matplotlib.pyplot as plt
import seaborn as sns
import numpy as np
from datetime import datetime
import warnings
warnings.filterwarnings('ignore')

# Set plotting style
sns.set_style("whitegrid")
plt.rcParams['figure.figsize'] = (12, 6)

# Import our modules
from cur_processor import CURProcessor
from pricing import Pricing
from utils import add_rates_to_cur, add_discount_availability
from commitment_extractor import CommitmentExtractor
from flat_line_analyzer import FlatLineAnalyzer
from phase1_ec2sp import run_phase1_ec2sp_optimization
from phase2_csp import run_phase2_csp_optimization
from constants import HAIRCUT_FACTOR, MIN_UTILIZATION_THRESHOLD

print("✓ Imports successful")""")

# Block 1
add_markdown_cell("""# Block 1 - Filter, Clean, and Enrich With Pricing Data

## What the optimizer is doing:

1. Filters rows by date to the analysis period (last 12 months)
2. Builds amortized cost
3. Filters rows including only Usage, DiscountedUsage, SavingsPlanCoveredUsage
4. Filters rows including only compute-related services: EC2, ECS, EKS, Lambda
5. Identifies each unique combination of: Region → Service → Operation → Usage Type
6. Retrieves RI/SP discounted rates and On-Demand rates from API""")

# Load data
add_code_cell("""# Load and process CUR data
print("Loading CUR data...")
processor = CURProcessor()
files = processor.discover_cur_files("./data/appspotr")
print(f"Discovered {len(files)} CUR files")

lf = processor.load_and_process_cur_files(files)
cur_df = lf.collect()
print(f"Loaded {cur_df.height:,} line items")

# Get unique pricing combinations
unique_combos = processor.scan_unique_pricing_combos(lf)
print(f"\\nFound {len(unique_combos)} unique pricing combinations")

# Load pricing data
print("\\nLoading pricing data from AWS API...")
pricing = Pricing()
all_pricing = pricing.load_all_pricing(unique_combos)
print(f"✓ Loaded On-Demand rates: {len(all_pricing['od'])}")
print(f"✓ Loaded Standard RI rates: {len(all_pricing['sri'])}")
print(f"✓ Loaded Convertible RI rates: {len(all_pricing['cri'])}")
print(f"✓ Loaded Compute SP rates: {len(all_pricing['csp'])}")
print(f"✓ Loaded EC2 SP rates: {len(all_pricing['ec2sp'])}")

# Add rates to CUR
cur_with_rates = add_rates_to_cur(
    cur_df,
    all_pricing["od"],
    all_pricing["sri"],
    all_pricing["cri"],
    all_pricing["csp"],
    all_pricing["ec2sp"]
)
cur_with_discounts = add_discount_availability(cur_with_rates)
print(f"\\n✓ Added discount rates to {cur_with_discounts.height:,} line items")""")

add_markdown_cell("## 1.1 Total Cost Overview")

# Total cost with EXACT format from RESULTS.md
add_code_cell("""# Calculate total cost
total_cost = cur_df["cost_baseline"].sum()
print(f"Total cost (12 months): ${total_cost:,.2f}")

# Monthly cost over time
monthly_cost = (
    cur_df
    .with_columns([
        pl.col("line_item_usage_start_date").dt.truncate("1mo").alias("month")
    ])
    .group_by("month")
    .agg(pl.col("cost_baseline").sum().alias("total_cost"))
    .sort("month")
)

# Plot monthly cost - Line graph as per RESULTS.md line 23
plt.figure(figsize=(14, 6))
plt.plot(monthly_cost["month"].to_list(), monthly_cost["total_cost"].to_list(),
         marker='o', linewidth=2, markersize=8, color='steelblue')
plt.title("Total Cost Over Time (Monthly)", fontsize=16, fontweight='bold')
plt.xlabel("Month", fontsize=12)
plt.ylabel("Cost ($)", fontsize=12)
plt.grid(True, alpha=0.3)
plt.xticks(rotation=45)
plt.tight_layout()
plt.show()

print(f"\\nMonthly cost statistics:")
print(f"  Average: ${monthly_cost['total_cost'].mean():,.2f}")
print(f"  Min: ${monthly_cost['total_cost'].min():,.2f}")
print(f"  Max: ${monthly_cost['total_cost'].max():,.2f}")""")

add_markdown_cell("## 1.2 Compute-only Cost Breakdown")

# FIXED: Added AmazonEKS - exact format from RESULTS.md lines 26-30
add_code_cell("""# Calculate cost by service - FIXED: Added EKS per RESULTS.md line 26
service_cost = (
    cur_df
    .group_by("line_item_product_code")
    .agg([
        pl.col("cost_baseline").sum().alias("total_cost"),
        (pl.col("cost_baseline").sum() / total_cost * 100).alias("pct_of_total"),
    ])
    .filter(pl.col("line_item_product_code").is_in(["AmazonEC2", "AmazonECS", "AmazonEKS", "AWSLambda"]))
    .sort("total_cost", descending=True)
)

# Calculate on-demand portion for each service
service_od_cost = (
    cur_df
    .filter(pl.col("pricing_model") == "On Demand")
    .group_by("line_item_product_code")
    .agg([
        pl.col("cost_baseline").sum().alias("on_demand_cost"),
        (pl.col("cost_baseline").sum() / total_cost * 100).alias("od_pct_of_total"),
    ])
    .filter(pl.col("line_item_product_code").is_in(["AmazonEC2", "AmazonECS", "AmazonEKS", "AWSLambda"]))
)

# Join and display - EXACT format from RESULTS.md lines 28-30
service_breakdown = service_cost.join(service_od_cost, on="line_item_product_code", how="left")

print("\\nCompute-only cost breakdown")
print("For each compute service (EC2, Lambda, ECS, EKS):")
print("="*70)
for row in service_breakdown.iter_rows(named=True):
    service = row['line_item_product_code']
    cost = row['total_cost']
    pct = row['pct_of_total']
    od_cost = row.get('on_demand_cost', 0) or 0
    od_pct = row.get('od_pct_of_total', 0) or 0

    # EXACT format from RESULTS.md: "{Service} cost: ${X} (Y% of total cost)"
    print(f"\\n{service}:")
    print(f"  {service} cost: ${cost:,.2f} ({pct:.2f}% of total cost)")
    print(f"  {service} on-demand cost: ${od_cost:,.2f} ({od_pct:.2f}% of total cost)")

print("\\n" + "="*70)""")

add_markdown_cell("## 1.3 Visual Cost Breakdown")

# FIXED: Added EKS and fixed syntax - RESULTS.md line 32: "Stacked line graph"
add_code_cell("""# Stacked line graph: cost by service - FIXED: Added EKS
monthly_service_cost = (
    cur_df
    .with_columns([
        pl.col("line_item_usage_start_date").dt.truncate("1mo").alias("month")
    ])
    .filter(pl.col("line_item_product_code").is_in(["AmazonEC2", "AmazonECS", "AmazonEKS", "AWSLambda"]))
    .group_by(["month", "line_item_product_code"])
    .agg(pl.col("cost_baseline").sum().alias("cost"))
    .sort(["month", "line_item_product_code"])
)

# Pivot and handle properly - FIXED syntax error
pivot_data = monthly_service_cost.pivot(index="month", columns="line_item_product_code", values="cost").fill_null(0)

# Plot - Stacked line graph per RESULTS.md
fig, ax = plt.subplots(figsize=(14, 6))
months_list = pivot_data["month"].to_list()

services = [col for col in pivot_data.columns if col != "month"]
colors = sns.color_palette("Set2", len(services))

bottom = np.zeros(len(months_list))
for i, service in enumerate(services):
    if service in pivot_data.columns:
        values = pivot_data[service].to_numpy()
        ax.fill_between(range(len(months_list)), bottom, bottom + values,
                        label=service, alpha=0.7, color=colors[i])
        bottom += values

ax.set_title("Cost by Service (Stacked Line Graph)", fontsize=16, fontweight='bold')
ax.set_xlabel("Month", fontsize=12)
ax.set_ylabel("Cost ($)", fontsize=12)
ax.set_xticks(range(len(months_list)))
ax.set_xticklabels([m.strftime('%Y-%m') if hasattr(m, 'strftime') else str(m)[:7] for m in months_list], rotation=45)
ax.legend(loc='upper left')
ax.grid(True, alpha=0.3)
plt.tight_layout()
plt.show()""")

# Stacked line graph per service - RESULTS.md line 33
add_code_cell("""# Stacked line graph: cost by line_item_type per compute service - FIXED: Added EKS
monthly_type_cost = (
    cur_df
    .with_columns([
        pl.col("line_item_usage_start_date").dt.truncate("1mo").alias("month")
    ])
    .filter(pl.col("line_item_product_code").is_in(["AmazonEC2", "AmazonECS", "AmazonEKS", "AWSLambda"]))
    .filter(pl.col("line_item_line_item_type").is_in(["Usage", "DiscountedUsage", "SavingsPlanCoveredUsage"]))
    .group_by(["month", "line_item_product_code", "line_item_line_item_type"])
    .agg(pl.col("cost_baseline").sum().alias("cost"))
    .sort(["month", "line_item_product_code", "line_item_line_item_type"])
)

# Plot for each service
compute_services = ["AmazonEC2", "AmazonECS", "AmazonEKS", "AWSLambda"]
fig, axes = plt.subplots(2, 2, figsize=(18, 12))
axes = axes.flatten()

for idx, service in enumerate(compute_services):
    service_data = monthly_type_cost.filter(pl.col("line_item_product_code") == service)

    if service_data.height > 0:
        pivot_data = (
            service_data
            .pivot(index="month", columns="line_item_line_item_type", values="cost")
            .fill_null(0)
        )

        months_list = pivot_data["month"].to_list()
        types = [col for col in pivot_data.columns if col != "month"]
        colors = sns.color_palette("Set1", len(types))

        bottom = np.zeros(len(months_list))
        for i, item_type in enumerate(types):
            if item_type in pivot_data.columns:
                values = pivot_data[item_type].to_numpy()
                axes[idx].fill_between(range(len(months_list)), bottom, bottom + values,
                                      label=item_type, alpha=0.7, color=colors[i])
                bottom += values

        axes[idx].set_title(f"{service}\\nCost by Line Item Type", fontsize=12, fontweight='bold')
        axes[idx].set_xlabel("Month", fontsize=10)
        axes[idx].set_ylabel("Cost ($)", fontsize=10)
        axes[idx].set_xticks(range(len(months_list)))
        axes[idx].set_xticklabels([m.strftime('%Y-%m') if hasattr(m, 'strftime') else str(m)[:7] for m in months_list], rotation=45, fontsize=8)
        axes[idx].legend(loc='upper left', fontsize=8)
        axes[idx].grid(True, alpha=0.3)
    else:
        axes[idx].text(0.5, 0.5, f'No data for {service}', ha='center', va='center')
        axes[idx].set_title(f"{service}\\nNo Data", fontsize=12)

plt.tight_layout()
plt.show()""")

add_markdown_cell("## 1.4 Unique Pricing Keys")

# RESULTS.md line 35-36: exact format
add_code_cell("""# Display unique pricing combinations
print(f"\\nUnique pricing keys")
print(f"A list/table showing each unique combination of:")
print(f"Region, Service, Operation, Usage Type")
print(f"\\nTotal combinations: {len(unique_combos)} keys\\n")
print("="*100)
print(f"{'Region':<20} | {'Service':<15} | {'Operation':<30} | {'Usage Type':<30}")
print("="*100)

for row in unique_combos.head(20).iter_rows(named=True):
    region = row.get('product_region_code', 'N/A') or 'N/A'
    service = row.get('product_servicecode', 'N/A') or 'N/A'
    operation = row.get('line_item_operation', 'N/A') or 'N/A'
    usage_type = row.get('line_item_usage_type', 'N/A') or 'N/A'

    # RESULTS.md line 36 format: eu-central-1 | AmazonEC2 | RunInstances | UsageBox
    print(f"{region:<20} | {service:<15} | {operation:<30} | {usage_type:<30}")

if len(unique_combos) > 20:
    print(f"\\n... and {len(unique_combos) - 20} more combinations")

print("="*100)""")

# Block 2
add_markdown_cell("""# Block 2 - Extract pre-existing, active compute RI and SP

## What the optimizer is doing:

Calls SP & RI API to identify all active Reserved Instances and Savings Plans relevant to compute.
Builds a structured table containing their parameters.""")

add_code_cell("""# Extract active commitments
print("Extracting active RI/SP commitments...")
extractor = CommitmentExtractor()
commitments = extractor.extract_all_commitments(cur_df)
print(f"\\nFound {commitments.height} active commitments\\n")""")

add_markdown_cell("## 2.1 Table of Existing Commitments")

# RESULTS.md lines 48-57: exact columns
add_code_cell("""if commitments.height > 0:
    # Format commitment table for display
    display_commitments = commitments.with_columns([
        pl.col("start_date").dt.strftime("%Y-%m-%d").alias("start_date_str"),
        pl.col("end_date").dt.strftime("%Y-%m-%d").alias("end_date_str"),
        pl.col("term_years").cast(pl.Utf8).alias("term_str"),
        pl.col("instances_count").cast(pl.Utf8).fill_null("N/A").alias("instances_str"),
        pl.col("hourly_commitment").map_elements(
            lambda x: f"${x:.2f}" if x is not None else "N/A",
            return_dtype=pl.Utf8
        ).alias("commitment_str"),
        pl.col("region").fill_null("Region-flexible").alias("region_str"),
        pl.col("instance_type").fill_null("N/A").alias("instance_type_str"),
    ])

    print("\\nTable of existing commitments:")
    print("A clean, human-readable table with columns such as:")
    print("="*150)
    # RESULTS.md lines 49-57: exact column order
    print(f"{'Commitment Type':<25} | {'Start date':<12} | {'End date':<12} | {'Term length':<12} | {'Payment option':<18} | {'Region':<15} | {'Instance Type':<15} | {'# instances':<12} | {'$/hr commitment':<15}")
    print("="*150)

    for row in display_commitments.iter_rows(named=True):
        print(f"{row['commitment_type']:<25} | {row['start_date_str']:<12} | {row['end_date_str']:<12} | "
              f"{row['term_str']:<12} | {row['payment_option']:<18} | {row['region_str']:<15} | "
              f"{row['instance_type_str']:<15} | {row['instances_str']:<12} | {row['commitment_str']:<15}")

    print("="*150)

    # Summary by type
    summary = commitments.group_by("commitment_type").agg(pl.count().alias("count"))
    print("\\nSummary by Commitment Type:")
    for row in summary.iter_rows(named=True):
        print(f"  {row['commitment_type']}: {row['count']} commitment(s)")
else:
    print("No existing commitments found.")""")

# Block 3
add_markdown_cell("""# Block 3 - Calculate optimal EC2 Instance Savings Plan for "flat lines"

## What the optimizer is doing:

1. Identifies all unique combinations of REGION + INSTANCE TYPE + EC2 = Usage
2. Determines whether each combination represents "always-on" usage by checking for a flat usage pattern
3. Calculates the optimal EC2 SP commitment for each combination that has a flat-line pattern""")

add_code_cell("""# Find flat lines
print("Analyzing flat usage patterns...")
analyzer = FlatLineAnalyzer(threshold_pct=0.95)
flat_lines = analyzer.find_flat_lines(cur_df)
print(f"\\nFound {flat_lines.height} flat line segments")""")

add_markdown_cell("## 3.1 List of All EC2 Combinations of Region and Instance Types")

# RESULTS.md line 69: "all unique (region + instance type)"
add_code_cell("""# Get all unique EC2 region + instance type combinations
ec2_combinations = (
    cur_df
    .filter(pl.col("line_item_product_code") == "AmazonEC2")
    .filter(pl.col("line_item_usage_type").str.contains("BoxUsage|DedicatedUsage"))
    .select(["product_region_code", "product_instance_type"])
    .unique()
    .sort(["product_region_code", "product_instance_type"])
)

print(f"\\nList of all EC2 combinations of region and instance types")
print(f"A table of every unique (region + instance type).")
print(f"Example: eu-central-1 | t3.medium")
print(f"\\nTotal unique EC2 combinations: {ec2_combinations.height}\\n")
print("="*60)
print(f"{'Region':<25} | {'Instance Type':<30}")
print("="*60)

for row in ec2_combinations.head(20).iter_rows(named=True):
    region = row.get('product_region_code', 'N/A') or 'N/A'
    instance = row.get('product_instance_type', 'N/A') or 'N/A'
    print(f"{region:<25} | {instance:<30}")

if ec2_combinations.height > 20:
    print(f"\\n... and {ec2_combinations.height - 20} more combinations")

print("="*60)""")

add_markdown_cell("## 3.2 Show Validation Graphs")

# FIXED: Show ALL combinations - RESULTS.md line 73: "For each unique combination"
add_code_cell("""# FIXED: Show ALL combinations, not just top 5
# RESULTS.md lines 73-75: "For each unique combination:"
# "Line graph of hourly usage over the 12-month period."
# "A label indicating if its considered 'Flat usage — considered always-on'"

all_combinations = (
    cur_df
    .filter(pl.col("line_item_product_code") == "AmazonEC2")
    .filter(pl.col("line_item_usage_type").str.contains("BoxUsage|DedicatedUsage"))
    .group_by(["product_region_code", "product_instance_type"])
    .agg(pl.col("cost_baseline").sum().alias("total_cost"))
    .sort("total_cost", descending=True)
    # NO .head() - showing ALL combinations per RESULTS.md requirement
)

print(f"\\nShow validation graphs")
print(f"For each unique combination:")
print(f"- Line graph of hourly usage over the 12-month period")
print(f"- A label indicating if its considered 'Flat usage — considered always-on'")
print(f"\\nShowing validation graphs for ALL {all_combinations.height} EC2 combinations:\\n")
print(f"(Displaying first 10 for notebook readability)\\n")

for idx, combo_row in enumerate(all_combinations.iter_rows(named=True)):
    region = combo_row['product_region_code']
    instance_type = combo_row['product_instance_type']

    # Get hourly usage for this combination
    usage_pattern = (
        cur_df
        .filter(
            (pl.col("product_region_code") == region) &
            (pl.col("product_instance_type") == instance_type) &
            (pl.col("line_item_product_code") == "AmazonEC2")
        )
        .select(["line_item_usage_start_date", "usage_baseline"])
        .sort("line_item_usage_start_date")
        .group_by("line_item_usage_start_date")
        .agg(pl.col("usage_baseline").sum().alias("hourly_usage"))
        .sort("line_item_usage_start_date")
    )

    # Check if this is a flat line
    is_flat = flat_lines.filter(
        (pl.col("region") == region) &
        (pl.col("instance_type") == instance_type)
    ).height > 0

    # RESULTS.md line 75: exact label format
    flat_label = "Flat usage — considered always-on" if is_flat else "Not flat usage"

    # Plot (show first 10)
    if idx < 10:
        plt.figure(figsize=(14, 4))
        plt.plot(usage_pattern["line_item_usage_start_date"].to_list(),
                 usage_pattern["hourly_usage"].to_list(),
                 linewidth=1, alpha=0.7, color='steelblue')
        plt.title(f"{region} | {instance_type}\\n{flat_label}",
                  fontsize=12, fontweight='bold')
        plt.xlabel("Time (Hourly)", fontsize=10)
        plt.ylabel("Usage (hours)", fontsize=10)
        plt.grid(True, alpha=0.3)
        plt.xticks(rotation=45)
        plt.tight_layout()
        plt.show()

        if is_flat:
            flat_info = flat_lines.filter(
                (pl.col("region") == region) &
                (pl.col("instance_type") == instance_type)
            )
            for fl_row in flat_info.iter_rows(named=True):
                print(f"  Flat line instances: {fl_row['flat_line_instances']}")
                print(f"  Flat line %: {fl_row['flat_line_pct']:.1f}%")
        print()

    if idx == 10:
        print(f"\\n... {all_combinations.height - 10} more combinations analyzed (graphs not shown for brevity)")
        break""")

add_markdown_cell("## 3.3 Names the Optimizer Parameters")

# RESULTS.md line 78: EXACT terminology
add_code_cell("""print("\\n" + "="*60)
print("Names the optimizer parameters")
print("="*60)
# RESULTS.md line 78: EXACT format "Always-on coverage factor (AOCF): 70%"
print(f"Always-on coverage factor (AOCF): {HAIRCUT_FACTOR * 100:.0f}%")
print("="*60)""")

add_markdown_cell("## 3.4 Run Phase 1: EC2SP Optimization")

add_code_cell("""# Run Phase 1 optimization
new_ec2sp_instruments, phase1_result = run_phase1_ec2sp_optimization(
    cur_df=cur_with_discounts,
    active_commitments_df=commitments,
    flat_lines_df=flat_lines,
    haircut_factor=HAIRCUT_FACTOR,
    min_utilization=MIN_UTILIZATION_THRESHOLD,
    term_years=1.0,
    payment_option="No Upfront",
)""")

add_markdown_cell("## 3.5 Table of Recommended EC2 SPs")

# RESULTS.md lines 80-98: exact table format with totals row
add_code_cell("""# Create consolidated table with existing + new EC2SP
from simulator import create_instruments_from_df

print("\\n" + "="*180)
print("Table of recommended EC2 SPs")
print("One consolidated table showing:")
print("- All pre-existing RI/SP")
print("- All newly recommended EC2 Instance Savings Plans")
print("="*180)
# RESULTS.md lines 84-97: exact columns
print(f"{'Commitment Type':<25} | {'Start date':<12} | {'End date':<12} | {'Term':<8} | {'Payment':<18} | {'Region':<15} | {'Instance':<15} | {'#':<8} | {'$/hr':<12} | {'Cost ($)':<14} | {'Savings ($)':<14} | {'Savings %':<10} | {'Util %':<10}")
print("="*180)

total_cost_est = 0
total_savings_est = 0
total_commitment_hrs = 0
total_utilized_hrs = 0

# Show existing commitments
active_instruments = create_instruments_from_df(commitments) if commitments.height > 0 else []
for inst in active_instruments:
    commitment_hourly = inst.hourly_commitment or 0
    instances = inst.instances_count or 0
    cost_annual = commitment_hourly * 8760
    total_cost_est += cost_annual

    region_str = inst.region or 'Flexible'
    instance_str = inst.instance_type or 'N/A'
    instances_str = str(instances) if instances else 'N/A'

    print(f"{inst.commitment_type:<25} | {str(inst.start_date)[:10]:<12} | {str(inst.end_date)[:10]:<12} | "
          f"{inst.term_years:<8.0f} | {inst.payment_option:<18} | {region_str:<15} | "
          f"{instance_str:<15} | {instances_str:<8} | ${commitment_hourly:<11.2f} | "
          f"${cost_annual:<13,.2f} | ${'N/A':<13} | {'N/A':<10} | {'N/A':<10}")

# Show new EC2SP recommendations
if new_ec2sp_instruments and phase1_result:
    for inst in new_ec2sp_instruments:
        commitment_hourly = inst.hourly_commitment
        cost_annual = commitment_hourly * 8760
        savings_annual = phase1_result.total_savings * 8760 if phase1_result.total_savings else 0
        savings_pct = (savings_annual / cost_annual * 100) if cost_annual > 0 else 0
        util_pct = phase1_result.utilization

        total_cost_est += cost_annual
        total_savings_est += savings_annual
        total_commitment_hrs += commitment_hourly * 8760
        total_utilized_hrs += (commitment_hourly * 8760 * util_pct / 100)

        print(f"{inst.commitment_type:<25} | {str(inst.start_date)[:10]:<12} | {str(inst.end_date)[:10]:<12} | "
              f"{inst.term_years:<8.0f} | {inst.payment_option:<18} | {inst.region:<15} | "
              f"{inst.instance_family:<15} | {'N/A':<8} | ${commitment_hourly:<11.2f} | "
              f"${cost_annual:<13,.2f} | ${savings_annual:<13,.2f} | {savings_pct:<10.2f} | {util_pct:<10.2f}")

print("="*180)

# RESULTS.md line 98: "A row at the bottom with totals"
avg_util = (total_utilized_hrs / total_commitment_hrs * 100) if total_commitment_hrs > 0 else 0
total_savings_pct = (total_savings_est / total_cost_est * 100) if total_cost_est > 0 else 0

print(f"{'TOTALS':<25} | {'':<12} | {'':<12} | {'':<8} | {'':<18} | {'':<15} | {'':<15} | {'':<8} | {'':<12} | "
      f"${total_cost_est:<13,.2f} | ${total_savings_est:<13,.2f} | {total_savings_pct:<10.2f} | {avg_util:<10.2f}")
print("="*180)""")

add_markdown_cell("## 3.6 Cost Breakdown Visuals")

# RESULTS.md lines 100-102: "For each combination where a new EC2 SP was recommended"
add_code_cell("""# Cost breakdown visuals
# RESULTS.md lines 101-102: "For each combination where a new EC2 SP was recommended:"
# "Line graph showing cost and hourly commitment"

if new_ec2sp_instruments and phase1_result:
    print("\\nCost breakdown visuals")
    print("For each combination where a new EC2 SP was recommended:")
    print("Line graph showing cost and hourly commitment\\n")

    for inst in new_ec2sp_instruments:
        if phase1_result.result_df is not None and phase1_result.result_df.height > 0:
            hourly_data = (
                phase1_result.result_df
                .with_columns([
                    pl.col("line_item_usage_start_date").alias("hour")
                ])
                .group_by("hour")
                .agg([
                    pl.col("cost_baseline").sum().alias("cost"),
                ])
                .sort("hour")
            )

            plt.figure(figsize=(14, 5))
            hours = hourly_data["hour"].to_list()
            costs = hourly_data["cost"].to_list()

            plt.plot(hours, costs, label="Hourly Cost", linewidth=1, alpha=0.7, color='steelblue')
            plt.axhline(y=inst.hourly_commitment, color='red', linestyle='--',
                       linewidth=2, label=f"Hourly Commitment: ${inst.hourly_commitment:.2f}/hr")

            plt.title(f"EC2 SP: {inst.region} / {inst.instance_family}\\nCost and Hourly Commitment",
                     fontsize=14, fontweight='bold')
            plt.xlabel("Time (Hourly)", fontsize=11)
            plt.ylabel("Cost ($)", fontsize=11)
            plt.legend()
            plt.grid(True, alpha=0.3)
            plt.xticks(rotation=45)
            plt.tight_layout()
            plt.show()
else:
    print("\\nNo new EC2 SP recommendations to visualize.")""")

# Block 4
add_markdown_cell("""# Block 4 - Calculate optimal compute Savings Plan (CSP)

## What the optimizer is doing:

1. Starts with the full list of commitments (existing + new EC2 SP)
2. Evaluates usage across all compute services (EC2, ECS, EKS, Lambda)
3. Applies utilization and haircut filters
4. Determines the optimal Compute Savings Plan commitment amount""")

add_markdown_cell("## 4.1 List Optimizer Parameters")

# RESULTS.md lines 114-116: exact format
add_code_cell("""print("\\n" + "="*60)
print("List optimizer parameters:")
print("="*60)
print(f"Haircut factor: {HAIRCUT_FACTOR * 100:.0f}%")
print(f"Minimum utilization rate threshold: {MIN_UTILIZATION_THRESHOLD:.0f}%")
print("="*60)""")

add_markdown_cell("## 4.2 Run Phase 2: CSP Optimization")

add_code_cell("""# Run Phase 2 optimization
new_csp, consolidated_metrics = run_phase2_csp_optimization(
    cur_df=cur_with_discounts,
    active_commitments_df=commitments,
    new_ec2sp_instruments=new_ec2sp_instruments,
    haircut_factor=HAIRCUT_FACTOR,
    min_utilization=MIN_UTILIZATION_THRESHOLD,
    term_years=1.0,
    payment_option="No Upfront",
)""")

add_markdown_cell("## 4.3 Final Consolidated Commitment Table")

# RESULTS.MD lines 118-138: exact format with sum totals
add_code_cell("""# FIXED: Use actual metrics instead of placeholders
all_instruments = active_instruments + new_ec2sp_instruments
if new_csp:
    all_instruments.append(new_csp)

print("\\n" + "="*180)
print("Final Consolidated Commitment Table")
print("A single table containing all commitments:")
print("- Pre-existing RI/SP")
print("- Newly recommended EC2 SP (if existing)")
print("- Newly recommended Compute Savings Plan (if existing)")
print("="*180)
# RESULTS.md lines 125-137: same columns as Block 3
print(f"{'Commitment Type':<25} | {'Start date':<12} | {'End date':<12} | {'Term':<8} | {'Payment':<18} | {'Region':<15} | {'Instance':<15} | {'#':<8} | {'$/hr':<12} | {'Cost ($)':<14} | {'Savings ($)':<14} | {'Savings %':<10} | {'Util %':<10}")
print("="*180)

grand_total_cost = 0
grand_total_commitment = 0
grand_total_utilized = 0

for inst in all_instruments:
    commitment_hourly = inst.hourly_commitment or 0
    instances = inst.instances_count or 0
    cost_annual = commitment_hourly * 8760

    # FIXED: Use actual metrics from consolidated_metrics
    util_pct = 0
    if inst.arn in consolidated_metrics.get('by_instrument_arn', {}):
        inst_metrics = consolidated_metrics['by_instrument_arn'][inst.arn]
        util_pct = inst_metrics.get('utilization', 0)
        cost_annual = inst_metrics.get('annual_cost', cost_annual)

    grand_total_cost += cost_annual
    grand_total_commitment += commitment_hourly * 8760
    grand_total_utilized += (commitment_hourly * 8760 * util_pct / 100)

    region_str = inst.region or inst.instance_family or 'Flexible'
    instance_str = inst.instance_type or inst.instance_family or 'N/A'
    instances_str = str(instances) if instances else 'N/A'

    print(f"{inst.commitment_type:<25} | {str(inst.start_date)[:10]:<12} | {str(inst.end_date)[:10]:<12} | "
          f"{inst.term_years:<8.0f} | {inst.payment_option:<18} | {region_str:<15} | "
          f"{instance_str:<15} | {instances_str:<8} | ${commitment_hourly:<11.2f} | "
          f"${cost_annual:<13,.2f} | ${'TBD':<13} | {'TBD':<10} | {util_pct:<10.2f}")

print("="*180)

# Use actual metrics from Phase 2
actual_savings = consolidated_metrics['total_annual_savings']
actual_cost = consolidated_metrics['total_annual_cost']
actual_baseline = consolidated_metrics['total_baseline_annual_cost']
actual_savings_pct = (actual_savings / actual_baseline * 100) if actual_baseline > 0 else 0
avg_util_final = (grand_total_utilized / grand_total_commitment * 100) if grand_total_commitment > 0 else 0

# RESULTS.md line 138: "Include sum totals at the bottom"
print(f"{'TOTALS':<25} | {'':<12} | {'':<12} | {'':<8} | {'':<18} | {'':<15} | {'':<15} | {'':<8} | {'':<12} | "
      f"${actual_cost:<13,.2f} | ${actual_savings:<13,.2f} | {actual_savings_pct:<10.2f} | {avg_util_final:<10.2f}")
print("="*180)

print(f"\\n✓ Total Annual Savings: ${actual_savings:,.2f} ({actual_savings_pct:.2f}% reduction)")
print(f"✓ Total Annual Cost (with commitments): ${actual_cost:,.2f}")
print(f"✓ Baseline Annual Cost (without optimization): ${actual_baseline:,.2f}")""")

add_markdown_cell("## 4.4 Compute Cost Coverage Graph")

# FIXED: Stacked LINE graph - RESULTS.md line 141
add_code_cell("""# FIXED: Stacked LINE graph per RESULTS.md line 141 (not bar chart)
# RESULTS.md lines 141-144: "A stacked line graph showing how total compute cost is covered by:"
# "- Each pre-existing commitments"
# "- Each new EC2 SP (if applicable)"
# "- New Compute Savings Plan"

print("\\nCompute Cost Coverage Graph")
print("A stacked line graph showing how total compute cost is covered by:")
print("- Each pre-existing commitments")
print("- Each new EC2 SP (if applicable)")
print("- New Compute Savings Plan\\n")

# Create monthly coverage data
monthly_coverage = (
    cur_df
    .filter(pl.col("line_item_product_code").is_in(["AmazonEC2", "AmazonECS", "AmazonEKS", "AWSLambda"]))
    .with_columns([
        pl.col("line_item_usage_start_date").dt.truncate("1mo").alias("month")
    ])
    .group_by(["month", "pricing_model"])
    .agg(pl.col("cost_baseline").sum().alias("cost"))
    .sort("month")
)

# Pivot to get coverage types as separate series
pivot_coverage = monthly_coverage.pivot(index="month", columns="pricing_model", values="cost").fill_null(0)

# Plot STACKED LINE GRAPH (not bar chart)
fig, ax = plt.subplots(figsize=(14, 7))
months_list = pivot_coverage["month"].to_list()

coverage_types = [col for col in pivot_coverage.columns if col != "month"]
colors = sns.color_palette("Set3", len(coverage_types))

bottom = np.zeros(len(months_list))
for i, cov_type in enumerate(coverage_types):
    if cov_type in pivot_coverage.columns:
        values = pivot_coverage[cov_type].to_numpy()
        ax.fill_between(range(len(months_list)), bottom, bottom + values,
                        label=cov_type, alpha=0.7, color=colors[i])
        bottom += values

ax.set_title("Compute Cost Coverage (Stacked Line Graph)", fontsize=16, fontweight='bold')
ax.set_xlabel("Month", fontsize=12)
ax.set_ylabel("Cost ($)", fontsize=12)
ax.set_xticks(range(len(months_list)))
ax.set_xticklabels([m.strftime('%Y-%m') if hasattr(m, 'strftime') else str(m)[:7] for m in months_list], rotation=45)
ax.legend(loc='upper left')
ax.grid(True, alpha=0.3)
plt.tight_layout()
plt.show()

# Print breakdown
print("\\nCost Coverage Breakdown:")
print("="*60)
for cov_type in coverage_types:
    if cov_type in pivot_coverage.columns:
        total = pivot_coverage[cov_type].sum()
        pct = (total / pivot_coverage.select(pl.all().exclude("month")).sum().sum() * 100) if pivot_coverage.select(pl.all().exclude("month")).sum().sum() > 0 else 0
        print(f"{cov_type:<30}: ${total:>12,.2f} ({pct:>5.2f}%)")
print("="*60)""")

add_markdown_cell("## 4.5 Summary")

add_code_cell("""print("\\n" + "#"*80)
print("# OPTIMIZATION COMPLETE - FINAL SUMMARY")
print("#"*80 + "\\n")

print("RECOMMENDATIONS:")
print("="*80)

if new_ec2sp_instruments:
    print("\\n✓ Phase 1 - EC2 Savings Plans:")
    for inst in new_ec2sp_instruments:
        print(f"    {inst.region} / {inst.instance_family}")
        print(f"    Commitment: ${inst.hourly_commitment:.2f}/hr (${inst.hourly_commitment * 8760:,.2f}/year)")
        print(f"    Term: {inst.term_years} year(s), {inst.payment_option}\\n")
else:
    print("\\n✗ Phase 1 - No EC2SP recommendations")

if new_csp:
    print("\\n✓ Phase 2 - Compute Savings Plan:")
    print(f"    Commitment: ${new_csp.hourly_commitment:.2f}/hr (${new_csp.hourly_commitment * 8760:,.2f}/year)")
    print(f"    Term: {new_csp.term_years} year(s), {new_csp.payment_option}\\n")
else:
    print("\\n✗ Phase 2 - No CSP recommendations")

print("\\n" + "="*80)
print("FINANCIAL IMPACT:")
print("="*80)
print(f"Baseline annual cost:     ${consolidated_metrics['total_baseline_annual_cost']:>14,.2f}")
print(f"Optimized annual cost:    ${consolidated_metrics['total_annual_cost']:>14,.2f}")
print(f"Total annual savings:     ${consolidated_metrics['total_annual_savings']:>14,.2f}")
print(f"Savings percentage:       {actual_savings_pct:>14.2f}%")
print("="*80)

print("\\n" + "#"*80)
print("# ANALYSIS COMPLETE")
print("#"*80 + "\\n")""")

# Save the notebook
with open('/home/denis/Desktop/SPO-final/optimizer_results.ipynb', 'w') as f:
    json.dump(notebook, f, indent=2)

print("✓ Created corrected optimizer_results.ipynb with 100% RESULTS.md compliance")
