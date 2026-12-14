"""Resumo das promoções detectadas: automático às 09h e 21h (BRT) e sob demanda via /resumo."""

import asyncio
import html
import logging
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import database.mongodb as db
from config import CONTROL_GROUP_ID

logger = logging.getLogger(__name__)

BRT = timezone(timedelta(hours=-3))  # Brasil não tem horário de verão desde 2019
SUMMARY_HOURS = (9, 21)
WINDOW = timedelta(hours=12)
MAX_PER_KEYWORD = 10
SNIPPET_LEN = 90
TELEGRAM_LIMIT = 4096


def plural(n: int, singular: str, plural: str) -> str:
    return f"{n} {singular if n == 1 else plural}"


def next_run(now: datetime) -> datetime:
    """Próximo horário de resumo estritamente depois de `now`, em BRT."""
    now = now.astimezone(BRT)
    for days in (0, 1):
        day = now + timedelta(days=days)
        for hour in SUMMARY_HOURS:
            run = day.replace(hour=hour, minute=0, second=0, microsecond=0)
            if run > now:
                return run
    raise AssertionError("inalcançável: sempre há um horário nas próximas 24h")


def _when(dt: datetime, ref: datetime) -> str:
    """'14:05' se for no mesmo dia de `ref`, senão 'ontem, 22:14'."""
    dt = dt.astimezone(BRT)
    return f"{dt:%H:%M}" if dt.date() == ref.date() else f"ontem, {dt:%H:%M}"


def _day_label(dt: datetime, ref: datetime) -> str:
    """'hoje às 14:05', 'ontem às 22:14' ou '03/12 às 09:30'."""
    dt, ref = dt.astimezone(BRT), ref.astimezone(BRT)
    if dt.date() == ref.date():
        day = "hoje"
    elif dt.date() == (ref - timedelta(days=1)).date():
        day = "ontem"
    else:
        day = f"{dt:%d/%m}"
    return f"{day} às {dt:%H:%M}"


def _duration(delta: timedelta) -> str:
    """'2 dias e 3h', '3h e 12min', '12min'."""
    minutes = int(delta.total_seconds() // 60)
    days, rest = divmod(minutes, 24 * 60)
    hours, mins = divmod(rest, 60)
    if days:
        return plural(days, "dia", "dias") + (f" e {hours}h" if hours else "")
    if hours:
        return f"{hours}h" + (f" e {mins}min" if mins else "")
    return f"{mins}min" if mins else "menos de 1min"


def _snippet(text: str) -> str:
    if len(text) > SNIPPET_LEN:
        text = text[:SNIPPET_LEN].rstrip() + "…"
    return html.escape(text)


def _item_lines(alert: dict, when: str) -> list[str]:
    """Duas linhas por promoção: texto (com link, se houver) e 'chat · quando'."""
    snippet = _snippet(alert["text"])
    link = alert.get("link")
    first = f'• <a href="{html.escape(link)}">{snippet}</a>' if link else f"• {snippet}"
    return [first, f"   <i>{html.escape(alert['chat'])} · {when}</i>"]


def _next_label(now: datetime) -> str:
    """'hoje às 21:00' / 'amanhã às 09:00' para o próximo resumo automático."""
    nxt, now = next_run(now), now.astimezone(BRT)
    return f"{'hoje' if nxt.date() == now.date() else 'amanhã'} às {nxt:%H:%M}"


def brl(value: float) -> str:
    """2899.9 -> 'R$ 2.899,90'; 3000 -> 'R$ 3.000'."""
    s = f"{value:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
    return f"R$ {s[:-3] if s.endswith(',00') else s}"


def _origin_lines(
    chat: str, sender: str, when: datetime, link: str | None, text: str | None, link_label: str
) -> tuple[list[str], list[str]]:
    """Trecho (só sem forward), origem da mensagem e o aviso final, comuns aos dois alertas."""
    head = [f"📝 <i>{_snippet(text)}</i>", ""] if text is not None else []
    body = [f"📍 {html.escape(chat)}"]
    if sender:
        body.append(f"👤 {html.escape(sender)}")
    body.append(f"🕐 {when.astimezone(BRT):%d/%m às %H:%M}")
    if link:
        body.append(f'🔗 <a href="{html.escape(link)}">{link_label}</a>')
    if text is not None:
        body += ["", "<i>Esse grupo não permite encaminhar mensagens, por isso mando só o trecho.</i>"]
    return head, body


def build_alert(
    keywords: list[str], chat: str, sender: str, when: datetime, link: str | None,
    text: str | None = None,
) -> str:
    """Alerta enviado logo abaixo da mensagem encaminhada.
    `text` só é passado quando o encaminhamento falhou (grupo com conteúdo protegido)."""
    head, body = _origin_lines(chat, sender, when, link, text, "Abrir mensagem original")
    return "\n".join([f"🔔 <b>Achei: {', '.join(html.escape(k) for k in keywords)}</b>", "", *head, *body])


def build_target_alert(
    hits: list[dict], others: list[str], chat: str, sender: str, when: datetime,
    link: str | None, text: str | None = None,
) -> str:
    """Alerta de preço-alvo: mais chamativo, fixado no topo do grupo.
    `hits`: [{"keyword", "price", "max_price"}]; `others`: keywords encontradas sem alvo atingido."""
    lines = ["🚨🚨🚨 <b>PREÇO-ALVO ATINGIDO</b> 🚨🚨🚨", ""]
    for hit in hits:
        gap = hit["max_price"] - hit["price"]
        diff = f"{brl(gap)} abaixo" if gap >= 0.01 else "exatamente no alvo"
        lines += [
            f"🎯 <b>{html.escape(hit['keyword'])}</b>",
            f"💰 <b>{brl(hit['price'])}</b>",
            f"📉 Seu alvo: até {brl(hit['max_price'])} <i>({diff})</i>",
            "",
        ]
    if others:
        lines += [f"🔔 Também achei: {', '.join(html.escape(k) for k in others)}", ""]
    head, body = _origin_lines(chat, sender, when, link, text, "Abrir promoção")
    lines += [*head, *body, "", "<i>Preço lido automaticamente do texto. Confira na promoção antes de comprar.</i>"]
    return "\n".join(lines)


def build_startup(keyword_count: int, now: datetime) -> str:
    """Mensagem enviada ao grupo de controle quando o bot sobe."""
    if keyword_count == 0:
        watching = "Ainda não há palavras-chave cadastradas. Comece com <code>/adicionar tenis</code>."
    else:
        watching = f"🔎 Monitorando {plural(keyword_count, 'palavra-chave', 'palavras-chave')}"
    return (
        "🟢 <b>Bot no ar!</b>\n\n"
        f"{watching}\n"
        f"📊 Próximo resumo: {_next_label(now)}\n\n"
        "<i>Digite /ajuda para ver os comandos.</i>"
    )


def build_summary(
    alerts: list[dict], start: datetime, end: datetime, keyword_count: int, scheduled: bool = False
) -> str:
    """Monta o texto do resumo (HTML do Telegram). `scheduled`: envio das 09h/21h, com saudação."""
    start, end = start.astimezone(BRT), end.astimezone(BRT)

    if scheduled and end.hour < 12:
        title = "☀️ <b>Bom dia! Seu resumo da noite</b>"
    elif scheduled:
        title = "🌙 <b>Boa noite! Seu resumo do dia</b>"
    else:
        title = "📊 <b>Resumo das últimas 12h</b>"
    header = f"{title}\n<i>{start:%d/%m %H:%M} → {end:%d/%m %H:%M}</i>"
    footer = f"⏰ Próximo resumo: {_next_label(end)}"

    if not alerts:
        if keyword_count == 0:
            body = (
                "🔕 Você ainda não tem palavras-chave cadastradas, então não há nada para monitorar.\n"
                "Comece com <code>/adicionar tenis</code>, por exemplo."
            )
        else:
            kws = plural(keyword_count, "palavra-chave", "palavras-chave")
            body = (
                "😴 Nada por aqui nas últimas 12h.\n"
                f"Sigo de olho nas suas {kws}. Se algo aparecer, aviso na hora."
            )
        return f"{header}\n\n{body}\n\n{footer}"

    by_keyword: dict[str, list[dict]] = defaultdict(list)
    for alert in alerts:
        for kw in alert["keywords"]:
            by_keyword[kw].append(alert)

    sections = []
    # Alvos atingidos primeiro, antes do resto
    target_lines = []
    for alert in reversed(alerts):
        for hit in alert.get("target_hits") or []:
            label = f"{html.escape(hit['keyword'])} · {brl(hit['price'])}"
            link = alert.get("link")
            target_lines.append(f'• <a href="{html.escape(link)}">{label}</a>' if link else f"• {label}")
            target_lines.append(
                f"   <i>alvo até {brl(hit['max_price'])} · {html.escape(alert['chat'])} · "
                f"{_when(alert['created_at'], end)}</i>")
    if target_lines:
        sections.append("\n".join(["🎯 <b>Alvos atingidos</b>", *target_lines]))

    # Palavras com mais promoções primeiro; dentro de cada uma, as mais recentes primeiro
    for kw, items in sorted(by_keyword.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        lines = [f"🔹 <b>{html.escape(kw)}</b> · {plural(len(items), 'promoção', 'promoções')}"]
        for alert in list(reversed(items))[:MAX_PER_KEYWORD]:
            lines += _item_lines(alert, _when(alert["created_at"], end))
        hidden = len(items) - MAX_PER_KEYWORD
        if hidden > 0:
            lines.append(f"   <i>… e mais {plural(hidden, 'promoção', 'promoções')}</i>")
        sections.append("\n".join(lines))

    total = (
        f"✅ <b>Total: {plural(len(alerts), 'promoção', 'promoções')}</b> "
        f"em {plural(len(by_keyword), 'palavra-chave', 'palavras-chave')}"
    )
    return f"{header}\n\n" + "\n\n".join(sections) + f"\n\n{total}\n{footer}"


def _search_item(result: dict, now: datetime) -> list[str]:
    """Duas linhas por resultado de busca: texto (com link) e 'preço · chat · quando'."""
    snippet = _snippet(result["text"])
    link = result.get("link")
    first = f'• <a href="{html.escape(link)}">{snippet}</a>' if link else f"• {snippet}"
    if result.get("in_target"):
        first += "  🎯 <b>no seu alvo</b>"
    meta = [f"💰 {brl(result['price'])}"] if result.get("price") else []
    meta += [html.escape(result["chat"]), _day_label(result["created_at"], now)]
    return [first, f"   <i>{' · '.join(meta)}</i>"]


def build_search(results: list[dict], term: str, days: int, now: datetime, registered: bool) -> str:
    """Resultado do /buscar (busca no histórico dos grupos). `results`: mais recentes primeiro."""
    t = html.escape(term)
    if not results:
        tip = ("Ela já está na sua lista: te aviso assim que aparecer." if registered
               else f"Use <code>/adicionar {t}</code> para eu te avisar quando aparecer.")
        return f"🔎 Não encontrei promoções com <b>{t}</b> nos seus grupos nos últimos {days} dias.\n\n💡 {tip}"

    lines = [f"🔎 <b>Últimas promoções de “{t}”</b>", f"<i>Últimos {days} dias nos seus grupos</i>", ""]
    for result in results:
        lines += _search_item(result, now)
    priced = [r for r in results if r.get("price")]
    if priced:
        best = min(priced, key=lambda r: r["price"])
        lines += ["", f"💰 <b>Menor preço: {brl(best['price'])}</b> · "
                      f"{html.escape(best['chat'])}, {_day_label(best['created_at'], now)}"]
    if not registered:
        lines += ["", f"<i>Quer ser avisado das próximas? </i><code>/adicionar {t}</code>"]
    return "\n".join(lines)


def build_preview(term: str, results: list[dict], days: int, now: datetime) -> str:
    """Prévia enviada logo depois do /adicionar: as promoções mais recentes da palavra nova."""
    t = html.escape(term)
    if not results:
        return f"👀 Nenhuma promoção de <b>{t}</b> nos últimos {days} dias. Te aviso quando aparecer."
    lines = [f"👀 <b>Últimas de “{t}”</b>"]
    for result in results:
        lines += _search_item(result, now)
    lines.append(f"<i>Ver mais: </i><code>/buscar {t}</code>")
    return "\n".join(lines)


def build_status(
    started_at: datetime, now: datetime, keyword_count: int, alerts_today: int, last_alert: dict | None
) -> str:
    """Resposta do /status."""
    if last_alert:
        kws = ", ".join(html.escape(k) for k in last_alert["keywords"])
        last = (
            f"{_day_label(last_alert['created_at'], now)} · <b>{kws}</b> "
            f"em {html.escape(last_alert['chat'])}"
        )
    else:
        last = f"nenhum nos últimos {db.ALERT_RETENTION_DAYS} dias"
    return "\n".join([
        "🟢 <b>Tudo funcionando</b>",
        "",
        f"⏱ No ar há {_duration(now - started_at)} <i>(desde {_day_label(started_at, now)})</i>",
        f"🔎 Monitorando {plural(keyword_count, 'palavra-chave', 'palavras-chave')}",
        f"🔔 Alertas hoje: <b>{alerts_today}</b>",
        f"🕒 Último alerta: {last}",
        f"📊 Próximo resumo: {_next_label(now)}",
    ])


def split_message(text: str, limit: int = TELEGRAM_LIMIT) -> list[str]:
    """Quebra em mensagens de até `limit` caracteres, sempre em fim de linha
    (cada linha fecha suas próprias tags HTML, então nenhuma tag fica partida)."""
    chunks, current = [], ""
    for line in text.split("\n"):
        candidate = f"{current}\n{line}" if current else line
        if len(candidate) > limit and current:
            chunks.append(current.strip("\n"))
            current = line
        else:
            current = candidate
    chunks.append(current.strip("\n"))
    return chunks


async def send_summary(client, now: datetime | None = None, scheduled: bool = False) -> None:
    end = (now or datetime.now(BRT)).astimezone(BRT)
    start = end - WINDOW
    alerts = await db.get_alerts_since(start)
    text = build_summary(alerts, start, end, len(await db.get_keywords()), scheduled)
    for chunk in split_message(text):
        await client.send_message(CONTROL_GROUP_ID, chunk, parse_mode="html", link_preview=False)
    logger.info("Resumo enviado: %d alertas entre %s e %s", len(alerts), start, end)


async def run_scheduler(client) -> None:
    """Envia o resumo em cada horário de SUMMARY_HOURS.
    ponytail: agenda só em memória; se o bot estiver reiniciando na hora exata, aquele
    resumo é perdido. Se incomodar, gravar o último envio no Mongo e compensar ao subir."""
    last = datetime.now(BRT)
    while True:
        run = next_run(last)
        logger.info("Próximo resumo agendado para %s", run.strftime("%d/%m %H:%M"))
        await asyncio.sleep(max(0.0, (run - datetime.now(BRT)).total_seconds()))
        last = run  # evita enviar duas vezes se o sleep acordar alguns ms antes
        try:
            await send_summary(client, now=run, scheduled=True)
        except Exception as e:
            logger.error("Falha ao enviar resumo agendado: %s", e)
