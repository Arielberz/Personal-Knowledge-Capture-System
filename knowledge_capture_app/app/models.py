from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class Topic:
    id: int | None = None
    name: str = ""
    description: str | None = None
    parent_topic_id: int | None = None
    importance_score: float = 5.0
    created_at: datetime = field(default_factory=datetime.utcnow)
    last_updated: datetime = field(default_factory=datetime.utcnow)


@dataclass
class Capture:
    id: int | None = None
    source_type: str = "image"
    file_path: str = ""
    original_filename: str = ""
    created_at: datetime = field(default_factory=datetime.utcnow)
    processed_at: datetime = field(default_factory=datetime.utcnow)
    title: str = ""
    summary: str = ""
    main_topic_id: int | None = None
    knowledge_score: int = 5
    confidence: str = "medium"
    status: str = "pending_review"
    topic: Topic | None = None


@dataclass
class OpenQuestion:
    id: int | None = None
    capture_id: int | None = None
    topic_id: int | None = None
    question: str = ""
    importance_score: float = 5.0
    status: str = "open"
    created_at: datetime = field(default_factory=datetime.utcnow)
    topic: Topic | None = None


@dataclass
class Reminder:
    id: int | None = None
    topic_id: int | None = None
    capture_id: int | None = None
    question: str = ""
    due_date: str = ""
    status: str = "pending"
    reminder_type: str = "review_question"
    created_at: datetime = field(default_factory=datetime.utcnow)
    completed_at: datetime | None = None


@dataclass
class AllowedSource:
    id: int | None = None
    path_prefix: str = ""
    description: str | None = None
    enabled: bool = True
    created_at: datetime = field(default_factory=datetime.utcnow)


@dataclass
class AgentRun:
    id: int | None = None
    started_at: datetime = field(default_factory=datetime.utcnow)
    finished_at: datetime | None = None
    status: str = "running"
    files_found: int = 0
    files_processed: int = 0
    files_failed: int = 0
    estimated_cost: float = 0.0
    notes: str | None = None


@dataclass
class SourceFile:
    id: int | None = None
    file_path: str = ""
    original_filename: str = ""
    file_type: str = ""
    file_hash: str = ""
    file_size: int = 0
    created_at: datetime = field(default_factory=datetime.utcnow)
    last_seen_at: datetime = field(default_factory=datetime.utcnow)
    status: str = "pending_review"


@dataclass
class AgentDecision:
    id: int | None = None
    source_file_id: int = 0
    capture_id: int | None = None
    suggested_topic: str = ""
    suggested_status: str = "pending_review"
    knowledge_score: int = 5
    confidence: str = "medium"
    reason_for_topic: str = ""
    reason_for_score: str = ""
    what_to_learn_from_this: str | None = None
    open_questions: str | None = None
    created_at: datetime = field(default_factory=datetime.utcnow)
    approved_by_user: bool = False
    user_correction: str | None = None


@dataclass
class ProcessingLog:
    id: int | None = None
    run_id: int | None = None
    file_path: str | None = None
    step: str = ""
    status: str = ""
    message: str = ""
    created_at: datetime = field(default_factory=datetime.utcnow)
