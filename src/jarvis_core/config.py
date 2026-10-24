from pydantic import BaseModel, Field, ConfigDict
from typing import Any, Dict, Optional
import yaml
from pathlib import Path


class Config(BaseModel):
    """JARVIS system configuration.

    Strict configuration: unknown/extra keys are rejected rather than
    silently discarded, preventing subtle misconfigurations from passing
    undetected.
    """
    model_config = ConfigDict(extra="forbid")

    runtime: Dict[str, Any] = Field(default_factory=dict)
    logging: Dict[str, Any] = Field(default_factory=dict)
    features: Dict[str, Any] = Field(default_factory=dict)


class ConfigLoader:
    """Loads configuration from files or environment."""

    @staticmethod
    def load(path: Optional[str] = None) -> Config:
        if path is None:
            return Config()
        p = Path(path)
        if not p.exists():
            raise FileNotFoundError(f"Config file not found: {path}")
        with p.open("r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        if not isinstance(data, dict):
            raise ValueError(f"Config file root must be a mapping, got {type(data).__name__}")
        return Config(**data)
