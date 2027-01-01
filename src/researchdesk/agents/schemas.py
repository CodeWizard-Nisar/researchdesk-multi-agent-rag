"""What the two agents hand back: a cited draft answer, and a review of it.

Each agent submits through a custom tool whose input schema is one of these models, so the
output is structured and is checked in code before it is accepted. A rejected submission goes
back to the agent as a tool error, and it fixes it in the same turn.
"""

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .evidence import EvidenceLog

# [D1], [R2], [D1, R2]
CITATION = re.compile(r"\[((?:[DR]\d+)(?:\s*,\s*[DR]\d+)*)\]")


class Claim(BaseModel):
    text: str = Field(min_length=1, description="One factual statement the answer makes.")
    source_ids: list[str] = Field(
        min_length=1, description="Ids of the sources that state it, e.g. ['D2', 'R1']. Only ids from this session."
    )


class DraftAnswer(BaseModel):
    answer: str = Field(
        min_length=1,
        description=(
            "The reply to the person who asked, in plain language. After each factual statement, put the ids of "
            "the sources behind it in square brackets, e.g. 'Pro customers have 30 days [D2].'"
        ),
    )
    claims: list[Claim] = Field(
        default_factory=list,
        description=(
            "Every factual statement in the answer, one per claim, each with its sources. Empty only if the "
            "answer states no facts, e.g. because the sources do not cover the question."
        ),
    )


class ClaimCheck(BaseModel):
    # The web API sends reviews with every field; its schema says so (see api/models.py: Out).
    model_config = ConfigDict(json_schema_serialization_defaults_required=True)

    claim: int = Field(ge=1, description="The claim's number, counting from 1.")
    verdict: Literal["supported", "unsupported", "contradicted"]
    note: str = Field(
        default="", description="For unsupported or contradicted: what the sources say instead, or what is missing."
    )


class Review(BaseModel):
    model_config = ConfigDict(json_schema_serialization_defaults_required=True)

    verdict: Literal["approve", "revise"]
    checks: list[ClaimCheck] = Field(description="One check per claim, in claim order.")
    fixes: list[str] = Field(
        default_factory=list,
        description="With revise: each change the Research agent must make, specific enough to act on.",
    )
    summary: str = Field(min_length=1, description="One or two sentences on the verdict, for the log.")

    @model_validator(mode="after")
    def _consistent(self) -> "Review":
        if self.verdict == "revise" and not self.fixes:
            raise ValueError("a revise verdict needs at least one fix")
        if self.verdict == "approve" and any(c.verdict != "supported" for c in self.checks):
            raise ValueError("approve only when every claim is supported; otherwise revise")
        return self


def cited_ids(draft: DraftAnswer) -> list[str]:
    ids: list[str] = []
    for group in CITATION.findall(draft.answer):
        ids.extend(i.strip() for i in group.split(","))
    for claim in draft.claims:
        ids.extend(claim.source_ids)
    return list(dict.fromkeys(ids))


def draft_problems(draft: DraftAnswer, evidence: EvidenceLog) -> list[str]:
    """Checks that need no model: every cited id exists, and the answer text carries its citations."""
    problems = []
    unknown = [i for i in cited_ids(draft) if i not in evidence]
    if unknown:
        problems.append(f"these source ids were not returned by any tool in this session: {', '.join(unknown)}")
    if draft.claims and not CITATION.search(draft.answer):
        problems.append("the answer text cites no sources; put the ids in square brackets after each statement")
    return problems


def review_problems(review: Review, claim_count: int) -> list[str]:
    numbers = [c.claim for c in review.checks]
    expected = list(range(1, claim_count + 1))
    if sorted(numbers) != expected:
        return [f"give exactly one check for each claim, numbered 1 to {claim_count}; got {numbers}"]
    return []
