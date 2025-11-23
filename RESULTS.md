Compute Optimizer – Results

Block 1 - Filter, Clean, and Enrich With Pricing Data

1. What the optimizer is doing?

Filters rows by date to the analysis period (last 12 months).
Builds amortized as:
If DiscountedUsage, then reservation_effective_cost
If SavingsPlanCoveredUsage, then savings_plan_savings_plan_effective_cost
If Usage, then unblended_cost
Filters rows including only Usage, DiscountedUsage, SavingsPlanCoveredUsage.
Filters rows including only compute-related services only: EC2, ECS, EKS, Lambda.
Identifies each unique combination of: Region → Service → Operation → Usage Type.
For each combination, retrieves:
RI / SP discounted rates from API
On-Demand rate from API

2. What the optimizer must show to verify its output?

Total cost overview:
Sum of all cost across all services (e.g., “Total cost (12 months): €100,000”).
Line graph: total cost over time (monthly granularity).

Compute-only cost breakdown
For each compute service (EC2, Lambda, ECS, EKS):
Total service cost + % of total cost. For example:
EC2:
EC2 cost: €10k (10% of total cost)
EC2 on-demand cost: €8k (8% of total cost)
Visual cost breakdown
Stacked line graph: cost by service (EC2, ECS, EKS, Lambda).
Stacked line graph: cost by line_item_type (Usage, DiscountedUsage, SavingsPlanCoveredUsage), per compute service

Unique pricing keys
A list/table showing each unique combination of: Region, Service, Operation, Usage Type. For example: eu-central-1 | AmazonEC2 | RunInstances | UsageBox. Each row in the table represents a set of discounted + on-demand rates.

Block 2 - Extract pre-existing, active compute RI and SP

1. What the optimizer is doing?

Calls SP & RI API to identify all active Reserved Instances and Savings Plans relevant to compute.
Builds a structured table containing their parameters.

2. What the optimizer must show to verify its output?

Table of existing commitments:
A clean, human-readable table with columns such as:
Commitment Type (Standard RI / Convertible RI / EC2 SP / Compute SP)
Start date
End date
Term length (1/3 years)
Payment option (No Upfront / Partial Upfront / All Upfront)
Region
Instance Type (only for RI and EC2SP)
Number of instances (only for RI)
Hourly commitment (only for SP)

Block 3 - Calculate optimal EC2 Instance Savings Plan for “flat lines”

1. What the optimizer is doing?

Identifies all unique combinations of REGION + INSTANCE TYPE + EC2 = Usage.
Determines whether each combination represents “always-on” usage by checking for a flat usage pattern.
Calculates the optimal EC2 SP commitment for each combination that has a flat-line pattern.

2. What the optimizer must show to verify its output?

List of all EC2 combinations of region and instance types
A table of every unique (region + instance type). Example: eu-central-1 | t3.medium

Show validation graphs
For each unique combination:
Line graph of hourly usage over the 12-month period.
A label indicating if its considered “Flat usage — considered always-on”

Names the optimizer parameters
Always-on coverage factor (AOCF): 70%

Table of recommended EC2 SPs
One consolidated table showing:
All pre-existing RI/SP
All newly recommended EC2 Instance Savings Plans
Columns should include:
Commitment Type (Standard RI / Convertible RI / EC2 SP / Compute SP)
Start date
End date
Term length (1/3 years)
Payment option (No Upfront / Partial Upfront / All Upfront)
Region
Instance type (if applicable)
Number of instances (if applicable)
Commitment amount ($/hr) (if applicable)
Estimated cost (€)
Estimated savings (€)
Savings %
Utilization %
A row at the bottom with totals across cost, savings, savings % and utilization %.

Cost breakdown visuals
For each combination where a new EC2 SP was recommended:
Line graph showing cost and hourly commitment

Block 4 - Calculate optimal compute Savings Plan (CSP)

1. What the optimizer is doing?
   Starts with the full list of commitments (existing + new EC2 SP).
   Evaluates usage across all compute services (EC2, ECS, EKS, Lambda).
   Applies utilization and haircut filters.
   Determines the optimal Compute Savings Plan commitment amount.

2. What the optimizer must show to verify its output?

List optimizer parameters:
Haircut factor (e.g., 70%).
Minimum utilization rate threshold (e.g., 70%).

Final Consolidated Commitment Table
A single table containing all commitments:
Pre-existing RI/SP
Newly recommended EC2 SP (if existing)
Newly recommended Compute Savings Plan (if existing)

Columns:
Commitment Type (Standard RI / Convertible RI / EC2 SP / Compute SP)
Start date
End date
Term length (1/3 years)
Payment option (No Upfront / Partial Upfront / All Upfront)
Region
Instance type (if applicable)
Number of instances (if applicable)
Commitment amount ($/hr) (if applicable)
Estimated cost (€)
Estimated savings (€)
Savings %
Utilization %
Include sum totals at the bottom.

Compute Cost Coverage Graph
A stacked line graph showing how total compute cost is covered by:
Each pre-existing commitments
Each new EC2 SP (if applicable)
New Compute Savings Plan

Advanced Analysis (Optional)
A chart showing:
X-axis: incremental CSP commitment amount
Left Y-axis: utilization % of each individual commitment
Right Y-axis: total savings
Helps validate the optimizer selected the true optimum.
