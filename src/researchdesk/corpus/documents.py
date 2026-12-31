"""The document model shared by the corpus generator, the chunker and ingestion."""

from dataclasses import dataclass
from datetime import date
from typing import Literal

Department = Literal["hr", "customer_support", "legal", "product", "it"]
DocType = Literal["policy", "guide", "spec", "playbook", "release_notes"]
Confidentiality = Literal["public", "internal"]

DEPARTMENTS: tuple[str, ...] = ("hr", "customer_support", "legal", "product", "it")
DOC_TYPES: tuple[str, ...] = ("policy", "guide", "spec", "playbook", "release_notes")

# Metadata value for documents that are not about one product.
NO_PRODUCT = "none"


@dataclass(frozen=True)
class Doc:
    id: str
    title: str
    department: Department
    doc_type: DocType
    effective_date: date
    version: str
    confidentiality: Confidentiality
    body: str  # markdown, without the "# title" line
    product: str = NO_PRODUCT  # a SKU such as HV-620
    # Versions of the same document share a family, e.g. both refund policies are "refund-policy".
    # Ingestion marks the newest version in force as current. Defaults to the document id.
    family: str = ""

    @property
    def family_id(self) -> str:
        return self.family or self.id

    def front_matter(self) -> dict[str, str]:
        return {
            "id": self.id,
            "title": self.title,
            "family": self.family_id,
            "department": self.department,
            "doc_type": self.doc_type,
            "product": self.product,
            "effective_date": self.effective_date.isoformat(),
            "version": self.version,
            "confidentiality": self.confidentiality,
        }
