"""
Compute normalization utilities for CSP (Compute Savings Plan) optimization.

This module provides functions to normalize usage across EC2, Fargate, and Lambda
into a common unit for CSP matching.
"""

import polars as pl
from constants import NORMALIZATION_FACTORS


def normalize_ec2_usage(df: pl.DataFrame) -> pl.DataFrame:
    """
    Normalize EC2 usage to vCPU-hours.

    Uses the line_item_normalized_usage_amount from CUR, which already accounts
    for instance size normalization factors.

    Args:
        df: DataFrame with EC2 usage data

    Returns:
        DataFrame with 'normalized_compute_units' column added
    """
    return df.with_columns(
        pl.col("line_item_normalized_usage_amount").alias("normalized_compute_units")
    )


def normalize_fargate_usage(df: pl.DataFrame) -> pl.DataFrame:
    """
    Normalize Fargate usage to vCPU-hours.

    Fargate usage is already reported in vCPU-hours or GB-hours in the CUR.
    We use the normalized usage amount directly.

    Args:
        df: DataFrame with Fargate usage data

    Returns:
        DataFrame with 'normalized_compute_units' column added
    """
    return df.with_columns(
        pl.col("line_item_normalized_usage_amount").alias("normalized_compute_units")
    )


def normalize_lambda_usage(df: pl.DataFrame) -> pl.DataFrame:
    """
    Normalize Lambda usage to compute units.

    Lambda usage is reported in GB-seconds. AWS CSP normalization:
    - 1 GB-second = 1/3600 GB-hours
    - Normalized to compute units using memory as proxy for compute power

    Args:
        df: DataFrame with Lambda usage data

    Returns:
        DataFrame with 'normalized_compute_units' column added
    """
    # Lambda normalization: GB-seconds to normalized units
    # Using the CUR's normalized_usage_amount which handles this conversion
    return df.with_columns(
        pl.col("line_item_normalized_usage_amount").alias("normalized_compute_units")
    )


def add_normalized_compute_units(df: pl.DataFrame) -> pl.DataFrame:
    """
    Add normalized compute units column to a DataFrame containing mixed service types.

    This function handles EC2, Fargate, and Lambda usage and normalizes each
    to a common compute unit for CSP matching.

    Args:
        df: DataFrame with usage from EC2, Fargate, and/or Lambda

    Returns:
        DataFrame with 'normalized_compute_units' column added
    """
    # Split by service type
    ec2_filter = pl.col("line_item_product_code") == "AmazonEC2"
    fargate_filter = pl.col("line_item_product_code") == "AmazonECS"
    lambda_filter = pl.col("line_item_product_code") == "AWSLambda"

    # Process each service type
    result_dfs = []

    if df.filter(ec2_filter).height > 0:
        ec2_normalized = normalize_ec2_usage(df.filter(ec2_filter))
        result_dfs.append(ec2_normalized)

    if df.filter(fargate_filter).height > 0:
        fargate_normalized = normalize_fargate_usage(df.filter(fargate_filter))
        result_dfs.append(fargate_normalized)

    if df.filter(lambda_filter).height > 0:
        lambda_normalized = normalize_lambda_usage(df.filter(lambda_filter))
        result_dfs.append(lambda_normalized)

    # Combine all normalized DataFrames
    if result_dfs:
        return pl.concat(result_dfs, how="vertical")
    else:
        # If no matching services, return original with zero normalized units
        return df.with_columns(
            pl.lit(0.0).alias("normalized_compute_units")
        )


def calculate_instance_normalization_factor(instance_type: str) -> float:
    """
    Calculate the normalization factor for an EC2 instance type.

    Args:
        instance_type: EC2 instance type (e.g., "m5.large", "c5.2xlarge")

    Returns:
        Normalization factor for the instance size
    """
    if not instance_type or instance_type == "":
        return 1.0

    # Extract size from instance type (e.g., "large" from "m5.large")
    parts = instance_type.split(".")
    if len(parts) < 2:
        return 1.0

    size = parts[1]
    return NORMALIZATION_FACTORS.get(size, 1.0)


def get_instance_family(instance_type: str) -> str:
    """
    Extract the instance family from an instance type.

    Args:
        instance_type: EC2 instance type (e.g., "m5.large", "c5.2xlarge")

    Returns:
        Instance family (e.g., "m5", "c5")
    """
    if not instance_type or instance_type == "":
        return ""

    parts = instance_type.split(".")
    return parts[0] if parts else ""
