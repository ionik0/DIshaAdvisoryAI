"""Presidio adapter for the Redactor port: finds personal details and replaces them with tags.

Runs on our own server (no data leaves it). Finds names (spaCy en_core_web_lg), emails, phone
numbers, Indian ID numbers (Aadhaar, PAN, passport, voter ID, vehicle registration), card numbers,
IBANs, IP addresses, and three Indian patterns added here: UPI IDs, IFSC codes and GSTINs.
Business facts such as places, company names and amounts are kept: the advice needs them.

Presidio and its language model are heavy (about 1 GB of RAM, a few seconds to load), so they
load on first use, once per process, and the work runs in a thread so it never blocks the event
loop (CLAUDE.md rule 37).
"""

from __future__ import annotations

import asyncio
import threading
from typing import Any

from app.adapters.presidio.language import looks_like_another_language
from app.core.ports import Redactor

SPACY_MODEL = "en_core_web_lg"

# What we remove. Each is replaced by its name in angle brackets, such as <PERSON>.
ENTITIES = [
    "PERSON",
    "EMAIL_ADDRESS",
    "PHONE_NUMBER",
    "IN_AADHAAR",
    "IN_PAN",
    "IN_PASSPORT",
    "IN_VOTER",
    "IN_VEHICLE_REGISTRATION",
    "CREDIT_CARD",
    "IBAN_CODE",
    "IP_ADDRESS",
    "UPI_ID",
    "IN_IFSC",
    "IN_GSTIN",
]

# Indian patterns Presidio doesn't have built in.
_EXTRA_PATTERNS = {
    # handle@bank. Not followed by ".letters", which would make it an email domain; a full stop
    # at the end of a sentence is fine.
    "UPI_ID": r"\b[a-zA-Z0-9.\-_]{2,64}@[a-zA-Z]{2,32}\b(?!\.[a-zA-Z])",
    "IN_IFSC": r"\b[A-Z]{4}0[A-Z0-9]{6}\b",
}
MIN_SCORE = 0.4  # findings Presidio is less sure of than this are left alone


class PresidioRedactor(Redactor):
    def __init__(self) -> None:
        self._engines: tuple[Any, Any] | None = None
        self._lock = threading.Lock()

    async def redact(self, text: str) -> str:
        if not text.strip():
            return text
        return await asyncio.to_thread(self._redact_now, text)

    async def other_language(self, text: str) -> bool:
        # In a thread: the first call imports spaCy's word lists (about a second).
        return await asyncio.to_thread(looks_like_another_language, text)

    def _redact_now(self, text: str) -> str:
        from presidio_anonymizer.entities import OperatorConfig

        analyzer, anonymizer = self._load()
        findings = analyzer.analyze(
            text=text, language="en", entities=ENTITIES, score_threshold=MIN_SCORE
        )
        operators = {
            entity: OperatorConfig("replace", {"new_value": f"<{entity}>"}) for entity in ENTITIES
        }
        return anonymizer.anonymize(text=text, analyzer_results=findings, operators=operators).text

    def _load(self) -> tuple[Any, Any]:
        """Build the engines once. Imported here, not at the top, because loading them is slow."""
        with self._lock:
            if self._engines is None:
                import tldextract
                from presidio_analyzer import AnalyzerEngine, Pattern, PatternRecognizer
                from presidio_analyzer.nlp_engine import NlpEngineProvider
                from presidio_analyzer.predefined_recognizers import (
                    InAadhaarRecognizer,
                    InGstinRecognizer,
                    InPanRecognizer,
                    InPassportRecognizer,
                    InVehicleRegistrationRecognizer,
                    InVoterRecognizer,
                )
                from presidio_anonymizer import AnonymizerEngine

                # Presidio's email check uses tldextract, which would download the list of
                # domain endings from the internet on first use. Use the copy bundled with the
                # package instead, so redaction never makes an outbound call (rule 29).
                tldextract.extract = tldextract.TLDExtract(suffix_list_urls=())

                nlp = NlpEngineProvider(
                    nlp_configuration={
                        "nlp_engine_name": "spacy",
                        "models": [{"lang_code": "en", "model_name": SPACY_MODEL}],
                    }
                ).create_engine()
                analyzer = AnalyzerEngine(nlp_engine=nlp, supported_languages=["en"])
                # Presidio's Indian recognizers are off by default: turn them on.
                for recognizer in (
                    InAadhaarRecognizer(),
                    InPanRecognizer(),
                    InPassportRecognizer(),
                    InVoterRecognizer(),
                    InVehicleRegistrationRecognizer(),
                    InGstinRecognizer(),
                ):
                    analyzer.registry.add_recognizer(recognizer)
                for entity, regex in _EXTRA_PATTERNS.items():
                    analyzer.registry.add_recognizer(
                        PatternRecognizer(
                            supported_entity=entity,
                            patterns=[Pattern(name=entity.lower(), regex=regex, score=0.85)],
                        )
                    )
                self._engines = (analyzer, AnonymizerEngine())
            return self._engines
