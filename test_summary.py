"""Teste rápido do resumo de promoções. Rode: python test_summary.py"""
import os
from datetime import datetime, timedelta

for var, val in {"API_ID": "1", "API_HASH": "x", "MONGO_URI": "mongodb://x", "CONTROL_GROUP_ID": "-1"}.items():
    os.environ.setdefault(var, val)

from handlers.command_handler import parse_keywords
from summary import (BRT, _duration, build_alert, build_preview, build_search, build_startup, build_status,
                     build_summary, next_run, split_message)

d = lambda day, h, m=0: datetime(2026, 12, day, h, m, tzinfo=BRT)

# Agenda: 09h e 21h, sempre estritamente depois de "agora"
assert next_run(d(6, 8, 59)) == d(6, 9)
assert next_run(d(6, 9)) == d(6, 21)
assert next_run(d(6, 15)) == d(6, 21)
assert next_run(d(6, 21)) == d(7, 9)
assert next_run(d(6, 23)) == d(7, 9)

start, end = d(5, 21), d(6, 9)

# Sem promoções
empty = build_summary([], start, end, keyword_count=3)
assert "Nada por aqui nas últimas 12h" in empty and "3 palavras-chave" in empty
assert "hoje às 21:00" in empty
assert "/adicionar tenis" in build_summary([], start, end, keyword_count=0)

# Com promoções: agrupa por keyword, escapa HTML, mostra link e "ontem"
alerts = [
    {"keywords": ["tenis"], "chat": "Ofertas <BR>", "text": "Tênis Nike & cia", "link": "https://t.me/x/1",
     "created_at": d(5, 22, 14)},
    {"keywords": ["tenis", "nike"], "chat": "Promo", "text": "Nike Air " + "x" * 200, "link": None,
     "created_at": d(6, 7, 2)},
]
text = build_summary(alerts, start, end, keyword_count=2)
assert "🔹 <b>tenis</b> · 2 promoções" in text
assert "🔹 <b>nike</b> · 1 promoção" in text
assert text.index("<b>tenis</b>") < text.index("<b>nike</b>")  # mais promoções primeiro
assert '<a href="https://t.me/x/1">Tênis Nike &amp; cia</a>' in text
assert "Ofertas &lt;BR&gt; · ontem, 22:14" in text
assert "Promo · 07:02" in text
assert "…" in text  # texto longo truncado
assert "Total: 2 promoções</b> em 2 palavras-chave" in text

# Quebra em mensagens sem cortar linha
long_text = "\n".join(f"linha {i} " + "y" * 50 for i in range(200))
chunks = split_message(long_text)
assert len(chunks) > 1 and all(len(c) <= 4096 for c in chunks)
assert "\n".join(chunks) == long_text

# /adicionar e /remover com várias palavras
assert parse_keywords("Tenis, camiseta ,, tenis ") == ["tenis", "camiseta"]
assert parse_keywords("machine learning") == ["machine learning"]
assert parse_keywords(" , ") == []

# /buscar (resultados da busca no Telegram, mais recentes primeiro)
now = d(6, 15)
results = [
    {"chat": "Promo", "text": "PS5 Slim R$ 3.299", "link": "https://t.me/x/9", "created_at": d(6, 10, 12),
     "price": 3299, "in_target": False},
    {"chat": "Ofertas <BR>", "text": "PS5 Digital R$ 2.899", "link": None, "created_at": d(5, 22, 40),
     "price": 2899, "in_target": True},
    {"chat": "Outro", "text": "PS5 sem preço", "link": None, "created_at": d(5, 9), "price": None,
     "in_target": False},
]
found = build_search(results, "ps5", 7, now, registered=False)
assert "Últimas promoções de “ps5”" in found and "Últimos 7 dias nos seus grupos" in found
assert '<a href="https://t.me/x/9">PS5 Slim R$ 3.299</a>' in found
assert "💰 R$ 3.299 · Promo · hoje às 10:12" in found
assert "PS5 Digital R$ 2.899  🎯 <b>no seu alvo</b>" in found
assert "<i>Outro · ontem às 09:00</i>" in found  # sem preço, sem 💰
assert "Menor preço: R$ 2.899</b> · Ofertas &lt;BR&gt;, ontem às 22:40" in found
assert "<code>/adicionar ps5</code>" in found
assert "/adicionar" not in build_search(results, "ps5", 7, now, registered=True)
assert "Use <code>/adicionar tv</code>" in build_search([], "tv", 7, now, registered=False)
assert "já está na sua lista" in build_search([], "tv", 7, now, registered=True)

# Prévia depois do /adicionar
p = build_preview("ps5", results[:2], 7, now)
assert "👀 <b>Últimas de “ps5”</b>" in p and "<code>/buscar ps5</code>" in p and "🎯" in p
assert "Nenhuma promoção de <b>tv</b> nos últimos 7 dias" in build_preview("tv", [], 7, now)

# /status
assert _duration(timedelta(days=2, hours=3, minutes=5)) == "2 dias e 3h"
assert _duration(timedelta(hours=3, minutes=12)) == "3h e 12min"
assert _duration(timedelta(seconds=30)) == "menos de 1min"
status = build_status(d(4, 10, 15), d(6, 15), 5, 3, alerts[1])
assert "No ar há 2 dias e 4h <i>(desde 04/12 às 10:15)</i>" in status
assert "5 palavras-chave" in status and "Alertas hoje: <b>3</b>" in status
assert "Último alerta: hoje às 07:02 · <b>tenis, nike</b> em Promo" in status
assert "Próximo resumo: hoje às 21:00" in status
assert "nenhum nos últimos 30 dias" in build_status(d(6, 8), d(6, 9), 0, 0, None)

# Saudação só nos resumos automáticos
assert "Bom dia! Seu resumo da noite" in build_summary([], start, end, 1, scheduled=True)
assert "Boa noite! Seu resumo do dia" in build_summary([], d(6, 9), d(6, 21), 1, scheduled=True)
assert "Resumo das últimas 12h" in build_summary([], start, end, 1)

# Alerta: com forward (sem trecho) e sem forward (com trecho e aviso)
a = build_alert(["tenis", "nike"], "Ofertas <BR>", "Ana (@ana)", d(6, 14, 5), "https://t.me/x/1")
assert "🔔 <b>Achei: tenis, nike</b>" in a and "📍 Ofertas &lt;BR&gt;" in a and "👤 Ana (@ana)" in a
assert "🕐 06/12 às 14:05" in a and 'href="https://t.me/x/1"' in a and "📝" not in a
b = build_alert(["tenis"], "Canal", "", d(6, 14, 5), None, text="Tênis barato")
assert "📝 <i>Tênis barato</i>" in b and "não permite encaminhar" in b
assert "👤" not in b and "🔗" not in b

# Mensagem de inicialização
assert "Monitorando 5 palavras-chave" in build_startup(5, d(6, 15)) and "hoje às 21:00" in build_startup(5, d(6, 15))
assert "/adicionar tenis" in build_startup(0, d(6, 22)) and "amanhã às 09:00" in build_startup(0, d(6, 22))
print("ok")
