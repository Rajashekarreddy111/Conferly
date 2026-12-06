from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any


class TeamImportRowInput(BaseModel):
    serialNumber: Optional[str] = None
    teamName: str
    rollNumbers: List[str] = Field(default_factory=list)


class TeamConflictResolutionItem(BaseModel):
    teamName: str
    chosenPaperId: Optional[str] = None
    chosenPaperTitle: Optional[str] = None
    chosenConferenceApps: Optional[Dict[str, str]] = None  # conferenceId -> chosen rollNumber/appId


class TeamImportRequest(BaseModel):
    teams: List[TeamImportRowInput]
    resolutions: List[TeamConflictResolutionItem] = Field(default_factory=list)


class TeamUpdateRequest(BaseModel):
    serialNumber: Optional[str] = None
    teamName: str = Field(..., min_length=1, max_length=120)
    rollNumbers: List[str] = Field(default_factory=list)
    resolutions: Optional[TeamConflictResolutionItem] = None


class PaymentDetailsPayload(BaseModel):
    status: str = "Unpaid"  # "Unpaid" | "Pending" | "Paid" | "Not Applicable"
    amount: Optional[str] = ""
    transactionId: Optional[str] = ""
    notes: Optional[str] = ""


class TeamTrackingUpdateRequest(BaseModel):
    submissionStatus: Optional[str] = None
    reviewStatus: Optional[str] = None
    approvalStatus: Optional[str] = None
    publicationStatus: Optional[str] = None
    selectedConferenceId: Optional[str] = None
    paymentDetails: Optional[PaymentDetailsPayload] = None
    coordinatorRemarks: Optional[str] = None
    adminRemarks: Optional[str] = None
    remarksNote: Optional[str] = None


class TeamSelectConferenceRequest(BaseModel):
    conferenceId: str


class TeamExcelExportRequest(BaseModel):
    section: Optional[str] = None
    academicYear: Optional[str] = None
    teamId: Optional[str] = None
    selectedRolls: List[str] = Field(default_factory=list)
    selectedStudentIds: List[str] = Field(default_factory=list)
    q: Optional[str] = None
