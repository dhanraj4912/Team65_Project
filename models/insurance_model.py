from sqlalchemy import Column, Integer, String, Float, Date, Boolean, ForeignKey
from database.db import Base
import datetime
from sqlalchemy import DateTime

class InsuranceRecord(Base):
    __tablename__ = "insurance_records"

    id = Column(Integer, primary_key=True, index=True)
    insurance_id = Column(String, unique=True, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"))
    provider_name = Column(String)
    policy_number = Column(String)
    plan_name = Column(String)
    sum_insured = Column(Float)
    premium_amount = Column(Float, nullable=True)
    coverage_start = Column(Date)
    coverage_end = Column(Date)
    covers_hospitalization = Column(Boolean, default=True)
    covers_outpatient = Column(Boolean, default=True)
    is_active = Column(Boolean, default=False)   
    status = Column(String, default="pending")   
    rejection_reason = Column(String, nullable=True)  
    created_at = Column(DateTime, default=datetime.datetime.utcnow)