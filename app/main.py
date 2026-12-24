from fastapi import FastAPI, UploadFile, File
from fastapi.staticfiles import StaticFiles
from fastapi.responses import RedirectResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import List, Optional, Dict, Any
import json
import pandas as pd
from io import BytesIO
import warnings

# Suppress pandas warnings
warnings.filterwarnings('ignore', category=pd.errors.PerformanceWarning)
warnings.filterwarnings('ignore', category=FutureWarning)

from app.validator import validate_rows
from app.deduplicator import find_duplicates
from app.ai_cleaner import ai_suggestions, call_llama
from app.data_quality_agent import DataQualityAgent
from fastapi.responses import JSONResponse, StreamingResponse

app = FastAPI()

# Global storage for the latest analyzed dataframe (in-memory for demo)
GLOBAL_DF = None

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5174",
        "http://localhost:5175",
        "http://127.0.0.1:5175",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["*"],
)

class ChatRequest(BaseModel):
    question: str

class ExportRequest(BaseModel):
    accepted_suggestions: Optional[List[Dict]] = None
    format: str = "csv"

app.mount("/ui", StaticFiles(directory="static", html=True), name="static")

@app.get("/")
def root():
    return RedirectResponse("/ui")

@app.get("/health")
def health_check():
    from app.ai_cleaner import get_llm_status
    return {
        "status": "healthy",
        "llm": get_llm_status(),
    }

@app.post("/analyze")
async def analyze(file: UploadFile = File(...)):
    try:
        filename = file.filename.lower()
        
        # Read file contents
        contents = await file.read()
        file_obj = BytesIO(contents)

        if filename.endswith(".csv"):
            df = pd.read_csv(file_obj)
        elif filename.endswith(".xlsx") or filename.endswith(".xls"):
            df = pd.read_excel(file_obj)
        else:
            return {"error": "Unsupported file format. Upload CSV or Excel (.xlsx, .xls)."}

        # Normalize column names to lowercase and strip whitespace
        df.columns = df.columns.astype(str).str.lower().str.strip()
        
        # Store for chat and export
        global GLOBAL_DF
        GLOBAL_DF = df

        # Use comprehensive data quality agent
        agent = DataQualityAgent(df)
        analysis_result = agent.analyze()

        # Get sample data (first 100 rows) for preview - Clean NaN values before JSON conversion
        sample_df = df.head(100).copy()
        sample_df = sample_df.fillna("")  # Replace NaN with empty string for JSON compatibility
        sample_data = sample_df.to_dict(orient="records")
        
        # Format response with comprehensive metrics
        return {
            "rows": analysis_result["metrics"]["total_rows"],
            "score": analysis_result["metrics"]["quality_score"],
            "quality_score": analysis_result["quality_score"],
            "completeness_score": analysis_result["completeness_score"],
            "validity_score": analysis_result["validity_score"],
            "uniqueness_score": analysis_result["uniqueness_score"],
            "consistency_score": analysis_result["consistency_score"],
            "quality_breakdown": analysis_result["quality_breakdown"],
            "risk_summary": {
                "high": analysis_result["metrics"]["high_priority_issues"],
                "medium": analysis_result["metrics"]["medium_priority_issues"],
                "low": analysis_result["metrics"]["low_priority_issues"],
                "clean": analysis_result["metrics"]["clean_rows"]
            },
            "issues": analysis_result["issues"],
            "duplicates": analysis_result["duplicates"],
            "suggestions": analysis_result["suggestions"],
            "metrics": analysis_result["metrics"],
            "sample_data": sample_data  # Add sample data for table preview
        }
    except Exception as e:
        import traceback
        import logging
        error_msg = str(e)
        logging.error(f"Error analyzing file: {error_msg}")
        logging.debug(traceback.format_exc())
        return {"error": f"Error processing file: {error_msg}. Please check the file format and try again."}

@app.post("/chat")
async def chat_with_data(request: ChatRequest):
    global GLOBAL_DF
    if GLOBAL_DF is None:
        return {"answer": "Please upload a file first so I can analyze it."}
    
    df = GLOBAL_DF
    question_lower = request.question.lower()
    
    # Handle specific queries directly
    try:
        # Count duplicates
        if "duplicate" in question_lower or "duplicates" in question_lower:
            duplicates = find_duplicates(df)
            count = len(duplicates)
            if "company" in question_lower and "company" in df.columns:
                answer = f"I found {count} duplicate company name pairs in your dataset."
            else:
                answer = f"I found {count} duplicate pairs in your dataset."
            return {"answer": answer}
        
        # Count rows
        if any(word in question_lower for word in ["how many rows", "count rows", "number of rows", "total rows"]):
            answer = f"Your dataset contains {len(df)} rows."
            return {"answer": answer}
        
        # List columns
        if any(word in question_lower for word in ["columns", "what columns", "column names", "what fields"]):
            columns_list = ", ".join(df.columns.tolist())
            answer = f"The dataset has the following columns: {columns_list}."
            return {"answer": answer}
        
        # Count issues/errors
        if any(word in question_lower for word in ["issues", "errors", "problems", "how many issues"]):
            issues = validate_rows(df)
            high_count = sum(1 for i in issues if i["severity"] == "HIGH")
            medium_count = sum(1 for i in issues if i["severity"] == "MEDIUM")
            answer = f"Found {high_count} high-priority issues and {medium_count} medium-priority issues (total: {len(issues)} issues)."
            return {"answer": answer}
        
        # Fallback to LLM for other questions
        columns = ", ".join(df.columns)
        row_count = len(df)
        sample_data = df.head(3).to_markdown(index=False)
        
        prompt = f"""
    You are a data assistant. Answer the user question based on the dataset summary below.
    
    Dataset Summary:
    - Rows: {row_count}
    - Columns: {columns}
    - Sample Data:
    {sample_data}
    
    User Question: {request.question}
    
    Answer (be concise):
    """
        
        answer = call_llama(prompt)
        
        # Check if LLM returned an error message
        if "Error:" in answer:
            # Provide fallback answer if LLM fails
            answer = f"I can help you analyze your dataset with {row_count} rows and columns: {columns}. Please rephrase your question or ask about duplicates, row counts, columns, or issues."
        
        return {"answer": answer}
        
    except Exception as e:
        return {"answer": f"I encountered an error: {str(e)}. Please try rephrasing your question."}

@app.post("/upload")
async def upload_file(file: UploadFile = File(...)):
    filename = file.filename.lower()
    
    # Read file contents
    contents = await file.read()
    file_obj = BytesIO(contents)
    
    if filename.endswith(".csv"):
        df = pd.read_csv(file_obj)
    elif filename.endswith(".xlsx"):
        df = pd.read_excel(file_obj)
    else:
        return {"error": "Unsupported file format. Upload CSV or Excel."}

    # Normalize column names to lowercase and strip whitespace
    df.columns = df.columns.astype(str).str.lower().str.strip()

    # Store for chat
    global GLOBAL_DF
    GLOBAL_DF = df
    
    return {"message": "File uploaded successfully", "rows": len(df)}


@app.post("/export")
async def export_cleaned_data(request: ExportRequest = None):
    """Export cleaned data after applying corrections"""
    global GLOBAL_DF
    if GLOBAL_DF is None:
        return {"error": "No data available. Please upload a file first."}
    
    df = GLOBAL_DF.copy()
    export_format = request.format if request else "csv"
    accepted_suggestions = request.accepted_suggestions if request else None
    
    # Apply corrections if provided
    if accepted_suggestions:
        agent = DataQualityAgent(df)
        df = agent.apply_corrections(accepted_suggestions)
    
    if export_format.lower() == "json":
        # Export as JSON - Clean NaN values before conversion
        export_df = df.copy()
        export_df = export_df.fillna("")  # Replace NaN with empty string for JSON compatibility
        json_data = export_df.to_dict(orient="records")
        return JSONResponse(content=json_data)
    else:
        # Export as CSV
        output = BytesIO()
        df.to_csv(output, index=False)
        output.seek(0)
        
        return StreamingResponse(
            iter([output.getvalue()]),
            media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=cleaned_data.csv"}
        )


@app.get("/qa-report")
async def get_qa_report():
    """Get comprehensive QA report"""
    global GLOBAL_DF
    if GLOBAL_DF is None:
        return {"error": "No data available. Please upload a file first."}
    
    df = GLOBAL_DF
    agent = DataQualityAgent(df)
    analysis_result = agent.analyze()
    
    # Generate comprehensive report
    report = {
        "summary": {
            "total_records": analysis_result["metrics"]["total_rows"],
            "quality_score": analysis_result["metrics"]["quality_score"],
            "clean_records": analysis_result["metrics"]["clean_rows"],
            "records_with_issues": analysis_result["metrics"]["rows_with_issues"],
            "duplicate_pairs": analysis_result["metrics"]["duplicate_pairs"],
            "suggestions_available": analysis_result["metrics"]["suggestions_count"]
        },
        "issue_breakdown": {
            "by_severity": {
                "high": analysis_result["metrics"]["high_priority_issues"],
                "medium": analysis_result["metrics"]["medium_priority_issues"],
                "low": analysis_result["metrics"]["low_priority_issues"]
            },
            "by_type": analysis_result["metrics"]["issue_types"],
            "detailed_issues": analysis_result["issues"]
        },
        "duplicates": analysis_result["duplicates"],
        "corrections_suggested": analysis_result["suggestions"]
    }
    
    return report
