"""Current and target maturity per in-scope subcategory (AGRC-190 to AGRC-193).

The scale is Aligo's five levels (handover 01_nist_csf_template, 06_classification §7). It is an
industry convention, not something NIST defines. Level 0 and the derivation rules are provisional
team assumptions until Aligo confirms them: see docs/design/maturity-model.md.
"""

from typing import Literal

from pydantic import BaseModel, Field

MATURITY_MODEL_VERSION = "rule:maturity-0.1"

MATURITY_LEVELS: dict[int, str] = {
    0: "Not performed",  # provisional: Aligo's scale starts at 1
    1: "Performed",
    2: "Documented",
    3: "Managed",
    4: "Quantitatively Managed",
    5: "Optimizing",
}

# Provisional until Aligo confirms target-setting rules: the level a subcategory should reach when no
# consultant has set a target for it.
DEFAULT_TARGET_LEVEL = 3

MATURITY_DISCLAIMER = (
    "Maturity uses Aligo's five-level scale (1 Performed to 5 Optimizing), an industry convention: "
    "NIST does not define maturity levels. Levels derived by rule:maturity-0.1 and the default target "
    "are provisional until Aligo confirms them. Levels 4 and 5 are only set by a consultant."
)

MaturityState = Literal["assessed", "not_applicable", "insufficient_information", "pending_review"]
MaturityBasis = Literal["rule", "consultant"]
TargetBasis = Literal["consultant", "provisional_default"]


class MaturityEvidence(BaseModel):
    """What the assessment's evidence shows about one subcategory, read from the evidence items."""

    documented: bool = False  # a confirmed document answer, or a passage from a file attached to it
    document_references: list[str] = Field(default_factory=list)
    # A passing Microsoft 365 check, or a linked file a consultant verified (AGRC-269). Linking alone is not.
    verified_practice: bool = False
    consultant_verified: bool = False  # the verification includes a file a consultant verified
    verification_references: list[str] = Field(default_factory=list)
    contradiction: bool = False  # HU-14 flags between the sources of the subcategory
    contradiction_ids: list[str] = Field(default_factory=list)


class ControlMaturity(BaseModel):
    code: str
    title: str
    state: MaturityState
    control_status: str | None = None  # the final reviewed status the level is based on
    current: int | None = Field(default=None, ge=0, le=5)
    current_label: str | None = None
    current_basis: MaturityBasis | None = None
    target: int | None = Field(default=None, ge=1, le=5)
    target_label: str | None = None
    target_basis: TargetBasis | None = None
    gap: int | None = Field(default=None, ge=0, le=5)  # max(target - current, 0)
    requires_review: bool = False
    reasons: list[str] = Field(default_factory=list)  # how the level was reached, step by step
    references: list[str] = Field(default_factory=list)  # trace references of the evidence used


class FunctionMaturity(BaseModel):
    function: str  # GV, ID, PR, DE, RS, RC
    assessed: int
    average_current: float | None = None
    average_target: float | None = None
    below_target: int = 0


class MaturitySummary(BaseModel):
    model_version: str = MATURITY_MODEL_VERSION
    provisional: bool = True
    scale: dict[int, str] = Field(default_factory=lambda: dict(MATURITY_LEVELS))
    default_target: int = DEFAULT_TARGET_LEVEL
    disclaimer: str = MATURITY_DISCLAIMER
    controls: list[ControlMaturity]  # sorted by code
    assessed: int = 0
    not_applicable: int = 0
    insufficient_information: int = 0
    pending_review: int = 0
    below_target: int = 0
    average_current: float | None = None  # over assessed subcategories only
    average_target: float | None = None
    average_gap: float | None = None
    by_function: list[FunctionMaturity] = Field(default_factory=list)
