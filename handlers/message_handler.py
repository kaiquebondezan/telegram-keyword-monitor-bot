import logging
import re
import time
import unicodedata
from datetime import datetime, timedelta, timezone

from telethon import TelegramClient, events
from telethon.utils import get_display_name

import database.mongodb as db
import summary
from config import CONTROL_GROUP_ID

logger = logging.getLogger(__name__)


def _normalize(s: str) -> str:
    """Minúsculas e sem acentos: "Tênis" -> "tenis"."""
    s = unicodedata.normalize("NFKD", s.lower())
    return "".join(c for c in s if not unicodedata.combining(c))


def match_keywords(text: str, keywords: list[str]) -> list[str]:
    """Keywords que aparecem no início de uma palavra, ignorando acentos.

    "tenis" casa com "Tênis"; "camiseta" casa com "camisetas"; "ia" não casa com "família".
    """
    text = _normalize(text)
    return [kw for kw in keywords if re.search(rf"(?<!\w){re.escape(_normalize(kw))}", text)]


def message_link(chat, chat_id: int, msg_id: int) -> str | None:
    """Link t.me para a mensagem original. Grupos básicos e chats privados não têm link."""
    username = getattr(chat, "username", None)
    if username:
        return f"https://t.me/{username}/{msg_id}"
    chat_id = str(chat_id)
    if chat_id.startswith("-100"):  # supergrupo/canal privado: só abre para quem é membro
        return f"https://t.me/c/{chat_id[4:]}/{msg_id}"
    return None


# R$ 2.899,90 · R$2899 · R$ 3.000 (texto já normalizado: minúsculo e sem acento)
_PRICE = re.compile(r"r\$\s*(\d{1,3}(?:\.\d{3})+|\d+)(?:,(\d{1,2}))?")
# Imediatamente antes do R$: parcela ("12x de", "10 vezes sem juros de") ou desconto/frete
_NOT_PRICE_BEFORE = re.compile(
    r"(\d+\s*[x×]|\d+\s*(vezes|parcelas?))\s*(sem juros\s*)?(de\s*)?$"
    r"|(cupom|cashback|desconto|economia|economize|frete)\s*(de\s*)?$"
)
# Logo depois do valor: "R$ 200 OFF", "R$ 50 de desconto"
_NOT_PRICE_AFTER = re.compile(r"^\s*(off\b|de desconto|de cashback|de economia)")
# Valores abaixo de 30% do alvo são ignorados: frete, cupom, parcela ou acessório que escapou
TARGET_FLOOR = 0.3
TARGET_DEDUP_SECONDS = 6 * 3600


def extract_prices(text: str) -> list[float]:
    """Valores em R$ da mensagem, sem parcelas e sem valores de desconto."""
    low = _normalize(text)
    prices = []
    for m in _PRICE.finditer(low):
        if _NOT_PRICE_BEFORE.search(low[max(0, m.start() - 30):m.start()]):
            continue
        if _NOT_PRICE_AFTER.search(low[m.end():m.end() + 20]):
            continue
        prices.append(parse_brl(m.group(1), m.group(2)))
    return prices


def parse_brl(integer: str, cents: str | None) -> float:
    """('2.899', '90') -> 2899.9"""
    return float(integer.replace(".", "")) + float(f"0.{cents or 0}")


def target_price(text: str, max_price: float) -> float | None:
    """Menor preço da mensagem entre 30% do alvo e o alvo; None se nenhum."""
    candidates = [p for p in extract_prices(text) if max_price * TARGET_FLOOR <= p <= max_price]
    return min(candidates) if candidates else None


def main_price(text: str) -> float | None:
    """Preço do produto quando não há alvo: o menor valor que não seja pequeno demais perto do
    maior (descarta "frete grátis acima de R$ 99" numa mensagem de R$ 3.499)."""
    prices = extract_prices(text)
    if not prices:
        return None
    return min(p for p in prices if p >= max(prices) * TARGET_FLOOR)


SEARCH_DAYS = 7


async def search_recent(
    client: TelegramClient, term: str, max_price: float | None = None, limit: int = 10
) -> list[dict]:
    """Promoções recentes com `term` nos grupos e canais em que a conta está, pela busca global
    do Telegram. Mais recentes primeiro; repostagens do mesmo texto aparecem uma vez só.
    Pode levantar FloodWaitError se o Telegram pedir pausa nas buscas."""
    since = datetime.now(timezone.utc) - timedelta(days=SEARCH_DAYS)
    results, seen = [], set()
    # ponytail: olha no máximo 200 mensagens da busca; termos muito comuns podem ficar com menos de `limit`
    async for msg in client.iter_messages(None, search=term, limit=200):
        if msg.date < since or len(results) >= limit:
            break
        raw = msg.message or ""
        # Mesmas regras do monitor: sem conversas privadas, sem o grupo de controle, sem o que a conta enviou
        if msg.is_private or msg.out or msg.chat_id == CONTROL_GROUP_ID or not match_keywords(raw, [term]):
            continue
        text = " ".join(raw.split())[:500]
        key = _normalize(text)[:80]
        if key in seen:
            continue
        seen.add(key)
        results.append({
            "chat": get_display_name(msg.chat) or str(msg.chat_id),
            "text": text,
            "link": message_link(msg.chat, msg.chat_id, msg.id),
            "created_at": msg.date,
            "price": main_price(raw),
            "in_target": max_price is not None and target_price(raw, max_price) is not None,
        })
    return results


# ponytail: memória do processo; reinício zera (no pior caso, um alerta de alvo repetido)
_recent_hits: dict[tuple[str, float], float] = {}


def _first_target_hit(keyword: str, price: float) -> bool:
    """A mesma promoção repostada em vários grupos (mesma keyword e preço) só gera um alerta
    de preço-alvo a cada 6h; as repetições viram alerta normal."""
    now = time.monotonic()
    for key, seen in list(_recent_hits.items()):
        if now - seen > TARGET_DEDUP_SECONDS:
            del _recent_hits[key]
    if (keyword, price) in _recent_hits:
        return False
    _recent_hits[(keyword, price)] = now
    return True


_last_pinned: int | None = None


async def _pin(client: TelegramClient, message) -> None:
    """Fixa o alerta de preço-alvo no topo do grupo e desafixa o anterior."""
    global _last_pinned
    try:
        if _last_pinned:
            await client.unpin_message(CONTROL_GROUP_ID, _last_pinned)
        await client.pin_message(CONTROL_GROUP_ID, message, notify=False)
        _last_pinned = message.id
    except Exception as e:
        logger.warning("Não foi possível fixar o alerta de preço-alvo: %s", e)


def register(client: TelegramClient) -> None:
    @client.on(events.NewMessage(incoming=True))
    async def handle_message(event):
        # Texto cru: `.text` traz a marcação markdown do Telethon (itálico vira "__ps5__"), e o "_"
        # conta como letra na regra de início de palavra; com ele, palavras formatadas não davam alerta
        raw = event.message.message or ""

        # Ignora o grupo de controle e mensagens sem texto
        if event.chat_id == CONTROL_GROUP_ID or not raw:
            return

        matched = match_keywords(raw, await db.get_keywords())
        if not matched:
            return

        chat_name = get_display_name(event.chat) or str(event.chat_id)
        logger.info("Match encontrado em '%s': keywords=%s", chat_name, matched)

        text = " ".join(raw.split())[:500]
        link = message_link(event.chat, event.chat_id, event.message.id)

        # Preço-alvo: keywords com alvo cujo preço na mensagem ficou dentro da faixa
        targets = await db.get_targets()
        hits = []
        for kw in matched:
            price = target_price(raw, targets[kw]) if kw in targets else None
            if price is not None and _first_target_hit(kw, price):
                hits.append({"keyword": kw, "price": price, "max_price": targets[kw]})
        if hits:
            logger.info("🎯 Preço-alvo atingido em '%s': %s", chat_name, hits)

        await db.save_alert({
            "keywords": matched, "chat": chat_name, "text": text, "link": link,
            "prices": extract_prices(raw), "target_hits": hits,
            "chat_id": event.chat_id, "msg_id": event.message.id,
        })

        # Chats com conteúdo protegido não permitem forward; o alerta segue mesmo assim
        forwarded = None
        try:
            forwarded = await client.forward_messages(CONTROL_GROUP_ID, event.message)
        except Exception as e:
            logger.warning("Falha ao encaminhar mensagem de '%s': %s", chat_name, e)

        try:
            # Remetente pode ser User ou Channel; em posts de canal é o próprio canal (não repete)
            sender = await event.get_sender()
            sender_name = ""
            if sender and get_display_name(sender) != chat_name:
                sender_name = get_display_name(sender)
                if getattr(sender, "username", None):
                    sender_name += f" (@{sender.username})"

            snippet = None if forwarded else text
            if hits:
                others = [kw for kw in matched if kw not in {h["keyword"] for h in hits}]
                alert = summary.build_target_alert(
                    hits, others, chat_name, sender_name, event.message.date, link, text=snippet)
            else:
                alert = summary.build_alert(
                    matched, chat_name, sender_name, event.message.date, link, text=snippet)
            # Responde à mensagem encaminhada para os dois ficarem juntos no grupo
            sent = await client.send_message(
                CONTROL_GROUP_ID, alert, parse_mode="html", link_preview=False,
                reply_to=forwarded.id if forwarded else None,
            )
        except Exception as e:
            logger.error("Falha ao enviar alerta (keywords=%s): %s", matched, e)
            return

        if hits:
            await _pin(client, sent)
