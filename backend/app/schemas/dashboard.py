from pydantic import BaseModel, Field

from app.schemas.analysis import AnalysisSummaryResponse


class RiskLevelCounts(BaseModel):
    low: int = Field(default=0, ge=0)
    medium: int = Field(default=0, ge=0)
    high: int = Field(default=0, ge=0)


class PostingTypeCounts(BaseModel):
    job: int = Field(default=0, ge=0)
    internship: int = Field(default=0, ge=0)


class DashboardSummaryResponse(BaseModel):
    total_analyses: int = Field(ge=0)
    by_risk_level: RiskLevelCounts
    by_posting_type: PostingTypeCounts
    total_reports: int = Field(ge=0)
    recent_analyses: list[AnalysisSummaryResponse]


class ReportStatusCounts(BaseModel):
    pending: int = Field(default=0, ge=0)
    under_review: int = Field(default=0, ge=0)
    verified: int = Field(default=0, ge=0)
    rejected: int = Field(default=0, ge=0)


class FeedbackStats(BaseModel):
    total: int = Field(default=0, ge=0)
    marked_correct: int = Field(default=0, ge=0)
    marked_incorrect: int = Field(default=0, ge=0)


class AdminStatsResponse(BaseModel):
    total_users: int = Field(ge=0)
    total_analyses: int = Field(ge=0)
    analyses_by_risk_level: RiskLevelCounts
    reports_by_status: ReportStatusCounts
    feedback: FeedbackStats
