from datetime import datetime
from typing import Literal
import calendar
import math

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
import uvicorn

APP_NAME = "SOLARWISE Odisha"
# Transparent baseline assumptions for a prototype, not an official tariff or site survey.
BASE_PEAK_SUN_HOURS = 4.2
PERFORMANCE_RATIO = 0.78
DEFAULT_EXPORT_RATE = 3.00  # INR/kWh; illustrative only. Replace with applicable DISCOM rules.

MONTH_FACTORS = {
    1: 1.08, 2: 1.10, 3: 1.12, 4: 1.08,
    5: 0.98, 6: 0.82, 7: 0.76, 8: 0.80,
    9: 0.86, 10: 0.98, 11: 1.04, 12: 1.06,
}

app = FastAPI(
    title="SOLARWISE Odisha API",
    description="A transparent rooftop-solar generation and savings estimation API.",
    version="1.0.0",
)


class SolarRequest(BaseModel):
    location: str = Field(default="Bhubaneswar", min_length=2, max_length=80)
    capacity_kw: float = Field(ge=0.5, le=20, description="Installed rooftop solar capacity in kW")
    monthly_consumption: float = Field(gt=0, le=10000, description="Household consumption in kWh/month")
    tariff: float = Field(gt=0, le=100, description="Retail electricity tariff in INR/kWh")
    month: int = Field(default_factory=lambda: datetime.now().month, ge=1, le=12)
    self_consumption_pct: float = Field(default=65, ge=0, le=100)
    export_rate: float = Field(default=DEFAULT_EXPORT_RATE, ge=0, le=100)


def estimate_generation(capacity_kw: float, month: int) -> float:
    days = calendar.monthrange(2026, month)[1]
    raw = capacity_kw * BASE_PEAK_SUN_HOURS * days * PERFORMANCE_RATIO
    return round(raw * MONTH_FACTORS[month], 1)


def calculate(payload: SolarRequest) -> dict:
    generation = estimate_generation(payload.capacity_kw, payload.month)
    used_pct = payload.self_consumption_pct / 100
    solar_used = min(generation * used_pct, payload.monthly_consumption)
    export_units = max(generation - solar_used, 0)
    grid_units_after_solar = max(payload.monthly_consumption - solar_used, 0)

    avoided_bill = solar_used * payload.tariff
    export_credit = export_units * payload.export_rate
    estimated_savings = avoided_bill + export_credit

    # Simple estimate of the bill remaining for imported units.
    remaining_bill = grid_units_after_solar * payload.tariff
    suitability = min(100, max(0, round(
        50 + min(generation / max(payload.monthly_consumption, 1), 1.5) * 20
        - max(generation / max(payload.monthly_consumption, 1) - 1.5, 0) * 15
    )))

    return {
        "location": payload.location,
        "month": calendar.month_name[payload.month],
        "capacity_kw": payload.capacity_kw,
        "estimated_generation_kwh": generation,
        "household_consumption_kwh": payload.monthly_consumption,
        "solar_used_on_site_kwh": round(solar_used, 1),
        "estimated_export_kwh": round(export_units, 1),
        "estimated_grid_import_kwh": round(grid_units_after_solar, 1),
        "estimated_bill_savings_inr": round(estimated_savings, 2),
        "estimated_remaining_energy_bill_inr": round(remaining_bill, 2),
        "suitability_score": suitability,
        "assumptions": {
            "peak_sun_hours_per_day": BASE_PEAK_SUN_HOURS,
            "performance_ratio": PERFORMANCE_RATIO,
            "self_consumption_percent": payload.self_consumption_pct,
            "export_rate_inr_per_kwh": payload.export_rate,
            "seasonal_factor": MONTH_FACTORS[payload.month],
        },
        "model_note": (
            "Transparent baseline estimate, not a trained ML prediction. "
            "Actual output depends on roof direction, shading, weather, equipment, "
            "metering rules and the consumer's DISCOM tariff."
        ),
    }


@app.get("/api/health")
def health():
    return {"status": "ok", "application": APP_NAME, "version": "1.0.0"}


@app.post("/api/predict")
def predict(payload: SolarRequest):
    return calculate(payload)


@app.post("/api/compare")
def compare(payload: SolarRequest):
    results = []
    for capacity in (1, 2, 3, 4, 5, 6):
        candidate = payload.model_copy(update={"capacity_kw": float(capacity)})
        result = calculate(candidate)
        results.append({
            "capacity_kw": capacity,
            "generation_kwh": result["estimated_generation_kwh"],
            "export_kwh": result["estimated_export_kwh"],
            "estimated_savings_inr": result["estimated_bill_savings_inr"],
        })
    return {"location": payload.location, "month": calendar.month_name[payload.month], "comparison": results}


@app.get("/", response_class=HTMLResponse)
def home():
    return HTML