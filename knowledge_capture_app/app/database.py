from urllib.parse import urlparse

import certifi
from pymongo import MongoClient
import dns.resolver

try:
    from app.config import settings
    from app.mongo_store import MongoRepository
except ModuleNotFoundError:
    from config import settings
    from mongo_store import MongoRepository


def _mongo_database_name() -> str:
    parsed = urlparse(settings.mongo_uri)
    database_name = parsed.path.lstrip("/")
    return database_name or "knowledge_db"


def _configure_dns_for_srv() -> None:
    if not settings.mongo_uri.startswith("mongodb+srv://"):
        return

    resolver = dns.resolver.Resolver(configure=True)
    if resolver.nameservers:
        return

    fallback = dns.resolver.Resolver(configure=False)
    fallback.nameservers = ["8.8.8.8", "1.1.1.1"]
    dns.resolver.default_resolver = fallback


def SessionLocal() -> MongoRepository:
    _configure_dns_for_srv()
    client = MongoClient(settings.mongo_uri, tlsCAFile=certifi.where())
    db = client[_mongo_database_name()]
    return MongoRepository(client, db)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
