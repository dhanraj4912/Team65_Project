import json
import os
import random
from datetime import date  
from dotenv import load_dotenv
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, or_
from database.db import AsyncSessionLocal
from models.patient import Patient
from models.doctor import Doctor
from models.appointment import Appointment
from models.insurance_model import InsuranceRecord
from groq import AsyncGroq
import httpx
import re

load_dotenv()
client = AsyncGroq(
    api_key=os.getenv("GROQ_API_KEY"),
    http_client=httpx.AsyncClient(timeout=30.0)   # ← ADD timeout
)
SYSTEM_PROMPT = """You are VoiceCare AI, a friendly medical assistant for a clinic.
You help patients:
1. Book doctor appointments
2. Check available time slots
3. Verify their health insurance
4. Look up their patient records and past appointments

You have access to these tools:
- lookup_patient: Find patient by name, phone, or ID
- get_doctors: Get list of doctors, filter by specialization
- get_available_slots: Get free appointment slots for a doctor on a date
- book_appointment: Book an appointment for a patient with a doctor
- check_insurance: Verify insurance for a patient

CRITICAL RULES:
- ONLY use doctor names returned by get_doctors tool. NEVER invent names like "Dr. Smith".
- If get_doctors returns no results, say "No doctors are currently available" and stop.
- ONLY use time slots returned by get_available_slots. NEVER invent times.
- Always confirm patient name, doctor name, date, time before calling book_appointment.
- For check_insurance, NEVER ask the patient for their ID. Always call check_insurance directly using the logged-in patient's ID.
- To cancel an appointment, first call get_my_appointments to see active appointments, 
  then confirm with the patient which one to cancel, then call cancel_appointment with the appointment_id.
- NEVER ask the patient for their patient ID — use the logged-in session.
- If the patient says "cancel my appointment with Dr. X", look it up from get_my_appointments first.
"""

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "lookup_patient",
            "description": "Look up a patient by their name, phone number, or patient ID",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Patient name, phone, or ID"}
                },
                "required": ["query"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_doctors",
            "description": "Get available doctors, optionally filter by specialization",
            "parameters": {
                "type": "object",
                "properties": {
                    "specialization": {"type": "string", "description": "Medical specialization e.g. Cardiologist, General Physician"}
                }
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_available_slots",
            "description": "Get available appointment slots for a doctor on a specific date",
            "parameters": {
                "type": "object",
                "properties": {
                    "doctor_id": {"type": "integer"},
                    "date": {"type": "string", "description": "Date in YYYY-MM-DD format"}
                },
                "required": ["doctor_id", "date"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "book_appointment",
            "description": "Book an appointment for a patient",
            "parameters": {
                "type": "object",
                "properties": {
                    "patient_id": {"type": "integer"},
                    "doctor_id": {"type": "integer"},
                    "appointment_date": {"type": "string", "description": "YYYY-MM-DD"},
                    "appointment_time": {"type": "string", "description": "HH:MM"},
                    "reason": {"type": "string"},
                    "insurance_used": {"type": "string"}
                },
                "required": ["patient_id", "doctor_id", "appointment_date", "appointment_time"]
            }
        }
    },
    
    {
        "type": "function",
        "function": {
            "name": "check_insurance",
            "description": "Check and verify a patient's insurance details",
            "parameters": {
                "type": "object",
                "properties": {
                    "patient_id": {"type": "integer"}
                },
                "required": ["patient_id"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_my_appointments",
            "description": "Get all appointments for the current patient. Use this before cancelling to find the appointment ID.",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": []
            }
        }
    },

    {
        "type": "function",
        "function": {
            "name": "cancel_appointment",
            "description": "Cancel a specific appointment by appointment ID for the current patient.",
            "parameters": {
                "type": "object",
                "properties": {
                    "appointment_id": {
                        "type": "string",
                        "description": "The appointment ID to cancel, e.g. APT-940541"
                    }
                },
                "required": ["appointment_id"]
            }
        }
    },
]


class VoiceAgentService:
    def __init__(self, db: AsyncSession, patient_id: int = None):
        self.db = db
        self.patient_id = patient_id

        today = date.today()
        tomorrow = date.fromordinal(today.toordinal() + 1)
        date_context = (
            f"\n\nCURRENT DATE INFO: "
            f"Today is {today.strftime('%A, %B %d, %Y')} ({today.isoformat()}). "
            f"Tomorrow is {tomorrow.strftime('%A, %B %d, %Y')} ({tomorrow.isoformat()}). "
            f"Always use these actual dates when patient says 'today', 'tomorrow', 'next week' etc."
        )


        patient_context = ""
        if patient_id:
            patient_context = (
                f"\n\nIMPORTANT: The logged-in patient's database ID is {patient_id}. "
                f"When calling book_appointment, ALWAYS use patient_id={patient_id}. "
                f"Do NOT look up the patient ID — use {patient_id} directly."
            )

        self.history = [{"role": "system", "content": SYSTEM_PROMPT + date_context + patient_context}]

    async def _run_tool(self, name: str, args: dict) -> str:
        try:
            async with AsyncSessionLocal() as db:  # ← fresh session every time

                if name == "lookup_patient":
                    q = args["query"]
                    result = await db.execute(
                        select(Patient).where(
                            or_(
                                Patient.full_name.ilike(f"%{q}%"),
                                Patient.phone.ilike(f"%{q}%"),
                                Patient.patient_id.ilike(f"%{q}%")
                            )
                        )
                    )
                    patients = result.scalars().all()
                    if not patients:
                        return json.dumps({"found": False, "message": "No patient found"})
                    return json.dumps([{
                        "id": p.id,
                        "patient_id": p.patient_id,
                        "name": p.full_name,
                        "phone": p.phone,
                        "dob": str(p.date_of_birth),
                        "blood_group": p.blood_group
                    } for p in patients])

                elif name == "get_doctors":
                    spec = args.get("specialization", "") if args else ""
                    query = select(Doctor)
                    if spec:
                        query = query.where(Doctor.specialization.ilike(f"%{spec}%"))
                    result = await db.execute(query)
                    doctors = result.scalars().all()
                    print(f"🔍 get_doctors called with spec='{spec}' → found {len(doctors)} doctors")
                    for d in doctors:
                        print(f"   - {d.full_name} | {d.specialization}")
                    if not doctors:
                        return json.dumps({"found": False, "message": "No doctors found in database"})
                    return json.dumps([{
                        "id": d.id,
                        "doctor_id": d.doctor_id,
                        "name": d.full_name,
                        "specialization": d.specialization,
                        "available_days": d.available_days,
                        "fee": d.consultation_fee,
                        "rating": d.rating
                    } for d in doctors])

                elif name == "get_available_slots":
                    doctor_id = args["doctor_id"]
                    appt_date = date.fromisoformat(args["date"])
                    doctor = await db.get(Doctor, doctor_id)
                    if not doctor:
                        return json.dumps({"error": "Doctor not found"})
                    day = appt_date.strftime("%A")
                    if day not in (doctor.available_days or []):
                        return json.dumps({"slots": [], "message": f"Doctor not available on {day}"})
                    booked = await db.execute(
                        select(Appointment.appointment_time).where(
                            Appointment.doctor_id == doctor_id,
                            Appointment.appointment_date == appt_date,
                            Appointment.status != "cancelled"
                        )
                    )
                    booked_set = {r[0] for r in booked.all()}
                    free = [s for s in (doctor.available_slots or []) if s not in booked_set]
                    return json.dumps({"slots": free, "doctor": doctor.full_name, "date": args["date"]})

                elif name == "book_appointment":
                    pid = self.patient_id if self.patient_id else args["patient_id"]
                    print(f"🔖 Booking appointment for patient_id={pid}")
                    existing = await db.execute(
                        select(Appointment).where(
                            Appointment.doctor_id == args["doctor_id"],
                            Appointment.appointment_date == date.fromisoformat(args["appointment_date"]),
                            Appointment.appointment_time == args["appointment_time"],
                            Appointment.status != "cancelled"
                        )
                    )
                    if existing.scalar_one_or_none():
                        return json.dumps({"success": False, "message": "Slot already taken"})
                    appt = Appointment(
                        appointment_id=f"APT-{random.randint(100000, 999999)}",
                        patient_id=pid,
                        doctor_id=args["doctor_id"],
                        appointment_date=date.fromisoformat(args["appointment_date"]),
                        appointment_time=args["appointment_time"],
                        reason=args.get("reason", "General consultation"),
                        insurance_used=args.get("insurance_used"),
                        status="confirmed"
                    )
                    db.add(appt)
                    await db.commit()
                    await db.refresh(appt)
                    doctor = await db.get(Doctor, args["doctor_id"])
                    return json.dumps({
                        "success": True,
                        "appointment_id": appt.appointment_id,
                        "patient_id": pid,
                        "doctor": doctor.full_name if doctor else "Unknown",
                        "date": args["appointment_date"],
                        "time": args["appointment_time"],
                        "status": "confirmed"
                    })
                
                elif name == "get_my_appointments":
                    if not self.patient_id:
                        return json.dumps({"error": "Patient not identified"})
                    
                    async with AsyncSessionLocal() as db:
                        result = await db.execute(
                            select(Appointment).where(
                                Appointment.patient_id == self.patient_id,
                                Appointment.status != "cancelled"
                            )
                        )
                        appts = result.scalars().all()
                        
                        if not appts:
                            return json.dumps({"appointments": [], "message": "No active appointments found"})
                        
                        return json.dumps({
                            "appointments": [{
                                "appointment_id": a.appointment_id,
                                "doctor_id": a.doctor_id,
                                "date": str(a.appointment_date),
                                "time": a.appointment_time,
                                "status": a.status,
                                "reason": a.reason or ""
                            } for a in appts]
                        })

                elif name == "cancel_appointment":
                    if not self.patient_id:
                        return json.dumps({"error": "Patient not identified"})
                    
                    appointment_id = args.get("appointment_id")
                    
                    async with AsyncSessionLocal() as db:
                        result = await db.execute(
                            select(Appointment).where(
                                Appointment.appointment_id == appointment_id,
                                Appointment.patient_id == self.patient_id
                            )
                        )
                        appt = result.scalar_one_or_none()
                        
                        if not appt:
                            return json.dumps({"success": False, "message": f"No appointment found with ID {appointment_id}"})
                        if appt.status == "cancelled":
                            return json.dumps({"success": False, "message": "This appointment is already cancelled"})
                        
                        appt.status = "cancelled"
                        await db.commit()
                        print(f"✅ Cancelled appointment {appointment_id} for patient {self.patient_id}")
                        return json.dumps({"success": True, "message": f"Appointment {appointment_id} on {appt.appointment_date} has been cancelled successfully"})

                elif name == "check_insurance":
                    # ← Use logged-in patient_id, fall back to args only if not set
                    pid = self.patient_id if self.patient_id else args.get("patient_id")
                    
                    if not pid:
                        return json.dumps({"found": False, "message": "Could not identify patient"})
                    
                    async with AsyncSessionLocal() as db:
                        result = await db.execute(
                            select(InsuranceRecord).where(
                                InsuranceRecord.patient_id == pid  # ← was args["patient_id"]
                            )
                        )
                        records = result.scalars().all()
                        
                        print(f"🔍 check_insurance for patient_id={pid} → found {len(records)} records")
                        
                        if not records:
                            return json.dumps({"found": False, "message": "No insurance on file"})
                        
                        today = date.today()
                        return json.dumps([{
                            "insurance_id": r.insurance_id,
                            "provider": r.provider_name,
                            "policy_number": r.policy_number,
                            "plan": r.plan_name,
                            "sum_insured": r.sum_insured,
                            "valid": str(r.coverage_start) <= str(today) <= str(r.coverage_end),
                            "expiry": str(r.coverage_end),
                            "covers_outpatient": r.covers_outpatient,
                            "covers_hospitalization": r.covers_hospitalization
                        } for r in records])

        except Exception as e:
            return json.dumps({"error": str(e)})

    async def chat(self, user_message: str) -> dict:
        self.history.append({"role": "user", "content": user_message})
        
        if len(self.history) > 11:
            self.history = [self.history[0]] + self.history[-10:]

        for iteration in range(6):
            try:
                response = await client.chat.completions.create(
                    model="llama-3.3-70b-versatile",
                    messages=self.history,
                    tools=TOOLS,
                    tool_choice="auto",
                    parallel_tool_calls=False,   # ← ADD THIS — prevents XML wrapping bug
                    temperature=0.1,
                    max_tokens=512,             # ← Lower from 4096, reduces hallucination
                )
            except Exception as e:
                print(f"❌ Groq API error [{iteration}]: {type(e).__name__}: {e}")

                # Fallback: plain chat without tools
                try:
                    r2 = await client.chat.completions.create(
                        model="llama-3.3-70b-versatile",
                        messages=self.history,
                        temperature=0.3,
                        max_tokens=512,
                    )
                    reply = r2.choices[0].message.content or "How can I help you today?"
                except Exception as e2:
                    print(f"❌ Fallback failed: {e2}")
                    reply = "I'm having trouble right now. Please try again."

                self.history.append({"role": "assistant", "content": reply})
                return {"response": reply, "conversation_length": len(self.history)}

            msg = response.choices[0].message

            if msg.tool_calls:
                self.history.append(msg)
                for tc in msg.tool_calls:
                    try:
                        args = json.loads(tc.function.arguments)
                        result = await self._run_tool(tc.function.name, args)
                        print(f"✅ [{tc.function.name}] args={args} → {result[:150]}")
                    except json.JSONDecodeError as e:
                        result = json.dumps({"error": f"Bad JSON in tool args: {e}"})
                        print(f"❌ [{tc.function.name}] JSON parse failed: {tc.function.arguments}")
                    except Exception as e:
                        result = json.dumps({"error": str(e)})
                        print(f"❌ [{tc.function.name}] tool error: {e}")
                    self.history.append({
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": result
                    })
            else:
                reply = msg.content or "How can I help you today?"
                reply = re.sub(r'<function=[^>]+>.*?</function>', '', reply, flags=re.DOTALL).strip()
                reply = re.sub(r'<function=[^>]+/?>', '', reply).strip()
    
                # If reply is now empty (it was only a function call), retry
                if not reply:
                    continue
                self.history.append({"role": "assistant", "content": reply})
                return {"response": reply, "conversation_length": len(self.history)}

        return {
            "response": "I've processed your request. Please check your appointments tab.",
            "conversation_length": len(self.history)
        }

async def transcribe_audio(audio_bytes: bytes) -> str:
    """Groq Whisper — free transcription"""
    import io
    audio_file = io.BytesIO(audio_bytes)
    audio_file.name = "recording.webm"
    transcript = await client.audio.transcriptions.create(
        model="whisper-large-v3",
        file=audio_file,
    )
    return transcript.text


async def text_to_speech(text: str) -> bytes:
    """TTS handled in frontend browser via Web Speech API"""
    return text.encode("utf-8")