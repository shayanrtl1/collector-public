# src/security/base.py
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Optional

class FieldStatus(str, Enum):
    OK = "OK"
    PARTIAL = "PARTIAL"
    UNKNOWN = "UNKNOWN"
    ERROR = "ERROR"

@dataclass
class SecurityField:
    value: Any = None
    status: FieldStatus = FieldStatus.UNKNOWN
    source: Optional[str] = None
    observed_at: Optional[datetime] = None
    error_code: Optional[str] = None
    metadata: dict = field(default_factory=dict)

    @property
    def is_usable_for_hard_filter(self) -> bool:
        # فقط وقتی وضعیت OK است می‌توانیم با اطمینان فیلتر سخت اعمال کنیم
        return self.status == FieldStatus.OK

@dataclass
class SecuritySnapshot:
    chain: str
    token_address: str
    observed_at: datetime
    fields: dict[str, SecurityField] = field(default_factory=dict)
    raw_sources: dict[str, Any] = field(default_factory=dict)

    def get(self, name: str) -> SecurityField:
        return self.fields.get(name, SecurityField(status=FieldStatus.UNKNOWN, source="missing"))

    @property
    def data_quality_status(self) -> str:
        statuses = [f.status for f in self.fields.values()]
        if any(s == FieldStatus.ERROR for s in statuses):
            return "SOURCE_ERROR"
        if any(s == FieldStatus.PARTIAL for s in statuses):
            return "PARTIAL"
        if all(s == FieldStatus.OK for s in statuses) and statuses:
            return "COMPLETE"
        return "MISSING_CRITICAL_DATA"