"""Immutable run requests and plan identity. Registration and grants are separate checks."""

import hashlib
import json
from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator

Alias = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")]
Fingerprint = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class Mode(StrEnum):
    VALIDATE = "validate"
    DRY_RUN = "dry_run"
    PREPARE = "prepare"
    EXECUTE = "execute"
    RESUME = "resume"


class RunProfile(BaseModel):
    model_config = ConfigDict(strict=True, frozen=True, extra="forbid")

    profile: Literal["local", "colab", "home"]
    workflow: Alias
    input_set: Alias
    devices: tuple[Alias, ...] = Field(min_length=1)
    seed: int = Field(ge=0)
    variants: int = Field(ge=1)
    lookahead: int = Field(default=3, ge=1, le=8)
    keep_alive: bool = False

    @field_validator("devices", mode="before")
    @classmethod
    def from_json_array(cls, value):
        return tuple(value) if isinstance(value, list) else value

    @field_validator("devices")
    @classmethod
    def unique_devices(cls, value):
        if len(value) != len(set(value)):
            raise ValueError("duplicate device")
        return value


def _validate_keys(value):
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise TypeError("plan keys must be strings")
            _validate_keys(item)
    elif isinstance(value, (tuple, list)):
        for item in value:
            _validate_keys(item)


def _canonical(value: dict) -> str:
    _validate_keys(value)
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def digest(value: dict) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


_TRANSITIONS = {
    "draft": {"validated"},
    "validated": {"preparing", "rehearsed"},
    "rehearsed": {"validated", "preparing"},
    "preparing": {"ready"},
    "ready": {"authorized", "preparing"},
    "authorized": {"running", "reconciling"},
    "running": {"reconciling"},
    "reconciling": {"finished", "preparing", "ready"},
    "interrupted": {"reconciling"},
    "hold": {"reconciling", "validated"},
    "failed": {"reconciling", "validated"},
    "cancelled": set(),
    "finished": set(),
}


def transition(current: str, target: str) -> str:
    """Validate ordering only. The worker checks evidence and authorization separately."""
    if current not in _TRANSITIONS or current in {"cancelled", "finished"}:
        raise ValueError("invalid run transition")
    if (
        target in _TRANSITIONS[current] | {"hold", "failed", "cancelled", "interrupted"}
        and current != target
    ):
        return target
    raise ValueError("invalid run transition")


class RunSnapshot(BaseModel):
    model_config = ConfigDict(strict=True, frozen=True, extra="forbid")

    run_id: Alias
    revision: int = Field(ge=0)
    profile_revision: int = Field(ge=0)
    mode: Mode
    profile: RunProfile
    notebook_hash: Fingerprint
    graph_hash: Fingerprint
    budget_seconds: int = Field(gt=0)
    deadline: int = Field(gt=0)
    state: str
    settings_json: str

    @field_validator("state")
    @classmethod
    def known_state(cls, value):
        if value not in _TRANSITIONS:
            raise ValueError("unknown run state")
        return value

    @field_validator("settings_json")
    @classmethod
    def canonical_settings(cls, value):
        data = json.loads(value)
        if not isinstance(data, dict) or _canonical(data) != value:
            raise ValueError("expected canonical plan settings")
        return value

    @classmethod
    def capture(cls, *, settings: dict, **fields) -> Self:
        """Freeze resolved identities, selections and follow-up rules, excluding grants and paths."""
        return cls(settings_json=_canonical(settings), **fields)

    @property
    def plan_digest(self) -> str:
        return digest(
            {
                "profile": self.profile.model_dump(mode="json"),
                "notebook": self.notebook_hash,
                "graph": self.graph_hash,
                "settings": json.loads(self.settings_json),
                "budget_seconds": self.budget_seconds,
            }
        )
