from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, model_validator


Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class FollowupInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MemberFollowupCreate(FollowupInput):
    grant_id: int = Field(gt=0)
    reason: Reason
    due_at: AwareDatetime
    reason_topic: Literal["pressure", "temperature", "communication"] | None = None


class MemberFollowupDraft(FollowupInput):
    version: int = Field(gt=0)


class MemberFollowupAssign(FollowupInput):
    version: int = Field(gt=0)
    staff_id: int = Field(gt=0)
    reason: Reason


class MemberFollowupHandoff(FollowupInput):
    version: int = Field(gt=0)
    reason: Reason


class MemberFollowupResult(FollowupInput):
    version: int = Field(gt=0)
    outcome: Literal["not_reached", "awaiting_reply", "replied", "closed", "do_not_contact"]
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""
    next_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def check_next(self):
        if self.next_at and self.outcome in {"closed", "do_not_contact"}:
            raise ValueError("closed contact cannot have another appointment")
        return self
