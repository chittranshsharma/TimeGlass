"""Capture policy: bounded values and deterministic explicit redaction paths."""

from typing import Any, Self

from pydantic import Field, model_validator

from timeglass.models import Contract


class CapturePolicy(Contract):
    max_body_bytes: int = Field(default=65536, ge=1, le=65536)
    max_actions: int = Field(default=1000, ge=1, le=1000)
    max_dependencies: int = Field(default=10000, ge=1, le=10000)
    max_duration_seconds: int = Field(default=300, ge=1, le=3600)
    allowed_headers: list[str] = Field(default_factory=lambda: ["content-type", "accept"], max_length=30)
    secret_fields: list[str] = Field(default_factory=list, max_length=100)
    json_paths: list[str] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def normalized(self) -> Self:
        self.secret_fields = sorted({field.lower().replace("-", "_") for field in self.secret_fields})
        self.allowed_headers = sorted({field.lower() for field in self.allowed_headers})
        return self

    def redact(self, value: Any, path: tuple[str, ...] = ()) -> Any:
        from timeglass.sdk import redact

        patterns = [tuple(item.split(".")) for item in self.json_paths]
        if any(
            len(pattern) == len(path) and all(a == b or a == "*" for a, b in zip(pattern, path, strict=True))
            for pattern in patterns
        ):
            return "[REDACTED]"
        if isinstance(value, dict):
            return {
                key: "[REDACTED]"
                if key.lower().replace("-", "_") in self.secret_fields
                else self.redact(item, (*path, key))
                for key, item in redact(value).items()
            }
        if isinstance(value, list):
            return [self.redact(item, (*path, str(index))) for index, item in enumerate(value)]
        return value
