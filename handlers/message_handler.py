import logging
import re
import unicodedata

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

        # Texto cru (sem a marcação do Telethon), usado no histórico e no alerta sem forward
        text = " ".join(event.message.message.split())[:500]
        link = message_link(event)
        await db.save_alert({"keywords": matched, "chat": chat_name, "text": text, "link": link})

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

            alert = summary.build_alert(
                matched, chat_name, sender_name, event.message.date, link,
                text=None if forwarded else text,
            )
            # Responde à mensagem encaminhada para os dois ficarem juntos no grupo
            await client.send_message(
                CONTROL_GROUP_ID, alert, parse_mode="html", link_preview=False,
                reply_to=forwarded.id if forwarded else None,
            )
        except Exception as e:
            logger.error("Falha ao enviar alerta (keywords=%s): %s", matched, e)
