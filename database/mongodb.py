import logging
from datetime import datetime, timezone

import motor.motor_asyncio

from config import MONGO_URI

logger = logging.getLogger(__name__)

_client: motor.motor_asyncio.AsyncIOMotorClient = None
_collection: motor.motor_asyncio.AsyncIOMotorCollection = None
_alerts: motor.motor_asyncio.AsyncIOMotorCollection = None
ALERT_RETENTION_DAYS = 30
# ponytail: cache em memória das keywords, válido enquanto só este processo altera a coleção.
# Se editar keywords direto no Mongo, reinicie o bot.
# keyword -> preço-alvo (None = sem alvo)
_keywords: dict[str, float | None] = {}


async def connect() -> None:
    global _client, _collection, _alerts, _keywords
    logger.info("Conectando ao MongoDB Atlas...")
    # tz_aware: datas lidas do Mongo voltam com fuso (UTC), prontas para converter p/ BRT
    _client = motor.motor_asyncio.AsyncIOMotorClient(MONGO_URI, tz_aware=True)
    db = _client["telegram_keyword_bot"]
    _collection = db["keywords"]
    _alerts = db["alerts"]
    # ping força a conexão real — confirma que o Atlas está acessível
    await _client.admin.command("ping")
    await _collection.create_index("keyword", unique=True)
    # TTL: o próprio Mongo apaga alertas mais antigos que ALERT_RETENTION_DAYS
    await _alerts.create_index("created_at", expireAfterSeconds=ALERT_RETENTION_DAYS * 86400)
    docs = await _collection.find({}, {"_id": 0, "keyword": 1, "max_price": 1}).to_list(length=None)
    _keywords = {doc["keyword"]: doc.get("max_price") for doc in docs}
    logger.info("MongoDB Atlas conectado. %d keywords carregadas.", len(_keywords))


async def get_keywords() -> list[str]:
    return list(_keywords)


async def get_targets() -> dict[str, float]:
    """Keywords que têm preço-alvo: {keyword: preço máximo}."""
    return {kw: price for kw, price in _keywords.items() if price is not None}


async def set_target(keyword: str, max_price: float) -> bool:
    """Define o preço-alvo, cadastrando a keyword se preciso. Retorna True se ela era nova."""
    keyword = keyword.lower().strip()
    now = datetime.now(timezone.utc)
    result = await _collection.update_one(
        {"keyword": keyword},
        {"$set": {"max_price": max_price, "updated_at": now}, "$setOnInsert": {"created_at": now}},
        upsert=True,
    )
    _keywords[keyword] = max_price
    logger.info("Alvo de '%s' definido em R$ %.2f", keyword, max_price)
    return result.upserted_id is not None


async def clear_target(keyword: str) -> bool:
    """Remove o preço-alvo (a keyword continua monitorada). Retorna False se ela não existe."""
    keyword = keyword.lower().strip()
    result = await _collection.update_one(
        {"keyword": keyword},
        {"$unset": {"max_price": ""}, "$set": {"updated_at": datetime.now(timezone.utc)}},
    )
    if result.matched_count == 0:
        return False
    _keywords[keyword] = None
    return True


async def save_alert(alert: dict) -> None:
    """Registra uma detecção para os resumos. Falha aqui não pode impedir o alerta."""
    try:
        await _alerts.insert_one({**alert, "created_at": datetime.now(timezone.utc)})
    except Exception as e:
        logger.error("Erro ao salvar alerta no histórico: %s", e)


async def get_alerts_since(since: datetime) -> list[dict]:
    cursor = _alerts.find({"created_at": {"$gte": since}}, {"_id": 0}).sort("created_at", 1)
    return await cursor.to_list(length=None)


async def count_alerts_since(since: datetime) -> int:
    return await _alerts.count_documents({"created_at": {"$gte": since}})


async def get_last_alert() -> dict | None:
    return await _alerts.find_one({}, {"_id": 0}, sort=[("created_at", -1)])


async def add_keyword(keyword: str) -> bool:
    """Adiciona uma nova palavra-chave com timestamps.
    
    - created_at: Quando foi adicionada
    - updated_at: Quando foi atualizada pela última vez
    """
    keyword = keyword.lower().strip()
    try:
        now = datetime.now(timezone.utc)
        await _collection.insert_one({
            "keyword": keyword,
            "created_at": now,
            "updated_at": now
        })
        _keywords[keyword] = None
        logger.info("Keyword adicionada: '%s' em %s", keyword, now.strftime("%d/%m/%Y %H:%M:%S"))
        return True
    except Exception as e:
        logger.warning("Keyword '%s' já existe ou erro ao inserir: %s", keyword, e)
        return False


async def remove_keyword(keyword: str) -> bool:
    keyword = keyword.lower().strip()
    result = await _collection.delete_one({"keyword": keyword})
    _keywords.pop(keyword, None)
    if result.deleted_count > 0:
        logger.info("Keyword removida: '%s'", keyword)
        return True
    logger.warning("Keyword não encontrada para remoção: '%s'", keyword)
    return False


async def get_session() -> str | None:
    """Recupera a sessão salva no MongoDB."""
    try:
        doc = await _client["telegram_keyword_bot"]["session"].find_one({"_id": "session"})
        if doc:
            logger.debug("✓ Sessão recuperada do MongoDB")
            return doc["value"]
        logger.warning("⚠️  Nenhuma sessão encontrada no MongoDB")
        return None
    except Exception as e:
        logger.error("Erro ao recuperar sessão: %s", e)
        return None


async def save_session(session_string: str) -> None:
    """Salva/atualiza a sessão no MongoDB com timestamps.
    
    - created_at: Criado apenas na primeira vez (não é atualizado)
    - updated_at: Atualizado toda vez que a sessão é salva
    """
    try:
        now = datetime.now(timezone.utc)
        await _client["telegram_keyword_bot"]["session"].update_one(
            {"_id": "session"},
            {
                "$set": {
                    "value": session_string,
                    "updated_at": now,
                    "expires_at": None  # Sessão StringSession não expira por timestamp
                },
                "$setOnInsert": {
                    "created_at": now  # Só adiciona se for novo documento
                }
            },
            upsert=True
        )
        logger.info("✓ Sessão atualizada em: %s", now.strftime("%d/%m/%Y %H:%M:%S"))
    except Exception as e:
        logger.error("❌ Erro ao salvar sessão no MongoDB: %s", e)