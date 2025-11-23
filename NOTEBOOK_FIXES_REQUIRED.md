# Critical Fixes Required for optimizer_results.ipynb

## Summary of Issues Found

Based on comparison with RESULTS.md requirements, the notebook has **7 CRITICAL issues** that must be fixed:

---

## Issue 1: EKS Service Missing (CRITICAL)

**Location:** Cells 7, 9, 10
**Current Code:**
```python
.filter(pl.col("line_item_product_code").is_in(["AmazonEC2", "AmazonECS", "AWSLambda"]))
```

**Should Be:**
```python
.filter(pl.col("line_item_product_code").is_in(["AmazonEC2", "AmazonECS", "AmazonEKS", "AWSLambda"]))
```

**Impact:** EKS costs are completely excluded from all Block 1 analysis
**RESULTS.md Requirement:** Line 13 and 26 explicitly list EC2, ECS, EKS, Lambda

---

## Issue 2: Cell 9 Syntax Error (CRITICAL)

**Location:** Cell 9, line 17
**Current Code:**
```python
months = monthly_service_cost["month"].to_list()
```

**Problem:** After `.pivot()`, "month" becomes the index, not a regular column. This will cause an error.

**Fix:**
```python
# Option 1: Handle pivot properly
pivot_data = monthly_service_cost.pivot(index="month", columns="line_item_product_code", values="cost").fill_null(0)
months_list = pivot_data["month"].to_list()

# Option 2: Better - be explicit
months_list = pivot_data["month"].to_list() if "month" in pivot_data.columns else []
```

**Also fix datetime handling on line 31:**
```python
# Current (may fail):
ax.set_xticklabels([m.strftime('%Y-%m') for m in months], rotation=45)

# Should be:
ax.set_xticklabels([m.strftime('%Y-%m') if hasattr(m, 'strftime') else str(m)[:7] for m in months_list], rotation=45)
```

---

## Issue 3: Cell 22 Only Shows Top 5 Combinations (CRITICAL)

**Location:** Cell 22, line 7
**Current Code:**
```python
top_combinations = (
    ...
    .head(5)  # ← REMOVE THIS
)
```

**Should Be:**
```python
all_combinations = (
    ...
    # NO .head() - show ALL combinations per RESULTS.md
)
```

**RESULTS.md Requirement:** Lines 72-75 - "For **each unique combination**: Line graph of hourly usage..."
**Impact:** Only shows 5 graphs instead of all combinations

---

## Issue 4: Cell 39 Wrong Graph Type (CRITICAL)

**Location:** Cell 39
**Current:** Creates a **stacked BAR chart** using `ax.bar()`
**Required:** **Stacked LINE graph** over time

**RESULTS.md Requirement:** Line 141 - "A **stacked line graph** showing how total compute cost is covered by..."

**Complete Rewrite Needed:**
```python
# Need to create MONTHLY stacked LINE graph, not a single bar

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

pivot_coverage = monthly_coverage.pivot(index="month", columns="pricing_model", values="cost").fill_null(0)

# Create stacked LINE graph (like Cell 9)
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

ax.set_title("Compute Cost Coverage Over Time (Stacked Line Graph)", fontsize=16, fontweight='bold')
ax.set_xlabel("Month", fontsize=12)
ax.set_ylabel("Cost ($)", fontsize=12)
ax.set_xticks(range(len(months_list)))
ax.set_xticklabels([m.strftime('%Y-%m') if hasattr(m, 'strftime') else str(m)[:7] for m in months_list], rotation=45)
ax.legend(loc='upper left')
plt.tight_layout()
plt.show()
```

---

## Issue 5: Cell 39 Aggregates by Type Instead of Individual Commitments (CRITICAL)

**Location:** Cell 39
**Current:** Groups by `by_instrument_type`
**Required:** Show **each individual commitment** as separate layer

**RESULTS.md Requirement:** Lines 141-144 - "**Each pre-existing commitments** (plural), **Each new EC2 SP** (plural)"

**Note:** This requires the simulator to track which specific commitment covered each hour's cost, not just the type. This may require modifications to the simulator output.

---

## Issue 6: Cell 37 Placeholder Savings Calculation (MAJOR)

**Location:** Cell 37, line 26
**Current Code:**
```python
savings_annual = cost_annual * 0.1  # Placeholder
```

**Should Be:**
```python
# Use actual savings from metrics
if inst.arn in consolidated_metrics.get('by_instrument_arn', {}):
    inst_metrics = consolidated_metrics['by_instrument_arn'][inst.arn]
    util_pct = inst_metrics.get('utilization', 0)
    # Get actual cost from metrics
    cost_annual = inst_metrics.get('annual_cost', cost_annual)
    # Don't calculate savings here - use totals from Phase 2
```

**Impact:** Produces inaccurate savings projections

---

## Issue 7: Missing Proper Totals Row Integration (MINOR)

**Location:** Cells 28, 37
**Current:** Totals printed separately at bottom
**Better:** Format as integrated table row or summary table

This is a formatting issue but affects readability per RESULTS.md line 98: "A row at the bottom with totals"

---

## Additional Fixes Needed

### Fix compute_services list in Cell 10:
```python
# Current:
compute_services = ["AmazonEC2", "AmazonECS", "AWSLambda"]

# Should be:
compute_services = ["AmazonEC2", "AmazonECS", "AmazonEKS", "AWSLambda"]
```

### Add error handling for empty DataFrames:
Many cells assume data exists without checking. Add:
```python
if df.height > 0:
    # process data
else:
    print("No data available for this section")
```

---

## Priority Order

1. **Fix EKS missing** (affects all Block 1 analysis)
2. **Fix Cell 9 syntax error** (will crash)
3. **Fix Cell 22** (show ALL combinations)
4. **Fix Cell 39 graph type** (wrong visualization)
5. **Fix Cell 37 placeholders** (inaccurate results)
6. **Fix Cell 39 aggregation** (individual commitments)
7. **Improve totals formatting** (readability)

---

## Testing Checklist

After fixes, verify:
- [ ] No Python syntax errors
- [ ] No runtime errors when executed
- [ ] EKS appears in all Block 1 outputs
- [ ] All EC2 combinations shown (not just 5)
- [ ] Block 4 has stacked LINE graph (not bar)
- [ ] Savings calculations use actual metrics
- [ ] All tables have proper totals rows
- [ ] Output matches RESULTS.md requirements 100%
