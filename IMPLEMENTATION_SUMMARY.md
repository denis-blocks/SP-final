# CSP Optimization Implementation Summary

## Overview

Successfully implemented Phase 1 (EC2SP) and Phase 2 (CSP) optimization as specified in INSTRUCTIONS.md.

## Files Created

### 1. `normalizer.py` - Compute Normalization Utilities
- Normalizes EC2 usage using `line_item_normalized_usage_amount`
- Normalizes Fargate usage (vCPU-hours)
- Normalizes Lambda usage (GB-seconds to normalized units)
- Provides utility functions for instance family extraction

### 2. `simulator.py` - Core Waterfall Calculation Engine
- **Instrument class**: Represents RI/SP commitments
- **Waterfall simulation**: Hourly calculation applying instruments in order
- **Instrument sorting**: SRI → CRI → EC2SP → CSP (by type, then start_date)
- **Eligibility checking**: Validates region, instance family/type, service matching
- **Per-ARN tracking columns** (as per INSTRUCTIONS.md lines 78-96):
  - `{arn}_rate`, `{arn}_rate_discount_pct`
  - `{arn}_usage_qty_start/used/remaining`
  - `{arn}_capacity_qty_start/used/remaining`
  - `{arn}_commit_usd_start/used/remaining`
  - `{arn}_cost_effective`
- **On-demand spillover**: `on_demand_usage_qty_used`, `on_demand_cost`
- **Final metrics**: `cost_final`, `savings_vs_baseline_cost`

### 3. `optimizer.py` - Commitment Search Logic
- **OptimizationResult class**: Container for optimization results
- **optimize_commitment()**: Iterative search starting at $0.10/hr
  - Increments by $0.10/hr per iteration
  - Stopping criteria:
    1. Savings plateau (new_savings ≤ previous_savings)
    2. Utilization < 90%
- **Instrument templates**: Create EC2SP and CSP instrument templates

### 4. `phase1_ec2sp.py` - EC2SP Optimization
Implements Phase 1 as per INSTRUCTIONS.md:
- Filters to EC2-only usage (BoxUsage/DedicatedUsage)
- Applies 70% haircut to forecasted usage
- Builds dataset #5:
  - EC2 usage from CUR
  - L12M historical usage
  - Active RI/SP commitments
  - Flat line baseline recommendations
- Optimizes EC2SP commitment by region/instance family
- Returns new EC2SP instrument

### 5. `phase2_csp.py` - CSP Optimization
Implements Phase 2 as per INSTRUCTIONS.md:
- Filters to compute services (EC2, Fargate, Lambda)
- Calculates normalized compute units
- Applies 70% haircut to forecasted usage
- Builds dataset #6:
  - Compute usage from CUR
  - L12M historical usage
  - Normalized compute units
  - Active RI/SP + new EC2SP from Phase 1
- Optimizes CSP commitment
- **Final simulation with actual usage** (no haircut)
- Calculates consolidated annual metrics:
  - Company-wide savings
  - Per-instrument type breakdown
  - Utilization percentages
  - Annual costs

### 6. `constants.py` (Updated)
Added CSP normalization constants:
- `LAMBDA_GB_SECONDS_TO_HOURS = 1/3600`
- `COMPUTE_SERVICES = ["AmazonEC2", "AmazonECS", "AWSLambda"]`
- `HAIRCUT_FACTOR = 0.70` (30% safety margin)
- `MIN_UTILIZATION_THRESHOLD = 90.0`
- `COMMITMENT_INCREMENT = 0.10`

### 7. `main.py` (Updated)
Orchestrates the complete pipeline:
1. Load and process CUR data
2. Load pricing data (OD, SRI, CRI, EC2SP, CSP)
3. Add rates to CUR
4. Extract active RI/SP commitments
5. Analyze flat line usage patterns
6. **Run Phase 1: EC2SP optimization**
7. **Run Phase 2: CSP optimization**
8. Display final summary with recommendations
9. Save results to `optimization_results.json`

## Implementation Details

### Calculator Logic (Lines 64-186 of INSTRUCTIONS.md)

✅ **Instrument list building** (lines 66-68)
- Active RI/SP + new SP being optimized

✅ **Sorting** (lines 70-77)
- By type: SRI > CRI > EC2SP > CSP
- Then by start_date

✅ **Per-instrument columns** (lines 79-96)
- All ARN-specific tracking columns implemented

✅ **Global leftover columns** (lines 98-105)
- `on_demand_usage_qty_used`
- `on_demand_cost`
- `savings_vs_baseline_cost`
- `cost_final`

✅ **Hourly calculation flow** (lines 107-186)
- Process each billing hour
- Order line items by discount % DESC, rate ASC
- Check eligibility for each instrument
- Calculate capacity for RI vs SP differently
- Track usage/capacity/commitment consumed
- Synthetic leftover row for unused commitment
- On-demand spillover calculation

### Phase 2 Main Steps (Lines 9-63 of INSTRUCTIONS.md)

✅ **Step 1**: Start Step 2 — CSP Optimization
- EC2SP commitments from Phase 1 added to active list

✅ **Step 2**: Estimate usage with haircut
- `estimated_usage = usage × 0.70`

✅ **Step 3**: Build dataset #6
- Usage, L12M history, normalized units, rates, active RI/SP, new EC2SP, forecasted usage

✅ **Step 4**: Optimize CSP commitment
- Same calculator engine as Phase 1
- Instruments: Active RI/SP + New EC2SP + New CSP

✅ **Step 5**: Iterative search with stopping criteria
- Increment by $0.10/hr
- Stop when savings plateau OR utilization < 90%

✅ **Step 6**: Add CSP to active list

✅ **Step 7**: Final simulation with actual usage (no haircut)

✅ **Step 8**: Calculate consolidated annual metrics
- Company-wide savings
- Per-instrument savings
- Utilization percentages
- Effective hourly rates

✅ **Step 9**: Save snapshots and exit

## Configuration

- **Haircut factor**: 0.70 (30% safety margin)
- **Min utilization**: 90%
- **Commitment increment**: $0.10/hr
- **Default term**: 1 year
- **Default payment**: No Upfront

## Output

The pipeline produces:

1. **Console output**: Detailed progress, metrics, and recommendations
2. **optimization_results.json**: Structured JSON with:
   - EC2SP recommendations (region, family, commitment)
   - CSP recommendation (commitment)
   - Annual financial metrics
   - Per-instrument type breakdown

## Accuracy to INSTRUCTIONS.md

✅ All Phase 2 main steps (lines 9-63) implemented exactly
✅ Calculator logic (lines 64-186) implemented exactly
✅ Calculation flow per hour (lines 107-186) implemented exactly
✅ Commitment search logic (lines 177-185) implemented exactly
✅ 70% haircut applied as specified
✅ 90% utilization threshold enforced
✅ $0.10/hr increment used
✅ Final simulation with actual usage performed
✅ Consolidated annual metrics calculated

## Usage

Run the complete optimization pipeline:

```bash
python main.py
```

This will:
1. Process your CUR data from `./data/appspotr`
2. Run Phase 1 EC2SP optimization
3. Run Phase 2 CSP optimization
4. Display recommendations and savings
5. Save results to `optimization_results.json`
