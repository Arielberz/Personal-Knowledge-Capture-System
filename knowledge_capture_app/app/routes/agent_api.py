from datetime import datetime
from pathlib import Path
from shutil import copyfileobj

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

try:
    from app.database import get_db
    from app.mongo_store import MongoRepository
    from app.models import AgentDecision, AgentRun, Capture
    from app.services.ai_service import processIncomingContent
    from app.services.ai_service import analyze_image_for_capture, normalize_tags_input
    from app.services.agent_service import reclassify_existing_captures, run_scan
    from app.services.topic_router import route_or_create_topic
except ModuleNotFoundError:
    from database import get_db
    from mongo_store import MongoRepository
    from models import AgentDecision, AgentRun, Capture
    from services.ai_service import processIncomingContent
    from services.ai_service import analyze_image_for_capture, normalize_tags_input
    from services.agent_service import reclassify_existing_captures, run_scan
    from services.topic_router import route_or_create_topic

router = APIRouter(prefix="/api/agent", tags=["agent"])
knowledge_router = APIRouter(prefix="/api", tags=["knowledge"])


class KnowledgeRequest(BaseModel):
    rawText: str


class KnowledgeResponse(BaseModel):
    title: str
    summary: str
    tags: list[str]
    category: str


class UploadKnowledgeResponse(BaseModel):
    id: int
    title: str
    summary: str
    main_topic_id: int | None
    image_url: str
    category: str | None = None
    tags: list[str] = []


@router.post("/scan")
def scan_agent(db: MongoRepository = Depends(get_db)) -> dict:
    summary = run_scan(db)
    return {
        "run_id": summary.run_id,
        "files_found": summary.files_found,
        "files_processed": summary.files_processed,
        "files_failed": summary.files_failed,
    }


@router.post("/reclassify")
def reclassify_agent(source_type: str = "image", db: MongoRepository = Depends(get_db)) -> dict:
    summary = reclassify_existing_captures(db, source_type=source_type)
    return {
        "source_type": source_type,
        "captures_seen": summary.captures_seen,
        "captures_updated": summary.captures_updated,
        "captures_skipped": summary.captures_skipped,
        "captures_failed": summary.captures_failed,
    }


@router.get("/runs")
def get_runs(db: MongoRepository = Depends(get_db)) -> list[dict]:
    runs = db.list_agent_runs(limit=20)
    return [
        {
            "id": run.id,
            "started_at": run.started_at.isoformat() if run.started_at else None,
            "finished_at": run.finished_at.isoformat() if run.finished_at else None,
            "status": run.status,
            "files_found": run.files_found,
            "files_processed": run.files_processed,
            "files_failed": run.files_failed,
        }
        for run in runs
    ]


@router.get("/decisions")
def get_decisions(db: MongoRepository = Depends(get_db)) -> list[dict]:
    decisions = db.list_agent_decisions(limit=100)
    return [
        {
            "id": d.id,
            "capture_id": d.capture_id,
            "suggested_topic": d.suggested_topic,
            "suggested_status": d.suggested_status,
            "knowledge_score": d.knowledge_score,
            "confidence": d.confidence,
            "reason_for_topic": d.reason_for_topic,
            "reason_for_score": d.reason_for_score,
            "approved_by_user": d.approved_by_user,
            "user_correction": d.user_correction,
            "created_at": d.created_at.isoformat() if d.created_at else None,
        }
        for d in decisions
    ]


@knowledge_router.post("/knowledge", response_model=KnowledgeResponse)
def process_knowledge(payload: KnowledgeRequest) -> KnowledgeResponse:
    try:
        result = processIncomingContent(payload.rawText)
        return KnowledgeResponse(**result)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail="AI service failed to process incoming content") from exc


@knowledge_router.post("/knowledge/upload", response_model=UploadKnowledgeResponse)
def upload_knowledge_image(
    title: str = Form(...),
    summary: str = Form(default=""),
    tags: str = Form(default=""),
    category: str = Form(default=""),
    topic_id: int | None = Form(default=None),
    knowledge_score: int = Form(default=6),
    image: UploadFile = File(...),
    db: MongoRepository = Depends(get_db),
) -> UploadKnowledgeResponse:
    suffix = Path(image.filename or "").suffix
    unique_name = f"{int(datetime.utcnow().timestamp() * 1000)}{suffix}"

    uploads_dir = Path(__file__).resolve().parent.parent.parent / "data" / "inbox" / "images"
    uploads_dir.mkdir(parents=True, exist_ok=True)

    destination = uploads_dir / unique_name
    with destination.open("wb") as f:
        copyfileobj(image.file, f)

    generated_analysis = analyze_image_for_capture(destination)
    normalized_tags = normalize_tags_input(tags)
    category_override = category.strip()
    effective_category = category_override or str(generated_analysis.get("category", "")).strip()

    final_topic_id = topic_id
    if final_topic_id is None:
        topic_blob_parts = [
            title,
            summary,
            image.filename or unique_name,
            str(generated_analysis.get("summary", "")),
            effective_category,
            str(generated_analysis.get("detected_text", "")),
        ]
        topic_tags = normalized_tags
        if not topic_tags:
            maybe_tags = generated_analysis.get("tags")
            if isinstance(maybe_tags, list):
                topic_tags = [str(tag) for tag in maybe_tags if str(tag).strip()]
        if topic_tags:
            topic_blob_parts.append(" ".join(topic_tags))
        auto_topic = route_or_create_topic(
            db,
            "image",
            " ".join(part for part in topic_blob_parts if part),
            category=effective_category,
            auto_create=True,
        )
        final_topic_id = auto_topic.id if auto_topic else None

    resolved_title = title.strip() or str(generated_analysis.get("title", "")).strip() or unique_name
    normalized_summary = summary.strip() or str(generated_analysis.get("summary", "")).strip() or f"{resolved_title} (image upload)"

    confidence = str(generated_analysis.get("confidence", "")).strip().lower()
    if confidence not in {"low", "medium", "high"}:
        confidence = "medium"

    computed_score = generated_analysis.get("knowledge_score")
    try:
        final_score = int(computed_score)
    except (TypeError, ValueError):
        final_score = knowledge_score

    relative_path = f"data/inbox/images/{unique_name}"
    capture = db.create_capture(
        {
            "source_type": "image",
            "file_path": relative_path,
            "original_filename": unique_name,
            "created_at": datetime.utcnow(),
            "processed_at": datetime.utcnow(),
            "title": resolved_title,
            "summary": normalized_summary,
            "main_topic_id": final_topic_id,
            "knowledge_score": max(1, min(10, final_score)),
            "confidence": confidence,
            "status": "pending_review",
        }
    )

    return UploadKnowledgeResponse(
        id=capture.id,
        title=capture.title,
        summary=capture.summary,
        main_topic_id=capture.main_topic_id,
        image_url=f"/inbox-images/{unique_name}",
        category=effective_category or None,
        tags=normalized_tags,
    )
