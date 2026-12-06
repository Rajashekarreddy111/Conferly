import re
from pydantic import BaseModel, EmailStr, Field, field_validator
from typing import Optional, List


_URL_PATTERN = re.compile(r"^https?://[^\s/$.?#].[^\s]*$", re.IGNORECASE)

class StudentCreate(BaseModel):
    rollNumber: str
    name: str
    email: str
    phoneNumber: Optional[str] = ""
    academicYear: str
    section: str
    initialPassword: Optional[str] = None

class StudentUpdate(BaseModel):
    rollNumber: str
    name: str
    email: str
    phoneNumber: Optional[str] = ""
    academicYear: str
    section: str

class StudentResponse(BaseModel):
    id: str
    rollNumber: str
    name: str
    email: str
    phoneNumber: Optional[str] = ""
    academicYear: str
    section: str
    status: str = "Active"
    createdAt: Optional[str] = None
    payslipLink: Optional[str] = ""
    paperLink: Optional[str] = ""
    proposedTitle: Optional[str] = ""
    studentMentor: Optional[str] = ""


def _validate_optional_http_url(v, field_label: str) -> str:
    clean = str(v or "").strip()
    if not clean:
        return ""
    if len(clean) > 1000:
        raise ValueError(f"{field_label} cannot exceed 1000 characters.")
    if not _URL_PATTERN.match(clean):
        raise ValueError(f"{field_label} must be a valid URL starting with http:// or https://.")
    return clean


class StudentAdditionalDetailsUpdate(BaseModel):
    payslipLink: Optional[str] = ""
    paperLink: Optional[str] = ""
    proposedTitle: Optional[str] = ""
    studentMentor: Optional[str] = ""

    @field_validator("payslipLink", mode="before")
    @classmethod
    def validate_payslip_url(cls, v):
        return _validate_optional_http_url(v, "Payslip link")

    @field_validator("paperLink", mode="before")
    @classmethod
    def validate_paper_url(cls, v):
        return _validate_optional_http_url(v, "Base paper link")

    @field_validator("proposedTitle", mode="before")
    @classmethod
    def clean_proposed_title(cls, v):
        clean = re.sub(r"\s+", " ", str(v or "")).strip()
        if len(clean) > 400:
            raise ValueError("Proposed Title cannot exceed 400 characters.")
        return clean

    @field_validator("studentMentor", mode="before")
    @classmethod
    def clean_student_mentor(cls, v):
        clean = re.sub(r"\s+", " ", str(v or "")).strip()
        if len(clean) > 150:
            raise ValueError("Student Mentor name cannot exceed 150 characters.")
        return clean

class StudentStatusUpdate(BaseModel):
    status: str

class StudentBulkDeleteRequest(BaseModel):
    studentIds: List[str]

class StudentPasswordReset(BaseModel):
    newPassword: str
    confirmPassword: str
