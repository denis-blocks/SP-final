"""
Constants for AWS Cost and Usage Report processing.
"""

# CUR Column Names
CUR_COLUMNS_TO_KEEP = [
    "uuid",
    # Billing information
    "bill_bill_type",
    "bill_payer_account_id",
    "bill_payer_account_name",
    # Product information
    "product_region_code",
    "product_tenancy",
    "product_instance_type",
    "product_servicecode",
    "product_usagetype",
    # Line item information
    "line_item_availability_zone",
    "line_item_currency_code",
    "line_item_line_item_description",
    "line_item_line_item_type",
    "line_item_normalization_factor",
    "line_item_normalized_usage_amount",
    "line_item_operation",
    "line_item_product_code",
    "line_item_resource_id",
    "line_item_unblended_cost",
    "line_item_unblended_rate",
    "line_item_usage_account_id",
    "line_item_usage_account_name",
    "line_item_usage_amount",
    "line_item_usage_end_date",
    "line_item_usage_start_date",
    "line_item_usage_type",
    # Pricing information
    "pricing_currency",
    "pricing_offering_class",
    "pricing_purchase_option",
    "pricing_public_on_demand_cost",
    "pricing_public_on_demand_rate",
    "pricing_unit",
    # Reserved Instance fields
    "reservation_reservation_a_r_n",
    "reservation_start_time",
    "reservation_end_time",
    "reservation_number_of_reservations",
    "reservation_upfront_value",
    "reservation_amortized_upfront_fee_for_billing_period",
    "reservation_recurring_fee_for_usage",
    # Savings Plan fields
    "savings_plan_offering_type",
    "savings_plan_savings_plan_a_r_n",
    "savings_plan_savings_plan_rate",
    "savings_plan_start_time",
    "savings_plan_end_time",
    "savings_plan_region",
    "savings_plan_instance_type_family",
    "savings_plan_payment_option",
    "savings_plan_purchase_term",
    "savings_plan_total_commitment_to_date",
    "savings_plan_recurring_commitment_for_billing_period",
]


# Instance Size Normalization Factors
NORMALIZATION_FACTORS = {
    "nano": 0.25,
    "micro": 0.5,
    "small": 1,
    "medium": 2,
    "large": 4,
    "xlarge": 8,
    "2xlarge": 16,
    "3xlarge": 24,
    "4xlarge": 32,
    "6xlarge": 48,
    "8xlarge": 64,
    "9xlarge": 72,
    "10xlarge": 80,
    "12xlarge": 96,
    "16xlarge": 128,
    "18xlarge": 144,
    "24xlarge": 192,
}


# CSP (Compute Savings Plan) Normalization Constants

# Lambda normalization
# Lambda usage is reported in GB-seconds
# CSP normalization uses the line_item_normalized_usage_amount from CUR
LAMBDA_GB_SECONDS_TO_HOURS = 1 / 3600  # Convert GB-seconds to GB-hours

# Fargate normalization
# Fargate usage is reported in vCPU-hours and GB-hours
# CSP applies to both CPU and memory usage
# AWS CUR provides line_item_normalized_usage_amount which handles this

# Compute services eligible for CSP
COMPUTE_SERVICES = ["AmazonEC2", "AmazonECS", "AWSLambda", "AmazonEKS"]

# Optimization configuration
HAIRCUT_FACTOR = 0.70  # Default haircut: 30% reduction for safety margin
MIN_UTILIZATION_THRESHOLD = 90.0  # Minimum utilization % to maintain
COMMITMENT_INCREMENT = 0.001  # Increment for commitment search ($/hour)