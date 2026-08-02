from __future__ import annotations

from datetime import datetime
from typing import Any

from pymongo import ASCENDING, DESCENDING

try:
    from app.models import (
        AgentDecision,
        AgentRun,
        AllowedSource,
        Capture,
        OpenQuestion,
        ProcessingLog,
        Reminder,
        SourceFile,
        Topic,
    )
except ModuleNotFoundError:
    from models import AgentDecision, AgentRun, AllowedSource, Capture, OpenQuestion, ProcessingLog, Reminder, SourceFile, Topic


DATE_FIELDS: dict[str, set[str]] = {
    "topics": {"created_at", "last_updated"},
    "captures": {"created_at", "processed_at"},
    "open_questions": {"created_at"},
    "reminders": {"created_at", "completed_at"},
    "allowed_sources": {"created_at"},
    "agent_runs": {"started_at", "finished_at"},
    "source_files": {"created_at", "last_seen_at"},
    "agent_decisions": {"created_at"},
    "processing_logs": {"created_at"},
}

BOOL_FIELDS: dict[str, set[str]] = {
    "allowed_sources": {"enabled"},
    "agent_decisions": {"approved_by_user"},
}

MODEL_MAP = {
    "topics": Topic,
    "captures": Capture,
    "open_questions": OpenQuestion,
    "reminders": Reminder,
    "allowed_sources": AllowedSource,
    "agent_runs": AgentRun,
    "source_files": SourceFile,
    "agent_decisions": AgentDecision,
    "processing_logs": ProcessingLog,
}


def _parse_datetime(value: Any) -> datetime | None:
    if value is None or isinstance(value, datetime):
        return value
    text = str(value).strip()
    if not text:
        return None
    for candidate in (text, text.replace(" ", "T")):
        try:
            return datetime.fromisoformat(candidate)
        except ValueError:
            continue
    return None


def _coerce_for_storage(collection: str, field: str, value: Any) -> Any:
    if field in DATE_FIELDS.get(collection, set()):
        return _parse_datetime(value)
    if field in BOOL_FIELDS.get(collection, set()):
        return bool(value)
    return value


class MongoRepository:
    def __init__(self, client: Any, db: Any):
        self.client = client
        self.db = db

    def __enter__(self) -> "MongoRepository":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def close(self) -> None:
        self.client.close()

    def commit(self) -> None:
        return None

    def flush(self) -> None:
        return None

    def refresh(self, model: Any) -> Any:
        return model

    def _next_id(self, collection: str) -> int:
        result = self.db.counters.find_one_and_update(
            {"_id": collection},
            {"$inc": {"seq": 1}},
            upsert=True,
            return_document=True,
        )
        return int(result["seq"])

    def _to_model(self, collection: str, doc: dict[str, Any] | None) -> Any:
        if doc is None:
            return None
        payload = {key: value for key, value in doc.items() if key != "_id"}
        model_cls = MODEL_MAP[collection]
        return model_cls(**payload)

    def _insert(self, collection: str, payload: dict[str, Any]) -> Any:
        doc = dict(payload)
        if not doc.get("id"):
            doc["id"] = self._next_id(collection)
        self.db[collection].insert_one(doc)
        return self._to_model(collection, doc)

    def _update(self, collection: str, model: Any, fields: list[str]) -> Any:
        payload = {field: getattr(model, field, None) for field in fields}
        self.db[collection].update_one({"id": model.id}, {"$set": payload}, upsert=False)
        return model

    def get_topic(self, topic_id: int | None) -> Topic | None:
        if topic_id is None:
            return None
        return self._to_model("topics", self.db.topics.find_one({"id": topic_id}))

    def list_topics(self) -> list[Topic]:
        return [self._to_model("topics", doc) for doc in self.db.topics.find({}, sort=[("name", ASCENDING)])]

    def find_topic_by_name_ci(self, topic_name: str) -> Topic | None:
        for doc in self.db.topics.find({}):
            if str(doc.get("name", "")).lower() == topic_name.lower():
                return self._to_model("topics", doc)
        return None

    def create_topic(self, name: str, description: str | None = None, importance_score: float = 5.0) -> Topic:
        now = datetime.utcnow()
        return self._insert(
            "topics",
            {
                "name": name,
                "description": description,
                "parent_topic_id": None,
                "importance_score": importance_score,
                "created_at": now,
                "last_updated": now,
            },
        )

    def list_captures(
        self,
        min_score: int = 1,
        topic_id: int | None = None,
        status: str | None = None,
        source_type: str | None = None,
        limit: int | None = None,
    ) -> list[Capture]:
        query: dict[str, Any] = {"knowledge_score": {"$gte": min_score}}
        if topic_id is not None:
            query["main_topic_id"] = topic_id
        if status:
            query["status"] = status
        if source_type:
            query["source_type"] = source_type
        cursor = self.db.captures.find(query).sort("processed_at", DESCENDING)
        if limit:
            cursor = cursor.limit(limit)
        captures = [self._to_model("captures", doc) for doc in cursor]
        topics = {topic.id: topic for topic in self.list_topics()}
        for capture in captures:
            capture.topic = topics.get(capture.main_topic_id)
        return captures

    def count_captures(self) -> int:
        return int(self.db.captures.count_documents({}))

    def count_topics(self) -> int:
        return int(self.db.topics.count_documents({}))

    def get_capture(self, capture_id: int | None) -> Capture | None:
        if capture_id is None:
            return None
        capture = self._to_model("captures", self.db.captures.find_one({"id": capture_id}))
        if capture is not None:
            capture.topic = self.get_topic(capture.main_topic_id)
        return capture

    def create_capture(self, payload: dict[str, Any]) -> Capture:
        return self._insert("captures", payload)

    def save_capture(self, capture: Capture) -> Capture:
        fields = [
            "source_type",
            "file_path",
            "original_filename",
            "created_at",
            "processed_at",
            "title",
            "summary",
            "main_topic_id",
            "knowledge_score",
            "confidence",
            "status",
        ]
        return self._update("captures", capture, fields)

    def list_questions(self, topic_id: int | None = None) -> list[OpenQuestion]:
        query: dict[str, Any] = {}
        if topic_id is not None:
            query["topic_id"] = topic_id
        questions = [
            self._to_model("open_questions", doc)
            for doc in self.db.open_questions.find(query).sort("importance_score", DESCENDING)
        ]
        topics = {topic.id: topic for topic in self.list_topics()}
        for question in questions:
            question.topic = topics.get(question.topic_id)
        return questions

    def count_questions(self) -> int:
        return int(self.db.open_questions.count_documents({}))

    def create_question(self, payload: dict[str, Any]) -> OpenQuestion:
        return self._insert("open_questions", payload)

    def list_reminders(self, topic_id: int | None = None, status: str | None = None) -> list[Reminder]:
        query: dict[str, Any] = {}
        if topic_id is not None:
            query["topic_id"] = topic_id
        if status is not None:
            query["status"] = status
        return [self._to_model("reminders", doc) for doc in self.db.reminders.find(query).sort("due_date", ASCENDING)]

    def count_reminders(self, status: str | None = None) -> int:
        query = {"status": status} if status else {}
        return int(self.db.reminders.count_documents(query))

    def create_reminder(self, payload: dict[str, Any]) -> Reminder:
        return self._insert("reminders", payload)

    def list_allowed_sources(self, enabled_only: bool | None = None) -> list[AllowedSource]:
        query: dict[str, Any] = {}
        if enabled_only is True:
            query["enabled"] = True
        return [self._to_model("allowed_sources", doc) for doc in self.db.allowed_sources.find(query).sort("path_prefix", ASCENDING)]

    def find_allowed_source_by_prefix(self, prefix: str) -> AllowedSource | None:
        return self._to_model("allowed_sources", self.db.allowed_sources.find_one({"path_prefix": prefix}))

    def get_allowed_source(self, policy_id: int | None) -> AllowedSource | None:
        if policy_id is None:
            return None
        return self._to_model("allowed_sources", self.db.allowed_sources.find_one({"id": policy_id}))

    def create_allowed_source(self, payload: dict[str, Any]) -> AllowedSource:
        return self._insert("allowed_sources", payload)

    def save_allowed_source(self, source: AllowedSource) -> AllowedSource:
        return self._update("allowed_sources", source, ["path_prefix", "description", "enabled", "created_at"])

    def create_agent_run(self, payload: dict[str, Any]) -> AgentRun:
        return self._insert("agent_runs", payload)

    def save_agent_run(self, run: AgentRun) -> AgentRun:
        fields = ["started_at", "finished_at", "status", "files_found", "files_processed", "files_failed", "estimated_cost", "notes"]
        return self._update("agent_runs", run, fields)

    def list_agent_runs(self, limit: int = 20) -> list[AgentRun]:
        return [self._to_model("agent_runs", doc) for doc in self.db.agent_runs.find({}).sort("started_at", DESCENDING).limit(limit)]

    def get_agent_run(self, run_id: int | None) -> AgentRun | None:
        if run_id is None:
            return None
        return self._to_model("agent_runs", self.db.agent_runs.find_one({"id": run_id}))

    def find_source_file_by_hash(self, file_hash: str) -> SourceFile | None:
        return self._to_model("source_files", self.db.source_files.find_one({"file_hash": file_hash}))

    def create_source_file(self, payload: dict[str, Any]) -> SourceFile:
        return self._insert("source_files", payload)

    def save_source_file(self, source_file: SourceFile) -> SourceFile:
        fields = ["file_path", "original_filename", "file_type", "file_hash", "file_size", "created_at", "last_seen_at", "status"]
        return self._update("source_files", source_file, fields)

    def list_source_files(self, limit: int = 50) -> list[SourceFile]:
        return [self._to_model("source_files", doc) for doc in self.db.source_files.find({}).sort("created_at", DESCENDING).limit(limit)]

    def create_agent_decision(self, payload: dict[str, Any]) -> AgentDecision:
        return self._insert("agent_decisions", payload)

    def save_agent_decision(self, decision: AgentDecision) -> AgentDecision:
        fields = [
            "source_file_id",
            "capture_id",
            "suggested_topic",
            "suggested_status",
            "knowledge_score",
            "confidence",
            "reason_for_topic",
            "reason_for_score",
            "what_to_learn_from_this",
            "open_questions",
            "created_at",
            "approved_by_user",
            "user_correction",
        ]
        return self._update("agent_decisions", decision, fields)

    def list_agent_decisions(self, limit: int = 100, pending_only: bool = False) -> list[AgentDecision]:
        query = {"approved_by_user": False} if pending_only else {}
        return [
            self._to_model("agent_decisions", doc)
            for doc in self.db.agent_decisions.find(query).sort("created_at", DESCENDING).limit(limit)
        ]

    def get_agent_decision(self, decision_id: int | None) -> AgentDecision | None:
        if decision_id is None:
            return None
        return self._to_model("agent_decisions", self.db.agent_decisions.find_one({"id": decision_id}))

    def create_processing_log(self, payload: dict[str, Any]) -> ProcessingLog:
        return self._insert("processing_logs", payload)

    def list_processing_logs(self, limit: int = 80) -> list[ProcessingLog]:
        return [
            self._to_model("processing_logs", doc)
            for doc in self.db.processing_logs.find({}).sort("created_at", DESCENDING).limit(limit)
        ]