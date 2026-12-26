"""The exact shape of each agent's answer about an outage."""

from pydantic import BaseModel, Field


class Fact(BaseModel):
    text: str = Field(description="One short sentence with the exact numbers. Say what you see, not why it happened.")
    sources: list[str] = Field(description="The ids of the lines that show it, such as T7, L3, A2 or C1.")


class Findings(BaseModel):
    facts: list[Fact] = Field(description="At most 4 facts, the most important first.")


class Innocent(BaseModel):
    suspect: str = Field(description="The id of a change, such as C1, or the name of a program.")
    why: str = Field(description="One sentence that says why it is not the cause.")


class Theory(BaseModel):
    suspect: str = Field(
        description="The one cause: only the id of a change, such as C1, or only the name of a program. 'unknown' if nothing fits."
    )
    cause: str = Field(description="How the suspect makes pages slow, in at most 3 simple sentences.")
    because: list[Fact] = Field(description="The facts that point to this suspect, with their ids.")
    ruled_out: list[Innocent] = Field(default_factory=list, description="Every other change or program, and why it is innocent.")
    advice: str = Field(description="What people should do to prevent this from happening again, in one or two sentences.")
