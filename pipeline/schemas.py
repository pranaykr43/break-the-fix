"""The exact shape of each agent's answer."""

from typing import Literal

from pydantic import BaseModel, Field


class Symptom(BaseModel):
    is_problem_report: bool = Field(description="False if the message does not describe anything going wrong.")
    title: str = Field(description="Short title for the problem.")
    symptom: str = Field(description="What the customer saw, with the exact numbers they gave.")
    steps: list[str] = Field(description="What the customer did, in order.")
    customer_expected: str = Field(description="What the customer thinks should happen.")


class Reproduction(BaseModel):
    problem_statement: str
    input_case: str = Field(description="The exact input that shows the problem.")
    actual_result: str = Field(description="What the app does with that input.")
    correct_result: str = Field(description="What the business rules say should happen.")
    rule_ids: list[str] = Field(description="Business rules that decide the correct result, such as R1.")
    acceptance_criteria: list[str] = Field(description="Checkable statements that must be true once this is fixed.")
    test_code: str = Field(description="A complete test file that passes only if the app behaves correctly.")


class Decision(BaseModel):
    decision: Literal["bug", "not_a_bug", "ask_human"]
    reason: str


class FixReport(BaseModel):
    root_cause: str = Field(description="Why the bug happens, naming the file and function.")
    what_changed: str


class Review(BaseModel):
    verdict: Literal["approve", "reject"]
    reject_type: Literal["breaking_test", "security"] | None = Field(
        default=None, description="breaking_test also covers a missed acceptance criterion."
    )
    broken_rule: str | None = Field(default=None, description="The rule or criterion the fix breaks, such as R2 or AC1.")
    breaking_test: str | None = Field(default=None, description="A complete test file that fails because the fix is wrong.")
    unsafe_line: str | None = Field(default=None, description="For security: the exact line in the change that is unsafe.")
    explanation: str
    notes: list[str] = Field(default_factory=list, description="Small suggestions. These never block the fix.")


class CriterionCheck(BaseModel):
    criterion_id: str
    met: bool
    evidence: str = Field(description="What you ran or read that shows this.")


class AcceptanceReport(BaseModel):
    checks: list[CriterionCheck]
