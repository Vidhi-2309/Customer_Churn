"""FastAPI app. Start with:  uvicorn main:app --reload"""
import io
import os
from pathlib import Path
from typing import Literal, Optional

# small requests run faster on one thread; must be set before scikit-learn loads
os.environ.setdefault("OMP_NUM_THREADS", "1")

import pandas as pd
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import advisor
import model

STATIC = Path(__file__).parent / "static"
MAX_UPLOAD = 5_000_000

YesNo = Literal["Yes", "No"]
NetAddon = Literal["Yes", "No", "No internet service"]


class Customer(BaseModel):
    SeniorCitizen: Literal[0, 1] = 0
    Partner: YesNo = "No"
    Dependents: YesNo = "No"
    tenure: int = Field(12, ge=0, le=100)
    PhoneService: YesNo = "Yes"
    MultipleLines: Literal["Yes", "No", "No phone service"] = "No"
    InternetService: Literal["DSL", "Fiber optic", "No"] = "Fiber optic"
    OnlineSecurity: NetAddon = "No"
    OnlineBackup: NetAddon = "No"
    DeviceProtection: NetAddon = "No"
    TechSupport: NetAddon = "No"
    StreamingTV: NetAddon = "No"
    StreamingMovies: NetAddon = "No"
    Contract: Literal["Month-to-month", "One year", "Two year"] = "Month-to-month"
    PaperlessBilling: YesNo = "Yes"
    PaymentMethod: Literal["Electronic check", "Mailed check", "Bank transfer (automatic)",
                           "Credit card (automatic)"] = "Electronic check"
    MonthlyCharges: float = Field(70.0, ge=0, le=500)
    TotalCharges: Optional[float] = Field(None, ge=0)


app = FastAPI(title="ChurnSense API", version="1.0")
bundle = model.load()
INSIGHTS = model.insights()


def to_row(customer: Customer) -> dict:
    row = customer.model_dump()
    if row["TotalCharges"] is None:
        row["TotalCharges"] = row["tenure"] * row["MonthlyCharges"]
    return row


def risk_label(p: float) -> str:
    if p >= max(0.6, bundle["threshold"]):
        return "High"
    return "Medium" if p >= bundle["threshold"] else "Low"


def score(row: dict) -> dict:
    p = float(model.predict(bundle, pd.DataFrame([row]))[0])
    return {"probability": p, "risk": risk_label(p), "will_churn": p >= bundle["threshold"],
            "drivers": model.explain(bundle, row)}


def what_if(row: dict, base: float) -> list:
    """Re-score the customer with one retention change at a time."""
    options = []
    if row["Contract"] == "Month-to-month":
        options.append(("Move to a one-year contract", {"Contract": "One year"}))
    if row["Contract"] != "Two year":
        options.append(("Move to a two-year contract", {"Contract": "Two year"}))
    if row["InternetService"] != "No":
        if row["TechSupport"] == "No":
            options.append(("Add tech support", {"TechSupport": "Yes"}))
        if row["OnlineSecurity"] == "No":
            options.append(("Add online security", {"OnlineSecurity": "Yes"}))
    if "automatic" not in row["PaymentMethod"]:
        options.append(("Switch to automatic card payment", {"PaymentMethod": "Credit card (automatic)"}))
    if row["MonthlyCharges"] > 30:
        options.append(("Lower monthly bill by 10%", {"MonthlyCharges": round(row["MonthlyCharges"] * 0.9, 2)}))
    if not options:
        return []
    probs = model.predict(bundle, pd.DataFrame([{**row, **change} for _, change in options]))
    found = [{"label": label, "probability": float(p), "delta": float(p - base), "change": change}
             for (label, change), p in zip(options, probs) if p < base - 0.005]
    return sorted(found, key=lambda a: a["delta"])


@app.get("/")
def home():
    return FileResponse(STATIC / "index.html")


@app.get("/api/meta")
def meta():
    return {"metrics": bundle["metrics"], "insights": INSIGHTS}


@app.post("/api/predict")
def predict(customer: Customer):
    row = to_row(customer)
    result = score(row)
    result["actions"] = what_if(row, result["probability"])
    curve_rows = [{**row, "tenure": t, "TotalCharges": t * row["MonthlyCharges"]} for t in range(0, 73, 3)]
    probs = model.predict(bundle, pd.DataFrame(curve_rows))
    result["curve"] = [{"tenure": r["tenure"], "probability": float(p)} for r, p in zip(curve_rows, probs)]
    return result


@app.post("/api/advice")
def advice(customer: Customer):
    row = to_row(customer)
    result = score(row)
    return advisor.advise(row, result, what_if(row, result["probability"]))


@app.post("/api/batch")
async def batch(request: Request):
    """Score a CSV sent as the raw request body."""
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > MAX_UPLOAD:
            raise HTTPException(413, "File is larger than 5 MB")
    try:
        df = pd.read_csv(io.BytesIO(bytes(body)))
    except Exception:
        raise HTTPException(400, "Could not read this file as CSV")
    missing = [c for c in model.FEATURES if c not in df.columns]
    if missing:
        raise HTTPException(400, "Missing columns: " + ", ".join(missing))

    df["TotalCharges"] = pd.to_numeric(df["TotalCharges"], errors="coerce")
    rows, ids, skipped = [], [], 0
    for i, record in enumerate(df.to_dict("records")):
        try:
            clean = {k: record[k] for k in model.FEATURES}
            if pd.isna(clean["TotalCharges"]):
                clean["TotalCharges"] = None
            rows.append(to_row(Customer(**clean)))
            ids.append(str(record.get("customerID", f"row {i + 1}")))
        except ValueError:
            skipped += 1
    if not rows:
        raise HTTPException(400, "No valid rows found. Check the column values.")

    probs = model.predict(bundle, pd.DataFrame(rows))
    out = [{"id": i, "probability": float(p), "risk": risk_label(p), "contract": r["Contract"],
            "tenure": r["tenure"], "monthly": r["MonthlyCharges"]}
           for i, r, p in zip(ids, rows, probs)]
    out.sort(key=lambda x: -x["probability"])
    counts = {level: sum(x["risk"] == level for x in out) for level in ("High", "Medium", "Low")}
    at_risk = sum(x["monthly"] for x in out if x["risk"] != "Low")
    return {"total": len(out), "skipped": skipped, "counts": counts, "revenue_at_risk": at_risk, "rows": out}


app.mount("/static", StaticFiles(directory=STATIC), name="static")
