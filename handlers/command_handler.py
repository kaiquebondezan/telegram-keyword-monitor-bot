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


def _kw_count(n: int) -> str:
    return summary.plural(n, "palavra-chave", "palavras-chave")


def register(client: TelegramClient) -> None:
    started_at = datetime.now(summary.BRT)

    def command(name: str, args: bool = False):
        # Com args, aceita o comando sozinho também, para responder com um exemplo de uso
        pattern = rf"^/{name}(?:\s+(.*))?$" if args else rf"^/{name}\s*$"
        return events.NewMessage(chats=CONTROL_GROUP_ID, pattern=pattern)

    async def reply(event, text: str) -> None:
        await event.reply(text, parse_mode="html", link_preview=False)

    @client.on(command("listar"))
    async def cmd_listar(event):
        logger.info("Comando /listar recebido.")
        keywords = sorted(await db.get_keywords())
        if not keywords:
            await reply(event,
                "📭 <b>Sua lista está vazia</b>\n\n"
                "Adicione o que você quer acompanhar, por exemplo:\n"
                "<code>/adicionar tenis, camiseta</code>")
            return
        lista = "\n".join(f"• {html.escape(kw)}" for kw in keywords)
        await reply(event,
            f"📋 <b>Suas palavras-chave</b> ({len(keywords)})\n\n{lista}\n\n"
            "<i>Use /adicionar ou /remover para mudar a lista.</i>")

    @client.on(command("adicionar", args=True))
    async def cmd_adicionar(event):
        keywords = parse_keywords(event.pattern_match.group(1) or "")
        logger.info("Comando /adicionar: %s", keywords)
        if not keywords:
            await reply(event,
                "✍️ Faltou dizer o que monitorar. Exemplos:\n"
                "<code>/adicionar tenis</code>\n"
                "<code>/adicionar tenis, camiseta, air fryer</code>")
            return

        added, existing = [], []
        for kw in keywords:
            (added if await db.add_keyword(kw) else existing).append(kw)

        lines = []
        if len(added) == 1:
            lines.append(f"✅ Pronto, adicionei {_names(added)}!")
        elif added:
            lines.append(f"✅ Pronto, adicionei {len(added)} palavras: {_names(added)}")
        if len(existing) == 1:
            lines.append(f"ℹ️ {_names(existing)} já estava na sua lista.")
        elif existing:
            lines.append(f"ℹ️ Já estavam na sua lista: {_names(existing)}")
        if added:
            total = len(await db.get_keywords())
            lines += ["", f"<i>Assim que aparecer em algum grupo, te aviso aqui. Agora são {_kw_count(total)} no radar.</i>"]
        await reply(event, "\n".join(lines))

    @client.on(command("remover", args=True))
    async def cmd_remover(event):
        keywords = parse_keywords(event.pattern_match.group(1) or "")
        logger.info("Comando /remover: %s", keywords)
        if not keywords:
            await reply(event,
                "✍️ Faltou dizer o que remover. Exemplo:\n"
                "<code>/remover tenis</code>\n\n"
                "<i>Veja sua lista com /listar.</i>")
            return

        removed, missing = [], []
        for kw in keywords:
            (removed if await db.remove_keyword(kw) else missing).append(kw)

        lines = []
        if len(removed) == 1:
            lines.append(f"🗑 Pronto, removi {_names(removed)}. Não aviso mais sobre ela.")
        elif removed:
            lines.append(f"🗑 Pronto, removi {len(removed)} palavras: {_names(removed)}")
        if len(missing) == 1:
            lines.append(f"🤔 Não achei {_names(missing)} na sua lista.")
        elif missing:
            lines.append(f"🤔 Não achei na sua lista: {_names(missing)}")
        if removed:
            total = len(await db.get_keywords())
            footer = f"Restam {_kw_count(total)} no radar." if total else "Sua lista ficou vazia."
            lines += ["", f"<i>{footer}</i>"]
        elif missing:
            lines += ["", "<i>Confira como estão escritas com /listar.</i>"]
        await reply(event, "\n".join(lines))

    @client.on(command("resumo"))
    async def cmd_resumo(event):
        logger.info("Comando /resumo recebido.")
        await summary.send_summary(client)

    @client.on(command("buscar", args=True))
    async def cmd_buscar(event):
        term = (event.pattern_match.group(1) or "").strip().lower()
        logger.info("Comando /buscar: '%s'", term)
        if not term:
            await reply(event,
                "✍️ Faltou dizer o que procurar. Exemplo:\n"
                "<code>/buscar tenis</code>")
            return
        days = db.ALERT_RETENTION_DAYS
        # ponytail: filtra em Python (ignora acentos igual ao monitor); ok para 30 dias de alertas
        alerts = await db.get_alerts_since(datetime.now(summary.BRT) - timedelta(days=days))
        found = [a for a in alerts if match_keywords(a["text"], [term])]
        for chunk in summary.split_message(summary.build_search(found, term, days)):
            await reply(event, chunk)

    @client.on(command("status"))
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

    @client.on(command("ajuda"))
    async def cmd_ajuda(event):
        logger.info("Comando /ajuda recebido.")
        await reply(event,
            "🤖 <b>Monitor de Promoções</b>\n"
            "Fico de olho nos seus grupos e aviso aqui quando aparecer algo da sua lista.\n\n"
            "🔎 <b>Sua lista</b>\n"
            "/adicionar <i>palavras</i> — começa a monitorar\n"
            "/remover <i>palavras</i> — para de monitorar\n"
            "/listar — mostra o que está no radar\n\n"
            "📊 <b>O que já apareceu</b>\n"
            "/resumo — promoções das últimas 12h\n"
            f"/buscar <i>termo</i> — procura nos últimos {db.ALERT_RETENTION_DAYS} dias\n"
            "<i>Todo dia às 09:00 e às 21:00 eu mando um resumo automático.</i>\n\n"
            "⚙️ <b>Bot</b>\n"
            "/status — confere se está tudo funcionando\n"
            "/ajuda — mostra esta mensagem\n\n"
            "💡 <b>Dicas</b>\n"
            "• Várias de uma vez: <code>/adicionar tenis, camiseta, air fryer</code>\n"
            "• Acento e maiúscula não importam: <i>tenis</i> encontra “Tênis”\n"
            "• Plural também conta: <i>camiseta</i> encontra “camisetas”"
        )
