import html
import logging
from datetime import datetime, timedelta

from telethon import TelegramClient, events

import database.mongodb as db
import summary
from config import CONTROL_GROUP_ID
from handlers.message_handler import match_keywords

logger = logging.getLogger(__name__)


def parse_keywords(arg: str) -> list[str]:
    """'Tenis, camiseta ,, tenis' -> ['tenis', 'camiseta'] (minúsculas, sem vazios nem repetidos)."""
    return list(dict.fromkeys(k.strip().lower() for k in arg.split(",") if k.strip()))


def _names(items: list[str]) -> str:
    return ", ".join(f"<b>{html.escape(k)}</b>" for k in items)


def register(client: TelegramClient) -> None:
    started_at = datetime.now(summary.BRT)

    def command(pattern: str):
        return events.NewMessage(chats=CONTROL_GROUP_ID, pattern=pattern)

    async def reply(event, text: str) -> None:
        await event.reply(text, parse_mode="html", link_preview=False)

    @client.on(command(r"^/listar\s*$"))
    async def cmd_listar(event):
        logger.info("Comando /listar recebido.")
        keywords = sorted(await db.get_keywords())
        if not keywords:
            await reply(event, "📭 Nenhuma palavra-chave cadastrada ainda.\n"
                               "Comece com <code>/adicionar tenis</code>.")
            return
        lista = "\n".join(f"• {html.escape(kw)}" for kw in keywords)
        await reply(event, f"📋 <b>Monitorando {summary.plural(len(keywords), 'palavra-chave', 'palavras-chave')}</b>\n\n{lista}")

    @client.on(command(r"^/adicionar\s+(.+)$"))
    async def cmd_adicionar(event):
        keywords = parse_keywords(event.pattern_match.group(1))
        logger.info("Comando /adicionar: %s", keywords)
        added, existing = [], []
        for kw in keywords:
            (added if await db.add_keyword(kw) else existing).append(kw)

        lines = []
        if len(added) == 1:
            lines.append(f"✅ Pronto! Agora estou monitorando {_names(added)}.")
        elif added:
            lines.append(f"✅ Pronto! Agora estou monitorando {len(added)} novas palavras: {_names(added)}.")
        if len(existing) == 1:
            lines.append(f"ℹ️ {_names(existing)} já estava na lista.")
        elif existing:
            lines.append(f"ℹ️ Já estavam na lista: {_names(existing)}.")
        await reply(event, "\n".join(lines) or "⚠️ Informe ao menos uma palavra. Ex.: <code>/adicionar tenis, camiseta</code>")

    @client.on(command(r"^/remover\s+(.+)$"))
    async def cmd_remover(event):
        keywords = parse_keywords(event.pattern_match.group(1))
        logger.info("Comando /remover: %s", keywords)
        removed, missing = [], []
        for kw in keywords:
            (removed if await db.remove_keyword(kw) else missing).append(kw)

        lines = []
        if len(removed) == 1:
            lines.append(f"🗑 Parei de monitorar {_names(removed)}.")
        elif removed:
            lines.append(f"🗑 Parei de monitorar {len(removed)} palavras: {_names(removed)}.")
        if len(missing) == 1:
            lines.append(f"❓ {_names(missing)} não está na lista. Confira com /listar.")
        elif missing:
            lines.append(f"❓ Não estavam na lista: {_names(missing)}. Confira com /listar.")
        await reply(event, "\n".join(lines) or "⚠️ Informe ao menos uma palavra. Ex.: <code>/remover tenis</code>")

    @client.on(command(r"^/resumo\s*$"))
    async def cmd_resumo(event):
        logger.info("Comando /resumo recebido.")
        await summary.send_summary(client)

    @client.on(command(r"^/buscar\s+(.+)$"))
    async def cmd_buscar(event):
        term = event.pattern_match.group(1).strip().lower()
        logger.info("Comando /buscar: '%s'", term)
        if not term:
            await reply(event, "⚠️ Diga o que procurar. Ex.: <code>/buscar tenis</code>")
            return
        days = db.ALERT_RETENTION_DAYS
        # ponytail: filtra em Python (ignora acentos igual ao monitor); ok para 30 dias de alertas
        alerts = await db.get_alerts_since(datetime.now(summary.BRT) - timedelta(days=days))
        found = [a for a in alerts if match_keywords(a["text"], [term])]
        for chunk in summary.split_message(summary.build_search(found, term, days)):
            await reply(event, chunk)

    @client.on(command(r"^/status\s*$"))
    async def cmd_status(event):
        logger.info("Comando /status recebido.")
        now = datetime.now(summary.BRT)
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
        await reply(event, summary.build_status(
            started_at=started_at,
            now=now,
            keyword_count=len(await db.get_keywords()),
            alerts_today=await db.count_alerts_since(midnight),
            last_alert=await db.get_last_alert(),
        ))

    @client.on(command(r"^/ajuda\s*$"))
    async def cmd_ajuda(event):
        logger.info("Comando /ajuda recebido.")
        await reply(event,
            "🤖 <b>Monitor de Promoções</b>\n"
            "Acompanho seus grupos e aviso aqui assim que aparecer uma palavra-chave cadastrada.\n\n"
            "🔎 <b>Palavras-chave</b>\n"
            "/adicionar &lt;palavras&gt; — começa a monitorar (separe várias com vírgula)\n"
            "/remover &lt;palavras&gt; — para de monitorar\n"
            "/listar — mostra tudo o que está sendo monitorado\n\n"
            "📊 <b>Promoções encontradas</b>\n"
            "/resumo — o que apareceu nas últimas 12h\n"
            f"/buscar &lt;termo&gt; — procura nos alertas dos últimos {db.ALERT_RETENTION_DAYS} dias\n"
            "Também envio um resumo automático todos os dias às 09:00 e às 21:00.\n\n"
            "⚙️ <b>Bot</b>\n"
            "/status — mostra se estou online e os números de hoje\n"
            "/ajuda — mostra esta mensagem\n\n"
            "💡 <b>Dicas</b>\n"
            "• Acentos e maiúsculas não importam: \"tenis\" encontra \"Tênis\"\n"
            "• O plural também conta: \"camiseta\" encontra \"camisetas\"\n"
            "• Várias de uma vez: <code>/adicionar tenis, camiseta, bermuda</code>"
        )
