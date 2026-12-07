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


def build_summary(alerts: list[dict], start: datetime, end: datetime, keyword_count: int) -> str:
    """Monta o texto do resumo (HTML do Telegram)."""
    start, end = start.astimezone(BRT), end.astimezone(BRT)
    nxt = next_run(end)
    nxt_day = "hoje" if nxt.date() == end.date() else "amanhã"

    header = (
        "📊 <b>Resumo de promoções</b>\n"
        f"🗓 {start:%d/%m %H:%M} → {end:%d/%m %H:%M}"
    )
    footer = f"⏰ Próximo resumo automático: {nxt_day} às {nxt:%H:%M}"

    if not alerts:
        if keyword_count == 0:
            body = (
                "🔕 Você ainda não tem palavras-chave cadastradas, então não há nada sendo monitorado.\n"
                "Comece com <code>/adicionar tenis</code>, por exemplo."
            )
        else:
            kws = plural(keyword_count, "palavra-chave", "palavras-chave")
            body = (
                "😴 Nenhuma promoção encontrada nas últimas 12h.\n"
                f"Sigo de olho nas suas {kws}. Se algo aparecer, você recebe o alerta na hora."
            )
        return f"{header}\n\n{body}\n\n{footer}"

    by_keyword: dict[str, list[dict]] = defaultdict(list)
    for alert in alerts:
        for kw in alert["keywords"]:
            by_keyword[kw].append(alert)

    sections = []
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
        f"✅ <b>{plural(len(alerts), 'promoção detectada', 'promoções detectadas')}</b> "
        f"em {plural(len(by_keyword), 'palavra-chave', 'palavras-chave')}"
    )
    return f"{header}\n\n" + "\n\n".join(sections) + f"\n\n{total}\n{footer}"


def build_search(found: list[dict], term: str, days: int, limit: int = 15) -> str:
    """Resultado do /buscar. `found` em ordem cronológica."""
    t = html.escape(term)
    if not found:
        return (
            f"🔎 Nada encontrado para <b>{t}</b> nos últimos {days} dias.\n\n"
            "💡 O histórico guarda só as mensagens que geraram alerta. "
            f"Se ainda não monitora essa palavra, use <code>/adicionar {t}</code>."
        )
    shown = list(reversed(found))[:limit]
    header = f"🔎 <b>{plural(len(found), 'resultado', 'resultados')}</b> para <b>{t}</b> nos últimos {days} dias"
    if len(found) > limit:
        header += f"\n<i>Mostrando os {limit} mais recentes</i>"
    lines = [header, ""]
    for alert in shown:
        lines += _item_lines(alert, f"{alert['created_at'].astimezone(BRT):%d/%m %H:%M}")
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
    nxt = next_run(now)
    return "\n".join([
        "🟢 <b>Bot online</b>",
        "",
        f"⏱ No ar há {_duration(now - started_at)} <i>(desde {_day_label(started_at, now)})</i>",
        f"🔎 Monitorando {plural(keyword_count, 'palavra-chave', 'palavras-chave')}",
        f"🔔 Alertas hoje: <b>{alerts_today}</b>",
        f"🕒 Último alerta: {last}",
        f"📊 Próximo resumo: {_day_label(nxt, now)}",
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


async def send_summary(client, now: datetime | None = None) -> None:
    end = (now or datetime.now(BRT)).astimezone(BRT)
    start = end - WINDOW
    alerts = await db.get_alerts_since(start)
    text = build_summary(alerts, start, end, len(await db.get_keywords()))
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
            await send_summary(client, now=run)
        except Exception as e:
            logger.error("Falha ao enviar resumo agendado: %s", e)
