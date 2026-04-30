# backend/routers/patient_portal.py
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from database.db import get_db
from models.appointment import Appointment
from models.insurance_model import InsuranceRecord
from models.doctor import Doctor
from schemas.appointment import AppointmentCreate
from datetime import date
import random
from datetime import date
from pydantic import BaseModel
from typing import Optional
from routers.auth import get_current_user

router = APIRouter()

def gen_id():
    return f"APT-{random.randint(100000, 999999)}"


class InsuranceRequest(BaseModel):
    patient_id: int
    provider_name: str
    policy_number: str
    plan_name: str
    sum_insured: float
    premium_amount: Optional[float] = None
    coverage_start: date   # ← date type, not str
    coverage_end: date     # ← date type, not str
    covers_hospitalization: bool = True
    covers_outpatient: bool = True

@router.get("/my-appointments")
async def my_appointments(patient_id: int, db: AsyncSession = Depends(get_db)):
    print(f"📋 Fetching appointments for patient_id={patient_id}")
    result = await db.execute(
        select(Appointment).where(Appointment.patient_id == patient_id)
    )
    appointments = result.scalars().all()
    print(f"📋 Found {len(appointments)} appointments")
  
    for a in appointments:
        print(f"   → {a.appointment_id} | patient_id={a.patient_id} | doctor_id={a.doctor_id} | {a.appointment_date}")
    return appointments

@router.get("/my-insurance")
async def my_insurance(patient_id: int, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(InsuranceRecord).where(InsuranceRecord.patient_id == patient_id)
    )
    records = result.scalars().all()
    return [
        {
            "insurance_id": r.insurance_id,
            "provider_name": r.provider_name,
            "policy_number": r.policy_number,
            "plan_name": r.plan_name,
            "sum_insured": r.sum_insured,
            "coverage_start": str(r.coverage_start),
            "coverage_end": str(r.coverage_end),
            "status": r.status,              # ← pending / approved / rejected
            "is_active": r.is_active,
            "rejection_reason": r.rejection_reason
        }
        for r in records
    ]

@router.get("/available-slots")
async def get_available_slots(
    doctor_id: int,
    appointment_date: str,
    db: AsyncSession = Depends(get_db)
):
    from models.doctor import Doctor
    from models.appointment import Appointment
    from datetime import date as date_type
    
    doctor = await db.get(Doctor, doctor_id)
    if not doctor:
        raise HTTPException(status_code=404, detail="Doctor not found")
    
    appt_date = date_type.fromisoformat(appointment_date)
    day = appt_date.strftime("%A")  # e.g. "Tuesday"
    
    # Check if doctor works that day
    if day not in (doctor.available_days or []):
        return {"slots": [], "message": f"Doctor not available on {day}"}
    
    # Get already booked slots
    booked = await db.execute(
        select(Appointment.appointment_time).where(
            Appointment.doctor_id == doctor_id,
            Appointment.appointment_date == appt_date,
            Appointment.status != "cancelled"
        )
    )
    booked_set = {r[0] for r in booked.all()}
    
    free = [s for s in (doctor.available_slots or []) if s not in booked_set]
    
    return {
        "doctor": doctor.full_name,
        "date": appointment_date,
        "day": day,
        "slots": free
    }

@router.post("/book-appointment", status_code=201)
async def book_appointment(data: AppointmentCreate, db: AsyncSession = Depends(get_db)):
    existing = await db.execute(
        select(Appointment).where(
            Appointment.doctor_id == data.doctor_id,
            Appointment.appointment_date == data.appointment_date,
            Appointment.appointment_time == data.appointment_time,
            Appointment.status != "cancelled"
        )
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Slot already booked")
    appt = Appointment(**data.model_dump(), appointment_id=gen_id(), status="pending")
    db.add(appt)
    await db.commit()
    await db.refresh(appt)
    return appt

@router.post("/add-insurance")
async def add_insurance(
    data: InsuranceRequest,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.get("role") != "patient":
        raise HTTPException(status_code=403, detail="Only patients can submit insurance requests")

    if current_user.get("id") != data.patient_id:
        raise HTTPException(status_code=400, detail="Patient ID must match the authenticated user")

    
    record = InsuranceRecord(
        insurance_id=f"INS-{random.randint(100000, 999999)}",
        patient_id=data.patient_id,
        provider_name=data.provider_name,
        policy_number=data.policy_number,
        plan_name=data.plan_name,
        sum_insured=data.sum_insured,
        premium_amount=data.premium_amount,

        coverage_start=data.coverage_start,
        coverage_end=data.coverage_end,

        covers_hospitalization=data.covers_hospitalization,
        covers_outpatient=data.covers_outpatient,
        is_active=False,
        status="pending"
    )
    db.add(record)
    await db.commit()
    await db.refresh(record)
    return {
        "message": "Insurance request submitted and is pending admin review.",
        "insurance_id": record.insurance_id,
        "status": record.status,
        "is_active": record.is_active,
    }



@router.post("/cancel-appointment")
async def cancel_appointment(
    appointment_id: str,
    patient_id: int,
    db: AsyncSession = Depends(get_db)
):
    result = await db.execute(
        select(Appointment).where(
            Appointment.appointment_id == appointment_id,
            Appointment.patient_id == patient_id
        )
    )
    appt = result.scalar_one_or_none()
    
    if not appt:
        raise HTTPException(status_code=404, detail="Appointment not found")
    if appt.status == "cancelled":
        raise HTTPException(status_code=400, detail="Already cancelled")
    
    appt.status = "cancelled"
    await db.commit()
    return {"success": True, "message": f"Appointment {appointment_id} cancelled"}