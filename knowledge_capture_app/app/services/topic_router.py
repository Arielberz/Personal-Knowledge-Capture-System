try:
    from app.mongo_store import MongoRepository
    from app.models import Topic
except ModuleNotFoundError:
    from mongo_store import MongoRepository
    from models import Topic


def route_topic(db: MongoRepository, file_type: str, text_blob: str) -> Topic | None:
    topic_candidates = db.list_topics()
    normalized_blob = " ".join((text_blob or "").lower().split())

    if not topic_candidates or not normalized_blob:
        return None

    stop_words = {
        "and",
        "the",
        "for",
        "with",
        "from",
        "into",
        "this",
        "that",
        "are",
        "was",
        "were",
        "you",
        "your",
        "about",
        "what",
        "which",
        "where",
        "when",
        "why",
        "how",
        "all",
        "any",
    }

    def _tokens(text: str) -> set[str]:
        separators = [",", ".", "-", "_", "/", "\\n", "\\t", "(", ")", ":", ";", "|"]
        normalized = text.lower()
        for sep in separators:
            normalized = normalized.replace(sep, " ")
        return {part for part in normalized.split() if len(part) >= 3 and part not in stop_words}

    blob_tokens = _tokens(normalized_blob)

    keyword_map = {
        "AI Infrastructure": {"ai", "gpu", "data center", "cloud", "backlog", "capex", "inference", "training"},
        "Market Valuation": {"p/e", "valuation", "earnings", "multiple", "forward", "discount", "dcf"},
        "ETF and Market Structure": {
            "etf",
            "index",
            "rebalancing",
            "tracking",
            "arbitrage",
            "stock",
            "finance",
            "financial",
            "market",
            "s&p",
            "sp500",
            "snp500",
            "nasdaq",
            "dow",
            "chart",
            "candlestick",
        },
    }

    best_topic: Topic | None = None
    best_score = 0

    for topic in topic_candidates:
        score = 0
        name_keyword_score = 0

        name_tokens = _tokens(topic.name)
        description_tokens = _tokens(topic.description or "")

        name_matches = len(name_tokens.intersection(blob_tokens))
        name_keyword_score += 3 * name_matches

        description_score = 2 * len(description_tokens.intersection(blob_tokens))

        for keyword in keyword_map.get(topic.name, set()):
            if " " in keyword:
                if keyword in normalized_blob:
                    name_keyword_score += 3
            elif keyword in blob_tokens:
                name_keyword_score += 3

        if file_type == "chat_export" and ({"chat", "conversation"}.intersection(name_tokens)):
            name_keyword_score += 2
        if file_type == "pdf" and ({"report", "research", "paper"}.intersection(name_tokens)):
            name_keyword_score += 1
        if file_type == "note" and ({"note", "notes", "idea", "ideas"}.intersection(name_tokens)):
            name_keyword_score += 1

        score = name_keyword_score
        # Description is supportive evidence only, never the sole reason for assignment.
        if name_keyword_score > 0:
            score += description_score

        if score > best_score:
            best_score = score
            best_topic = topic

    # Do not force unrelated topic assignment. Keep unassigned when confidence is too low.
    return best_topic if best_score >= 2 else None


def route_or_create_topic(
    db: MongoRepository,
    file_type: str,
    text_blob: str,
    category: str | None = None,
    auto_create: bool = True,
) -> Topic | None:
    matched = route_topic(db, file_type, text_blob)
    if matched is not None:
        return matched

    if not auto_create:
        return None

    raw_category = (category or "").strip()
    if not raw_category:
        return None

    normalized = " ".join(raw_category.split())
    normalized_lower = normalized.lower()
    blocked = {"general", "uncategorized", "visual", "other", "misc", "none"}
    if normalized_lower in blocked:
        return None

    existing = db.find_topic_by_name_ci(normalized)
    if existing is not None:
        return existing

    return db.create_topic(
        name=normalized.title(),
        description="Auto-created from AI category.",
        importance_score=5.0,
    )
