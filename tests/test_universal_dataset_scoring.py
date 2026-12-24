"""
Tests for Universal Dataset Quality Scoring & Profiling.
Verifies that arbitrary tabular datasets (e-commerce, logs, transactions)
are accurately scored rather than defaulting to a fake 100%.
"""

import pandas as pd
from app.data_quality_agent import DataQualityAgent
from app.validator import validate_rows


def test_ecommerce_dataset_detects_real_issues():
    # E-commerce dataset with NO B2B columns
    df = pd.DataFrame([
        {"order_id": 1001, "product_name": "Wireless Mouse", "price": 29.99, "quantity": 2, "status": "shipped"},
        {"order_id": 1002, "product_name": "Mechanical Keyboard", "price": "invalid_price", "quantity": 1, "status": "pending"},
        {"order_id": 1003, "product_name": None, "price": 15.50, "quantity": None, "status": "delivered"},
        {"order_id": 1004, "product_name": "USB-C Cable", "price": 9.99, "quantity": 3, "status": "shipped"},
        {"order_id": 1001, "product_name": "Wireless Mouse", "price": 29.99, "quantity": 2, "status": "shipped"},  # Duplicate
    ])

    agent = DataQualityAgent(df)
    result = agent.analyze()

    # Must NOT be fake 100%
    assert result["quality_score"] < 95.0
    assert result["completeness_score"] < 1.0  # Caught None in product_name and quantity
    assert result["uniqueness_score"] < 1.0    # Caught duplicate row
    assert len(result["issues"]) > 0          # Caught real issues

    # Verify issues contain the real column names
    fields_with_issues = {issue["field"] for issue in result["issues"]}
    assert "product_name" in fields_with_issues or "quantity" in fields_with_issues or "row" in fields_with_issues or "price" in fields_with_issues
    assert len(result["suggestions"]) > 0


def test_clean_generic_dataset_scores_high():
    df = pd.DataFrame([
        {"user_id": 1, "username": "alice", "score": 95},
        {"user_id": 2, "username": "bob", "score": 88},
        {"user_id": 3, "username": "carol", "score": 92},
    ])

    agent = DataQualityAgent(df)
    result = agent.analyze()

    assert result["quality_score"] >= 90.0
    assert result["completeness_score"] == 1.0
    assert result["uniqueness_score"] == 1.0
