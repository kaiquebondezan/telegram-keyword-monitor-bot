import html
import logging
import re
from datetime import datetime

from telethon import TelegramClient, events
from telethon.errors import FloodWaitError

import database.mongodb as db
import summary
from config import CONTROL_GROUP_ID
from handlers.message_handler import SEARCH_DAYS, TARGET_FLOOR, parse_brl, search_recent

logger = logging.getLogger(__name__)

_TARGET_SET = re.compile(
    r"^(.+?)\s+at[eé]\s+(?:r\$\s*)?(\d{1,3}(?:\.\d{3})+|\d+)(?:,(\d{1,2}))?\s*$", re.IGNORECASE)
_TARGET_CLEAR = re.compile(r"^(.+?)\s+sem\s+alvo\s*$", re.IGNORECASE)


def parse_keywords(arg: str) -> list[str]:
    """'Tenis, camiseta ,, tenis' -> ['tenis', 'camiseta'] (minúsculas, sem vazios nem repetidos)."""
    return list(dict.fromkeys(k.strip().lower() for k in arg.split(",") if k.strip()))


def parse_target(arg: str) -> tuple[str, float | None] | None:
    """'playstation 5 até 3.000' -> ('playstation 5', 3000.0); 'ps5 sem alvo' -> ('ps5', None);
    qualquer outra coisa -> None."""
    arg = arg.strip()
    if m := _TARGET_CLEAR.match(arg):
        return m.group(1).strip().lower(), None
    if (m := _TARGET_SET.match(arg)) and (price := parse_brl(m.group(2), m.group(3))) > 0:
        return m.group(1).strip().lower(), price
    return None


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
        targets = await db.get_targets()
        lista = "\n".join(
            f"• {html.escape(kw)}" + (f"  🎯 até {summary.brl(targets[kw])}" if kw in targets else "")
            for kw in keywords
        )
        await reply(event,
            f"📋 <b>Suas palavras-chave</b> ({len(keywords)})\n\n{lista}\n\n"
            "<i>Use /adicionar ou /remover para mudar a lista, e /alvo para definir um preço-alvo.</i>")

    @client.on(command("alvo", args=True))
    async def cmd_alvo(event):
        arg = event.pattern_match.group(1) or ""
        logger.info("Comando /alvo: '%s'", arg)
        parsed = parse_target(arg)
        targets = await db.get_targets()

        if parsed is None:
            lines = [
                "🎯 <b>Preço-alvo</b>",
                "Te aviso com destaque, e fixo o alerta no topo do grupo, quando a promoção "
                "sair por até o valor que você definir.",
                "",
                "<code>/alvo playstation 5 até 3000</code>",
                "<code>/alvo iphone 15 até 4.500,00</code>",
                "<code>/alvo playstation 5 sem alvo</code>",
            ]
            if targets:
                lines += ["", "<b>Seus alvos agora:</b>"]
                lines += [f"• {html.escape(kw)}  até {summary.brl(p)}" for kw, p in sorted(targets.items())]
            await reply(event, "\n".join(lines))
            return

        keyword, price = parsed
        name = f"<b>{html.escape(keyword)}</b>"
        if price is None:
            if await db.clear_target(keyword):
                await reply(event, f"✅ Tirei o alvo de {name}. Continuo monitorando a palavra normalmente.")
            else:
                await reply(event, f"🤔 Não achei {name} na sua lista. Confira com /listar.")
            return

        previous = targets.get(keyword)
        was_new = await db.set_target(keyword, price)
        if previous is not None:
            first = f"🎯 Alvo de {name} atualizado: de {summary.brl(previous)} para <b>{summary.brl(price)}</b>."
        elif was_new:
            first = (f"🎯 Pronto! Passei a monitorar {name} e te aviso com destaque quando aparecer "
                     f"por até <b>{summary.brl(price)}</b>.")
        else:
            first = f"🎯 Pronto! Te aviso com destaque quando {name} aparecer por até <b>{summary.brl(price)}</b>."
        await reply(event,
            f"{first}\n\n"
            "<i>Os alertas normais continuam chegando para qualquer preço. "
            f"Valores abaixo de {summary.brl(price * TARGET_FLOOR)} são ignorados, "
            "porque costumam ser frete, cupom ou parcela.</i>")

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
        if added:
            await send_previews(event, added)

    async def send_previews(event, keywords: list[str]) -> None:
        """Depois do /adicionar: as promoções mais recentes de cada palavra nova, numa mensagem só."""
        # ponytail: prévia só das 5 primeiras palavras, para não esbarrar no limite de buscas do Telegram
        per_keyword = 3 if len(keywords) == 1 else 2
        now = datetime.now(summary.BRT)
        previews = []
        for kw in keywords[:5]:
            try:
                results = await search_recent(client, kw, limit=per_keyword)
            except Exception as e:
                logger.warning("Prévia de '%s' falhou: %s", kw, e)
                break
            previews.append(summary.build_preview(kw, results, SEARCH_DAYS, now))
        for chunk in summary.split_message("\n\n".join(previews)) if previews else []:
            await reply(event, chunk)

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
        try:
            results = await search_recent(client, term, max_price=(await db.get_targets()).get(term))
        except FloodWaitError as e:
            await reply(event, f"⏳ O Telegram pediu uma pausa nas buscas. Tente de novo em {e.seconds}s.")
            return
        registered = term in await db.get_keywords()
        text = summary.build_search(results, term, SEARCH_DAYS, datetime.now(summary.BRT), registered)
        for chunk in summary.split_message(text):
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
            "🎯 <b>Preço-alvo</b>\n"
            "/alvo <i>palavra</i> até <i>valor</i> — alerta em destaque, fixado no topo, quando o preço chegar lá\n"
            "/alvo <i>palavra</i> sem alvo — volta ao alerta normal\n\n"
            "📊 <b>O que já apareceu</b>\n"
            "/resumo — promoções das últimas 12h\n"
            f"/buscar <i>termo</i> — procura em todos os seus grupos (últimos {SEARCH_DAYS} dias), mesmo sem estar na lista\n"
            "<i>Todo dia às 09:00 e às 21:00 eu mando um resumo automático.</i>\n\n"
            "⚙️ <b>Bot</b>\n"
            "/status — confere se está tudo funcionando\n"
            "/ajuda — mostra esta mensagem\n\n"
            "💡 <b>Dicas</b>\n"
            "• Várias de uma vez: <code>/adicionar tenis, camiseta, air fryer</code>\n"
            "• Acento e maiúscula não importam: <i>tenis</i> encontra “Tênis”\n"
            "• Plural também conta: <i>camiseta</i> encontra “camisetas”"
        )
