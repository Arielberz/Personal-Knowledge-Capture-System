from datetime import datetime, timedelta

try:
    from app.mongo_store import MongoRepository
except ModuleNotFoundError:
    from mongo_store import MongoRepository


def seed_if_empty(db: MongoRepository) -> None:
    existing_topic = db.count_topics()
    if not existing_topic:
        topics = [
            db.create_topic(name="AI Infrastructure", description="Cloud, data centers, GPUs, capex"),
            db.create_topic(name="Market Valuation", description="Forward P/E, earnings revisions, multiples"),
            db.create_topic(name="ETF and Market Structure", description="Indexing, tracking, rebalancing"),
        ]

        captures = [
            db.create_capture(
                {
                    "source_type": "image",
                    "file_path": "data/inbox/images/image_001.png",
                    "original_filename": "image_001.png",
                    "title": "Cloud AI backlog concentration",
                    "summary": "Backlog concentration in major cloud vendors linked to AI clients.",
                    "main_topic_id": topics[0].id,
                    "knowledge_score": 9,
                    "confidence": "medium",
                    "status": "approved",
                    "created_at": datetime.utcnow(),
                    "processed_at": datetime.utcnow(),
                }
            ),
            db.create_capture(
                {
                    "source_type": "image",
                    "file_path": "data/inbox/images/image_002.png",
                    "original_filename": "image_002.png",
                    "title": "Forward P/E compression",
                    "summary": "Multiples decline despite strong price levels due to rising earnings estimates.",
                    "main_topic_id": topics[1].id,
                    "knowledge_score": 8,
                    "confidence": "high",
                    "status": "pending_review",
                    "created_at": datetime.utcnow(),
                    "processed_at": datetime.utcnow(),
                }
            ),
            db.create_capture(
                {
                    "source_type": "chat_export",
                    "file_path": "data/inbox/images/conversation_001.md",
                    "original_filename": "conversation_001.md",
                    "title": "ETF tracking mechanics",
                    "summary": "Explains drift, rebalancing windows, and creation-redemption arbitrage.",
                    "main_topic_id": topics[2].id,
                    "knowledge_score": 8,
                    "confidence": "high",
                    "status": "approved",
                    "created_at": datetime.utcnow(),
                    "processed_at": datetime.utcnow(),
                }
            ),
        ]

        db.create_question(
            {
                "capture_id": captures[0].id,
                "topic_id": topics[0].id,
                "question": "How binding are cloud commitments of major AI customers?",
                "importance_score": 8,
                "status": "open",
                "created_at": datetime.utcnow(),
            }
        )
        db.create_question(
            {
                "capture_id": captures[1].id,
                "topic_id": topics[1].id,
                "question": "Is forward P/E drop driven more by earnings revisions or multiple compression?",
                "importance_score": 9,
                "status": "open",
                "created_at": datetime.utcnow(),
            }
        )

        db.create_reminder(
            {
                "topic_id": topics[0].id,
                "capture_id": captures[0].id,
                "question": "Review AI capex vs electricity demand bottlenecks.",
                "due_date": (datetime.utcnow() + timedelta(days=3)).date().isoformat(),
                "status": "pending",
                "reminder_type": "follow_up_research",
                "created_at": datetime.utcnow(),
                "completed_at": None,
            }
        )
        db.create_reminder(
            {
                "topic_id": topics[1].id,
                "capture_id": captures[1].id,
                "question": "Re-check forward vs trailing P/E explanation this week.",
                "due_date": (datetime.utcnow() + timedelta(days=7)).date().isoformat(),
                "status": "pending",
                "reminder_type": "review_question",
                "created_at": datetime.utcnow(),
                "completed_at": None,
            }
        )

    default_sources = [
        (
            "data/inbox/images",
            "Image inbox for charts and screenshots.",
        ),
        (
            "data/inbox/pdfs",
            "PDF inbox for reports and documents.",
        ),
        (
            "data/inbox/chat_exports",
            "Chat export files and selected conversations.",
        ),
        (
            "data/inbox/notes",
            "Notes inbox for markdown and text notes.",
        ),
        (
            "manual://",
            "Manual notes entered from the dashboard.",
        ),
    ]
    for path_prefix, description in default_sources:
        existing_source = db.find_allowed_source_by_prefix(path_prefix)
        if not existing_source:
            db.create_allowed_source(
                {
                    "path_prefix": path_prefix,
                    "description": description,
                    "enabled": True,
                    "created_at": datetime.utcnow(),
                }
            )
