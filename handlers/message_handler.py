import logging
import re
import unicodedata
from datetime import timezone, timedelta

from telethon import TelegramClient, events
from telethon.utils import get_display_name

import database.mongodb as db
from config import CONTROL_GROUP_ID

logger = logging.getLogger(__name__)
BRT = timezone(timedelta(hours=-3))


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


def message_link(event) -> str | None:
    """Link t.me para a mensagem original. Grupos básicos e chats privados não têm link."""
    username = getattr(event.chat, "username", None)
    if username:
        return f"https://t.me/{username}/{event.message.id}"
    chat_id = str(event.chat_id)
    if chat_id.startswith("-100"):  # supergrupo/canal privado: só abre para quem é membro
        return f"https://t.me/c/{chat_id[4:]}/{event.message.id}"
    return None


def register(client: TelegramClient) -> None:
    @client.on(events.NewMessage(incoming=True))
    async def handle_message(event):
        # Ignora o grupo de controle e mensagens sem texto
        if event.chat_id == CONTROL_GROUP_ID or not event.message.text:
            return

        matched = match_keywords(event.message.text, await db.get_keywords())
        if not matched:
            return

        chat_name = get_display_name(event.chat) or str(event.chat_id)
        logger.info("Match encontrado em '%s': keywords=%s", chat_name, matched)

        # Histórico para o resumo de 12h (texto cru, sem a marcação do Telethon)
        await db.save_alert({
            "keywords": matched,
            "chat": chat_name,
            "text": " ".join(event.message.message.split())[:500],
            "link": message_link(event),
        })

        # Chats com conteúdo protegido não permitem forward; o alerta segue mesmo assim
        try:
            await client.forward_messages(CONTROL_GROUP_ID, event.message)
        except Exception as e:
            logger.warning("Falha ao encaminhar mensagem de '%s': %s", chat_name, e)

        try:
            # Remetente pode ser User ou Channel (posts de canal / admin anônimo)
            sender = await event.get_sender()
            sender_name = get_display_name(sender) if sender else ""
            username = getattr(sender, "username", None)
            if username:
                sender_name += f" (@{username})"

            date_str = event.message.date.astimezone(BRT).strftime("%d/%m/%Y %H:%M")

            alert = f"🔔 Palavra(s) detectada(s): {', '.join(matched)}\n📍 Chat: {chat_name}"
            if sender_name:
                alert += f"\n👤 De: {sender_name}"
            alert += f"\n🕐 {date_str}"

            # parse_mode=None: nomes com _ ou * não viram formatação
            await client.send_message(CONTROL_GROUP_ID, alert, parse_mode=None)
        except Exception as e:
            logger.error("Falha ao enviar alerta (keywords=%s): %s", matched, e)
