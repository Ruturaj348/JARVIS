from pydantic import BaseModel, Field, ConfigDict
from typing import Any, Dict, Optional, List
import yaml
from pathlib import Path


class VoiceConfig(BaseModel):
    """Voice subsystem configuration (Stage 2.0)."""
    model_config = ConfigDict(extra="forbid")

    enabled: bool = True
    use_mock_providers: bool = True
    input_device: Optional[str] = None
    stt_provider: str = "mock"
    tts_provider: str = "mock"
    conversation_provider: str = "mock"
    voice_id: Optional[str] = None
    language: str = "en-US"
    alternative_languages: List[str] = Field(default_factory=lambda: ["hi-IN", "mr-IN"])
    session_timeout_ms: int = 60000
    silence_threshold: float = 0.01
    silence_duration_ms: int = 1500
    max_duration_ms: int = 30000
    sample_rate: int = 16000
    tts_sample_rate: int = 22050
    tts_speed: float = 1.0
    tts_pitch: float = 1.0
    tts_volume: float = 1.0
    auto_speak_response: bool = True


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
    voice: VoiceConfig = Field(default_factory=VoiceConfig)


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