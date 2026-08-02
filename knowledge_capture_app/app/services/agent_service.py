from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from pathlib import Path

try:
    from app.mongo_store import MongoRepository
    from app.processors.chat_processor import process_chat
    from app.processors.image_processor import process_image
    from app.processors.note_processor import process_note
    from app.processors.pdf_processor import process_pdf
    from app.services.file_router import detect_file_type
    from app.services.file_scanner import resolve_source_prefix, scan_allowed_sources
    from app.services.topic_router import route_or_create_topic
    from app.models import (
        AgentDecision,
        AgentRun,
        AllowedSource,
        Capture,
        ProcessingLog,
        SourceFile,
        Topic,
    )
except ModuleNotFoundError:
    from mongo_store import MongoRepository
    from processors.chat_processor import process_chat
    from processors.image_processor import process_image
    from processors.note_processor import process_note
    from processors.pdf_processor import process_pdf
    from services.file_router import detect_file_type
    from services.file_scanner import resolve_source_prefix, scan_allowed_sources
    from services.topic_router import route_or_create_topic
    from models import AgentDecision, AgentRun, AllowedSource, Capture, ProcessingLog, SourceFile, Topic


@dataclass
class ScanSummary:
    run_id: int
    files_found: int
    files_processed: int
    files_failed: int


@dataclass
class ReclassifySummary:
    captures_seen: int
    captures_updated: int
    captures_skipped: int
    captures_failed: int


def _project_root() -> Path:
    return Path(__file__).resolve().parent.parent.parent


def _file_hash(file_path: Path) -> str:
    digest = sha256()
    with file_path.open("rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _process_by_type(file_path: Path, file_type: str) -> dict[str, str | int]:
    if file_type == "image":
        return process_image(file_path)
    if file_type == "pdf":
        return process_pdf(file_path)
    if file_type == "chat_export":
        return process_chat(file_path)
    if file_type == "note":
        return process_note(file_path)
    return {
        "title": file_path.stem.replace("_", " ").title(),
        "summary": f"Unsupported processor for type {file_type}; stored for manual review.",
        "knowledge_score": 5,
        "confidence": "low",
        "reason_for_score": "No dedicated processor available yet.",
        "open_questions": "Should this file type get a dedicated processor?",
        "what_to_learn": "Define extraction rules for this format.",
    }


def _log(db: MongoRepository, run_id: int, file_path: str | None, step: str, status: str, message: str) -> None:
    db.create_processing_log(
        {
            "run_id": run_id,
            "file_path": file_path,
            "step": step,
            "status": status,
            "message": message,
            "created_at": datetime.utcnow(),
        }
    )


def run_scan(db: MongoRepository) -> ScanSummary:
    allowed = db.list_allowed_sources(enabled_only=True)

    run = db.create_agent_run(
        {
            "started_at": datetime.utcnow(),
            "finished_at": None,
            "status": "running",
            "files_found": 0,
            "files_processed": 0,
            "files_failed": 0,
            "estimated_cost": 0.0,
            "notes": None,
        }
    )

    discovered: list[Path] = []
    for source in allowed:
        folder = resolve_source_prefix(source.path_prefix, _project_root())
        if folder is None:
            continue
        if not folder.exists() or not folder.is_dir():
            _log(db, run.id, str(folder), "scan_source", "warning", "Allowed source folder not found")
            continue
    discovered = scan_allowed_sources(_project_root(), allowed, detect_file_type)

    run.files_found = len(discovered)

    processed = 0
    failed = 0

    for file_path in discovered:
        try:
            f_type = detect_file_type(file_path)
            if not f_type:
                continue

            hash_value = _file_hash(file_path)
            existing = db.find_source_file_by_hash(hash_value)
            if existing:
                existing.last_seen_at = datetime.utcnow()
                db.save_source_file(existing)
                _log(db, run.id, str(file_path), "dedupe", "skipped", "File hash already processed")
                continue

            rel_path = file_path.resolve().as_posix()
            src = db.create_source_file(
                {
                    "file_path": rel_path,
                    "original_filename": file_path.name,
                    "file_type": f_type,
                    "file_hash": hash_value,
                    "file_size": file_path.stat().st_size,
                    "created_at": datetime.utcnow(),
                    "last_seen_at": datetime.utcnow(),
                    "status": "processed",
                }
            )

            analysis = _process_by_type(file_path, f_type)
            topic_blob_parts = [
                file_path.name,
                str(analysis.get("summary", "")),
                str(analysis.get("category", "")),
                str(analysis.get("detected_text", "")),
                " ".join(analysis.get("tags", [])) if isinstance(analysis.get("tags"), list) else "",
            ]
            topic = route_or_create_topic(
                db,
                f_type,
                " ".join(part for part in topic_blob_parts if part),
                category=str(analysis.get("category", "")),
                auto_create=True,
            )

            capture = db.create_capture(
                {
                    "source_type": f_type,
                    "file_path": rel_path,
                    "original_filename": file_path.name,
                    "created_at": datetime.utcnow(),
                    "processed_at": datetime.utcnow(),
                    "title": str(analysis["title"]),
                    "summary": str(analysis["summary"]),
                    "main_topic_id": topic.id if topic else None,
                    "knowledge_score": int(analysis["knowledge_score"]),
                    "confidence": str(analysis["confidence"]),
                    "status": "pending_review",
                }
            )

            db.create_agent_decision(
                {
                    "source_file_id": src.id,
                    "capture_id": capture.id,
                    "suggested_topic": topic.name if topic else "Unassigned",
                    "suggested_status": "pending_review",
                    "knowledge_score": int(analysis["knowledge_score"]),
                    "confidence": str(analysis["confidence"]),
                    "reason_for_topic": f"Matched to topic using file name/type routing for {f_type}.",
                    "reason_for_score": str(analysis["reason_for_score"]),
                    "what_to_learn_from_this": str(analysis["what_to_learn"]),
                    "open_questions": str(analysis["open_questions"]),
                    "created_at": datetime.utcnow(),
                    "approved_by_user": False,
                    "user_correction": None,
                }
            )

            _log(db, run.id, rel_path, "process_file", "ok", "File analyzed and queued for review")
            processed += 1
        except Exception as exc:
            failed += 1
            _log(db, run.id, str(file_path), "process_file", "error", f"{type(exc).__name__}: {exc}")

    run.files_processed = processed
    run.files_failed = failed
    run.status = "completed" if failed == 0 else "completed_with_errors"
    run.finished_at = datetime.utcnow()
    db.save_agent_run(run)

    return ScanSummary(
        run_id=run.id,
        files_found=run.files_found,
        files_processed=run.files_processed,
        files_failed=run.files_failed,
    )


def _resolve_capture_path(file_path: str) -> Path:
    candidate = Path(file_path)
    if candidate.is_absolute():
        return candidate
    return (_project_root() / candidate).resolve()


def reclassify_existing_captures(db: MongoRepository, source_type: str = "image") -> ReclassifySummary:
    captures = db.list_captures(source_type=source_type)

    updated = 0
    skipped = 0
    failed = 0

    for capture in captures:
        try:
            path = _resolve_capture_path(capture.file_path)
            if not path.exists() or not path.is_file():
                skipped += 1
                continue

            analysis = _process_by_type(path, source_type)
            tags_part = " ".join(analysis.get("tags", [])) if isinstance(analysis.get("tags"), list) else ""
            topic_blob = " ".join(
                part
                for part in [
                    capture.original_filename,
                    str(analysis.get("summary", "")),
                    str(analysis.get("category", "")),
                    str(analysis.get("detected_text", "")),
                    tags_part,
                ]
                if part
            )

            topic = route_or_create_topic(
                db,
                source_type,
                topic_blob,
                category=str(analysis.get("category", "")),
                auto_create=True,
            )

            confidence = str(analysis.get("confidence", "")).strip().lower()
            detected_text = str(analysis.get("detected_text", "")).strip()
            fallback_like = confidence == "low" and not detected_text

            if fallback_like:
                current_topic = db.get_topic(capture.main_topic_id) if capture.main_topic_id else None
                if current_topic and (current_topic.description or "").strip() == "Auto-created from AI category.":
                    capture.main_topic_id = None
                    db.save_capture(capture)
                    updated += 1
                else:
                    skipped += 1
                continue

            capture.main_topic_id = topic.id if topic else None
            capture.confidence = str(analysis.get("confidence", capture.confidence))

            try:
                capture.knowledge_score = int(analysis.get("knowledge_score", capture.knowledge_score))
            except (TypeError, ValueError):
                pass

            new_summary = str(analysis.get("summary", "")).strip()
            if new_summary:
                capture.summary = new_summary
            db.save_capture(capture)

            updated += 1
        except Exception:
            failed += 1

    return ReclassifySummary(
        captures_seen=len(captures),
        captures_updated=updated,
        captures_skipped=skipped,
        captures_failed=failed,
    )
