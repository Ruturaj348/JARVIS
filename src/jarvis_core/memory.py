"""Memory foundation for JARVIS Core.

Defines the structure for experience records and partitioning between
session, working, long-term, and experience memory.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


@dataclass
class ExperienceRecord:
    """A record of a completed task and what was learned."""

    task_id: str
    goal: str
    outcome: str  # SUCCESS / FAILURE / PARTIAL
    what_worked: List[str] = field(default_factory=list)
    what_failed: List[str] = field(default_factory=list)
    lessons: List[str] = field(default_factory=list)
    strategy: str = ""
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


@dataclass
class MemoryPartition:
    """A metadata container for a memory partition."""

    name: str
    description: str
    item_count: int = 0
    last_access: str = ""

    def increment(self, count: int = 1) -> None:
        self.item_count += count
        self.last_access = datetime.now(timezone.utc).isoformat()


class MemoryRouter:
    """Foundation for memory routing.  Provides metadata tracking."""

    def __init__(self) -> None:
        self._partitions: Dict[str, MemoryPartition] = {
            "session": MemoryPartition("session", "Short-term / session memory"),
            "working": MemoryPartition("working", "Working memory for active tasks"),
            "long-term": MemoryPartition("long-term", "Semantic / long-term knowledge"),
            "experience": MemoryPartition("experience", "Learning from past attempts"),
        }

    def get_partitions(self) -> List[MemoryPartition]:
        return list(self._partitions.values())

    def get_partition(self, name: str) -> Optional[MemoryPartition]:
        return self._partitions.get(name.lower())

    def record_item(self, partition: str) -> None:
        p = self.get_partition(partition)
        if p is not None:
            p.increment()
