"""Prompt context compaction without additional model calls."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ObservationMaskPolicy:
    """Keep the stable prefix and only retain recent tool observations."""

    recent_tool_observations: int = 4
    max_observation_chars: int = 4000
    mask_text: str = "[older tool observation masked]"

    def __post_init__(self):
        if self.recent_tool_observations < 0 or self.max_observation_chars < 1:
            raise ValueError("observation limits must be non-negative/positive")


def compact_messages(
    messages: list[dict[str, Any]],
    policy: ObservationMaskPolicy | None = None,
) -> list[dict[str, Any]]:
    """Return a copy with old tool results masked and recent results bounded.

    System and user messages are never modified, so the prompt prefix remains
    stable for providers that cache it. Assistant tool-call messages remain
    intact; only ``role=tool`` observations are compacted.
    """

    policy = policy or ObservationMaskPolicy()
    tool_indexes = [i for i, msg in enumerate(messages) if msg.get("role") == "tool"]
    recent = set(tool_indexes[-policy.recent_tool_observations:])
    compacted: list[dict[str, Any]] = []
    for index, message in enumerate(messages):
        copy = dict(message)
        if message.get("role") == "tool":
            if index not in recent:
                copy["content"] = policy.mask_text
            else:
                content = str(message.get("content", ""))
                if len(content) > policy.max_observation_chars:
                    copy["content"] = (
                        content[: policy.max_observation_chars]
                        + "\n... [observation truncated]"
                    )
        compacted.append(copy)
    return compacted


def estimate_prompt_chars(messages: list[dict[str, Any]]) -> int:
    """A provider-independent lower-bound proxy for prompt size."""

    return sum(len(str(message.get("content", ""))) for message in messages)
