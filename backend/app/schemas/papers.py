import re
from pydantic import BaseModel, Field, field_validator
from typing import Optional, List, Dict, Any
from datetime import datetime

_PAPER_URL_PATTERN = re.compile(r"^https?://[^\s/$.?#].[^\s]*$", re.IGNORECASE)

class BasePaperSubmit(BaseModel):
    title: str = Field(..., min_length=3, max_length=400, description="Base paper title")
    pdfUrl: Optional[str] = Field(None, description="Cloudinary or uploaded URL for the base paper PDF")
    pdfFileName: Optional[str] = None
    pdfPublicId: Optional[str] = None
    pdfResourceType: Optional[str] = None
    paperLink: Optional[str] = ""
    proposedTitle: Optional[str] = None
    studentMentor: Optional[str] = None

    @field_validator("paperLink", mode="before")
    @classmethod
    def validate_paper_link(cls, v):
        clean = str(v or "").strip()
        if not clean:
            return ""
        if len(clean) > 1000:
            raise ValueError("Base paper link cannot exceed 1000 characters.")
        if not _PAPER_URL_PATTERN.match(clean):
            raise ValueError("Base paper link must be a valid URL starting with http:// or https://.")
        return clean

class BasePaperResponse(BaseModel):
    id: str
    paperId: str
    title: str
    rollNumber: str
    studentName: str
    section: str
    academicYear: str
    teamId: Optional[str] = None
    teamName: Optional[str] = None
    memberRolls: List[str] = []
    uploadedByRoll: Optional[str] = None
    uploadedByName: Optional[str] = None
    pdfUrl: Optional[str] = None
    pdfFileName: Optional[str] = None
    pdfPublicId: Optional[str] = None
    paperLink: Optional[str] = ""
    createdAt: Optional[datetime] = None
    updatedAt: Optional[datetime] = None

class MyPaperResponse(BaseModel):
    hasPaper: bool
    paper: Optional[BasePaperResponse] = None
    team: Optional[Dict[str, Any]] = None
    tracking: Optional[Dict[str, Any]] = None

class PaperTrackingStudentItem(BaseModel):
    id: str
    rollNumber: str
    name: str
    section: str
    academicYear: str
    teamId: Optional[str] = None
    teamName: Optional[str] = None
    memberRolls: List[str] = []
    status: str  # "Selected" | "Not Selected"
    paperId: Optional[str] = None
    paperTitle: Optional[str] = None
    pdfUrl: Optional[str] = None
    pdfFileName: Optional[str] = None
    conferenceName: Optional[str] = None
    submissionStatus: Optional[str] = None
    reviewStatus: Optional[str] = None
    approvalStatus: Optional[str] = None
    publicationStatus: Optional[str] = None
    coordinatorRemarks: Optional[str] = None
    adminRemarks: Optional[str] = None
    submittedAt: Optional[str] = None

class PaperTrackingTeamItem(BaseModel):
    id: str
    teamId: str
    serialNumber: Optional[str] = None
    teamName: str
    memberRolls: List[str] = []
    memberNames: List[str] = []
    section: str = ""
    sections: List[str] = []
    academicYear: str = ""
    status: str  # "Selected" | "Not Selected"
    paperId: Optional[str] = None
    paperTitle: Optional[str] = None
    pdfUrl: Optional[str] = None
    pdfFileName: Optional[str] = None
    selectedConferenceId: Optional[str] = None
    conferenceName: Optional[str] = None
    submissionStatus: str = "Not Started"
    reviewStatus: str = "Pending"
    approvalStatus: str = "Pending"
    publicationStatus: str = "Not Published"
    paymentDetails: Optional[Dict[str, Any]] = None
    coordinatorRemarks: Optional[str] = ""
    adminRemarks: Optional[str] = ""
    uploadedDocuments: List[Dict[str, Any]] = []
    history: List[Dict[str, Any]] = []
    submittedAt: Optional[str] = None

class PaperTrackingSummary(BaseModel):
    totalStudents: int
    selectedCount: int
    notSelectedCount: int

class PaperTrackingTeamSummary(BaseModel):
    totalTeams: int = 0
    selectedTeamsCount: int = 0
    notSelectedTeamsCount: int = 0

class PaperTrackingResponse(BaseModel):
    summary: PaperTrackingSummary
    students: List[PaperTrackingStudentItem]
    teams: List[PaperTrackingTeamItem] = []
    teamSummary: Optional[PaperTrackingTeamSummary] = None
    availableSections: List[str]
    availableAcademicYears: List[str]
    total: int
    page: int
    limit: int
    totalPages: int

class FindRelatedPapersRequest(BaseModel):
    title: str = Field(..., min_length=2, max_length=500, description="Query paper title to find related work")

class RelatedPaperResult(BaseModel):
    rank: int
    paperId: str
    paperTitle: str
    rollNumber: str
    studentName: str
    teamId: Optional[str] = None
    teamName: Optional[str] = None
    memberRolls: List[str] = []
    section: str
    academicYear: str
    pdfUrl: Optional[str] = None
    pdfFileName: Optional[str] = None
    matchedKeywords: List[str]
    matchScore: float
    submittedAt: Optional[str] = None

class FindRelatedPapersResponse(BaseModel):
    totalInputKeywords: int
    keywords: List[str]
    keywordCounts: Dict[str, int]
    results: List[RelatedPaperResult]
