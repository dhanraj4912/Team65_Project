import random
from datetime import date, datetime
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from typing import Optional

from database.db import get_db
from models.patient import Patient
from models.doctor import Doctor
from models.appointment import Appointment
from models.insurance_model import InsuranceRecord
from routers.auth import get_current_user

from pydantic import BaseModel
from typing import List, Optional
from models.doctor import Doctor 
from .auth import hash_password
import random



class DoctorCreate(BaseModel):
    full_name: str
    email: str
    specialization: str
    consultation_fee: float
    available_days: List[str]
    available_slots: List[str]
    rating: Optional[float] = 5.0



router = APIRouter(prefix="/api/admin", tags=["Admin"])


async def require_admin(current_user=Depends(get_current_user)):
    if current_user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Admin access required")
    return current_user


@router.get("/stats")
async def get_stats(
    _=Depends(require_admin),
    db: AsyncSession = Depends(get_db)
):
    total_patients    = await db.scalar(select(func.count(Patient.id)))
    total_doctors     = await db.scalar(select(func.count(Doctor.id)))
    total_appointments = await db.scalar(select(func.count(Appointment.id)))
    pending_appointments = await db.scalar(
        select(func.count(Appointment.id)).where(Appointment.status == "pending")
    )
    pending_insurance = await db.scalar(
        select(func.count(InsuranceRecord.id)).where(InsuranceRecord.status == "pending")
    )
    approved_insurance = await db.scalar(
        select(func.count(InsuranceRecord.id)).where(InsuranceRecord.status == "approved")
    )

    return {
        "total_patients":        total_patients or 0,
        "total_doctors":         total_doctors or 0,
        "total_appointments":    total_appointments or 0,
        "pending_appointments":  pending_appointments or 0,
        "pending_insurance":     pending_insurance or 0,
        "approved_insurance":    approved_insurance or 0,
    }


@router.get("/patients")
async def get_all_patients(_=Depends(require_admin), db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Patient))
    patients = result.scalars().all()
    return [
        {
            "id":            p.id,
            "patient_id":    p.patient_id,
            "full_name":     p.full_name,
            "email":         p.email,
            "phone":         p.phone,
            "date_of_birth": str(p.date_of_birth) if p.date_of_birth else None,
            "blood_group":   p.blood_group,
            "role":          p.role,
        }
        for p in patients
    ]


@router.post("/patients")
async def create_patient(data: dict, _=Depends(require_admin), db: AsyncSession = Depends(get_db)):
    patient = Patient(
        patient_id=f"PAT-{random.randint(10000, 99999)}",
        full_name=data["full_name"],
        email=data.get("email", ""),
        phone=data.get("phone", ""),
        password_hash=hash_password(data.get("password", "patient123")),
        date_of_birth=date.fromisoformat(data["date_of_birth"]) if data.get("date_of_birth") else None,
        blood_group=data.get("blood_group", ""),
        role="patient",
    )
    db.add(patient)
    await db.commit()
    await db.refresh(patient)
    return {"success": True, "patient_id": patient.patient_id, "id": patient.id}


@router.delete("/patients/{patient_id}")
async def delete_patient(patient_id: int, _=Depends(require_admin), db: AsyncSession = Depends(get_db)):
    patient = await db.get(Patient, patient_id)
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    await db.delete(patient)
    await db.commit()
    return {"success": True}


@router.get("/doctors")
async def get_all_doctors(_=Depends(require_admin), db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Doctor))
    doctors = result.scalars().all()
    return [
        {
            "id":               d.id,
            "doctor_id":        d.doctor_id,
            "full_name":        d.full_name,
            "specialization":   d.specialization,
            "available_days":   d.available_days,
            "available_slots":  d.available_slots,
            "consultation_fee": d.consultation_fee,
            "rating":           d.rating,
        }
        for d in doctors
    ]


@router.post("/doctors")
async def create_doctor(data: dict, _=Depends(require_admin), db: AsyncSession = Depends(get_db)):
    doctor = Doctor(
        doctor_id=f"DOC-{random.randint(10000, 99999)}",
        full_name=data["full_name"],
        specialization=data.get("specialization", "General Physician"),
        available_days=data.get("available_days", []),
        available_slots=data.get("available_slots", []),
        consultation_fee=data.get("consultation_fee", 0),
        rating=data.get("rating", 5.0),
    )
    db.add(doctor)
    await db.commit()
    await db.refresh(doctor)
    return {"success": True, "doctor_id": doctor.doctor_id, "id": doctor.id}


@router.delete("/doctors/{doctor_id}")
async def delete_doctor(doctor_id: int, _=Depends(require_admin), db: AsyncSession = Depends(get_db)):
    doctor = await db.get(Doctor, doctor_id)
    if not doctor:
        raise HTTPException(status_code=404, detail="Doctor not found")
    await db.delete(doctor)
    await db.commit()
    return {"success": True}


@router.get("/appointments")
async def get_all_appointments(_=Depends(require_admin), db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Appointment))
    appointments = result.scalars().all()

    output = []
    for a in appointments:
        patient = await db.get(Patient, a.patient_id)
        doctor  = await db.get(Doctor,  a.doctor_id)
        output.append({
            "id":                   a.id,
            "appointment_id":       a.appointment_id,
            "patient_name":         patient.full_name if patient else "Unknown",
            "doctor_name":          doctor.full_name  if doctor  else "Unknown",
            "doctor_specialization": doctor.specialization if doctor else "",
            "appointment_date":     str(a.appointment_date),
            "appointment_time":     a.appointment_time,
            "reason":               a.reason,
            "status":               a.status,
            "insurance_used":       a.insurance_used,
        })
    return output


@router.patch("/appointments/{appointment_id}/status")
async def update_appointment_status(
    appointment_id: int,
    data: dict,
    _=Depends(require_admin),
    db: AsyncSession = Depends(get_db)
):
    appointment = await db.get(Appointment, appointment_id)
    if not appointment:
        raise HTTPException(status_code=404, detail="Appointment not found")

    new_status = data.get("status")
    if new_status not in ["pending", "confirmed", "cancelled", "completed"]:
        raise HTTPException(status_code=400, detail="Invalid status value")

    appointment.status = new_status
    await db.commit()
    return {"success": True, "status": appointment.status}


@router.delete("/appointments/{appointment_id}")
async def delete_appointment(
    appointment_id: int,
    _=Depends(require_admin),
    db: AsyncSession = Depends(get_db)
):
    appointment = await db.get(Appointment, appointment_id)
    if not appointment:
        raise HTTPException(status_code=404, detail="Appointment not found")
    await db.delete(appointment)
    await db.commit()
    return {"success": True}



def _insurance_dict(r: InsuranceRecord, patient_name: str) -> dict:
    """Shared serializer for insurance records."""
    return {
        "id":                     r.id,
        "insurance_id":           r.insurance_id,
        "patient_id":             r.patient_id,
        "patient_name":           patient_name,
        "provider":               r.provider_name,
        "policy_number":          r.policy_number,
        "plan":                   r.plan_name,
        "sum_insured":            r.sum_insured,
        "premium_amount":         r.premium_amount,
        "coverage_start":         str(r.coverage_start),
        "coverage_end":           str(r.coverage_end),
        "covers_hospitalization": r.covers_hospitalization,
        "covers_outpatient":      r.covers_outpatient,
        "is_active":              r.is_active,
        "status":                 r.status,
        "rejection_reason":       getattr(r, "rejection_reason", None),
        "created_at":             str(r.created_at) if hasattr(r, "created_at") and r.created_at else None,
    }


@router.get("/insurance/pending")
async def get_pending_insurance(current_user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(InsuranceRecord).where(InsuranceRecord.status == "pending")
    )
    records = result.scalars().all()
    return [
        {
            "id": r.id,
            "insurance_id": r.insurance_id,
            "patient_id": r.patient_id,
            "provider": r.provider_name,
            "policy_number": r.policy_number,
            "plan": r.plan_name,
            "sum_insured": r.sum_insured,
            "coverage_start": str(r.coverage_start),
            "coverage_end": str(r.coverage_end),
            "status": r.status
        } for r in records
    ]



@router.get("/insurance/all")
async def get_all_insurance(
    status: Optional[str] = None,   
    _=Depends(require_admin),
    db: AsyncSession = Depends(get_db)
):
    query = select(InsuranceRecord)
    if status:
        query = query.where(InsuranceRecord.status == status)

    result = await db.execute(query)
    records = result.scalars().all()
    output = []
    for r in records:
        patient = await db.get(Patient, r.patient_id)
        output.append(_insurance_dict(r, patient.full_name if patient else "Unknown"))
    return output


@router.get("/insurance/{record_id}")
async def get_insurance_detail(
    record_id: int,
    _=Depends(require_admin),
    db: AsyncSession = Depends(get_db)
):
    record = await db.get(InsuranceRecord, record_id)
    if not record:
        raise HTTPException(status_code=404, detail="Insurance record not found")
    patient = await db.get(Patient, record.patient_id)
    return _insurance_dict(record, patient.full_name if patient else "Unknown")


@router.patch("/insurance/{record_id}/review")
async def review_insurance(
    record_id: int,
    data: dict,
    _=Depends(require_admin),
    db: AsyncSession = Depends(get_db)
):
    """
    Body: { "action": "approve" | "reject", "reason": "optional text" }
    """
    record = await db.get(InsuranceRecord, record_id)
    if not record:
        raise HTTPException(status_code=404, detail="Insurance record not found")

    if record.status != "pending":
        raise HTTPException(
            status_code=400,
            detail=f"Cannot review — record is already '{record.status}'"
        )

    action = data.get("action")
    if action == "approve":
        record.status    = "approved"
        record.is_active = True
        record.rejection_reason = None
    elif action == "reject":
        reason = data.get("reason", "").strip()
        if not reason:
            raise HTTPException(status_code=400, detail="Rejection reason is required")
        record.status           = "rejected"
        record.is_active        = False
        record.rejection_reason = reason
    else:
        raise HTTPException(status_code=400, detail="action must be 'approve' or 'reject'")

    await db.commit()
    await db.refresh(record)
    return {
        "success":  True,
        "status":   record.status,
        "is_active": record.is_active,
    }


@router.post("/doctors/add")
async def add_doctor(data: DoctorCreate, db: AsyncSession = Depends(get_db)):
    from models.doctor import Doctor
    import random

    existing = await db.execute(select(Doctor).where(Doctor.email == data.email))
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Email already registered")

    doctor = Doctor(
        doctor_id=f"DOC-{random.randint(1000, 9999)}",
        full_name=data.full_name,
        email=data.email,
        specialization=data.specialization,
        consultation_fee=data.consultation_fee,
        available_days=data.available_days,
        available_slots=data.available_slots,
        rating=data.rating,
    )
    db.add(doctor)
    await db.commit()
    await db.refresh(doctor)
    return {"success": True, "doctor_id": doctor.doctor_id, "name": doctor.full_name}