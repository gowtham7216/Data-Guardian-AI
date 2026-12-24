import pandas as pd
import os

# Load job-function mapping once at startup (if file exists)
JOB_FUNCTION_MAP = {}

job_function_path = "data/reference/job_function.xlsx"
if os.path.exists(job_function_path):
    try:
        JOB_FUNCTION_DF = pd.read_excel(job_function_path)
        # Normalize columns
        JOB_FUNCTION_DF.columns = [c.strip().lower() for c in JOB_FUNCTION_DF.columns]
        
        # Build lookup dict
        if "raw_title" in JOB_FUNCTION_DF.columns and "job_function" in JOB_FUNCTION_DF.columns:
            JOB_FUNCTION_MAP = {
                row["raw_title"].strip().lower(): row["job_function"]
                for _, row in JOB_FUNCTION_DF.iterrows()
            }
    except Exception as e:
        print(f"Warning: Could not load job function mapping: {e}")
        JOB_FUNCTION_MAP = {}
