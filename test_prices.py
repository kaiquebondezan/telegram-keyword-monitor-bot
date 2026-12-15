"""Teste rápido do preço-alvo. Rode: python test_prices.py"""
import os
from datetime import datetime

for var, val in {"API_ID": "1", "API_HASH": "x", "MONGO_URI": "mongodb://x", "CONTROL_GROUP_ID": "-1"}.items():
    os.environ.setdefault(var, val)

from handlers.command_handler import parse_target
from handlers.message_handler import _first_target_hit, extract_prices, main_price, target_price
from summary import BRT, brl, build_summary, build_target_alert

# Formatos de preço
assert extract_prices("PS5 por R$ 2.899,90 no Pix") == [2899.9]
assert extract_prices("PS5 R$2899") == [2899]
assert extract_prices("PS5 R$ 3.000") == [3000]
assert extract_prices("por 2.899") == []  # sem R$ não conta

# Parcelas e descontos não são preço
assert extract_prices("PS5 R$ 3.599 ou 10x de R$ 359,90") == [3599]
assert extract_prices("12x R$ 250") == []
assert extract_prices("ou 12 vezes sem juros de R$ 299") == []
assert extract_prices("R$ 200 OFF no PS5") == []
assert extract_prices("R$ 50 de desconto") == []
assert extract_prices("Use o cupom de R$ 150") == []
assert extract_prices("cashback de R$ 100") == []
assert extract_prices("Frete R$ 15") == []

# Alvo de R$ 3.000: menor preço válido dentro da faixa [R$ 900, R$ 3.000]
assert target_price("PS5 por R$ 2.899 no Pix", 3000) == 2899
assert target_price("de R$ 4.299 por R$ 2.999", 3000) == 2999  # usa o "por"
assert target_price("de R$ 4.299 por R$ 3.499", 3000) is None  # acima do alvo
assert target_price("PS5 R$ 3.000", 3000) == 3000  # exatamente no alvo conta
assert target_price("PS5 por R$ 3.499 · Frete grátis acima de R$ 99", 3000) is None  # piso
assert target_price("PS5 R$ 3.199 + DualSense R$ 349", 3000) is None  # piso
assert target_price("PS5 R$ 3.599 · 12 vezes sem juros de R$ 299", 3000) is None
assert target_price("PLAYSTATION 5 POR R$ 2.799,00", 3000) == 2799

# Preço mostrado no /buscar (sem alvo): menor valor que não seja pequeno demais perto do maior
assert main_price("PS5 por R$ 3.499 · Frete grátis acima de R$ 99") == 3499
assert main_price("de R$ 4.299 por R$ 3.499") == 3499
assert main_price("PS5 em 10x de R$ 349,90") is None
assert main_price("sem preço") is None

# Mesma promoção em vários grupos: só o primeiro alerta de alvo
assert _first_target_hit("ps5", 2899.0) is True
assert _first_target_hit("ps5", 2899.0) is False
assert _first_target_hit("ps5", 2799.0) is True  # preço novo é notícia

# /alvo
assert parse_target("playstation 5 até 3000") == ("playstation 5", 3000)
assert parse_target("Playstation 5 ate R$ 3.000") == ("playstation 5", 3000)
assert parse_target("iphone 15 até 4.500,90") == ("iphone 15", 4500.9)
assert parse_target("playstation 5 sem alvo") == ("playstation 5", None)
assert parse_target("playstation 5") is None
assert parse_target("ps5 até 0") is None
assert parse_target("") is None

# Formatação em reais
assert brl(2899.9) == "R$ 2.899,90" and brl(3000) == "R$ 3.000" and brl(900) == "R$ 900"

# Alerta de preço-alvo
when = datetime(2026, 12, 12, 14, 5, tzinfo=BRT)
hit = {"keyword": "playstation 5", "price": 2899.9, "max_price": 3000}
a = build_target_alert([hit], ["console"], "Promo <Tech>", "", when, "https://t.me/x/1")
assert "PREÇO-ALVO ATINGIDO" in a and "💰 <b>R$ 2.899,90</b>" in a
assert "até R$ 3.000 <i>(R$ 100,10 abaixo)</i>" in a
assert "Também achei: console" in a and "Promo &lt;Tech&gt;" in a and "Abrir promoção" in a
assert "exatamente no alvo" in build_target_alert([{**hit, "price": 3000}], [], "c", "", when, None)

# Resumo: seção de alvos atingidos antes do resto
alerts = [
    {"keywords": ["tenis"], "chat": "A", "text": "tenis", "link": None, "created_at": when},
    {"keywords": ["playstation 5"], "chat": "B", "text": "ps5", "link": "https://t.me/x/2",
     "created_at": when, "target_hits": [hit]},
]
s = build_summary(alerts, datetime(2026, 12, 12, 9, tzinfo=BRT), datetime(2026, 12, 12, 21, tzinfo=BRT), 2)
assert "🎯 <b>Alvos atingidos</b>" in s and s.index("Alvos atingidos") < s.index("🔹")
assert '<a href="https://t.me/x/2">playstation 5 · R$ 2.899,90</a>' in s and "alvo até R$ 3.000 · B" in s

# search_recent com um cliente falso (sem Telegram): filtros da busca global
import asyncio
from datetime import timedelta, timezone
from types import SimpleNamespace

now_utc = datetime.now(timezone.utc)


def fake_msg(i, text, hours_ago, chat_id=-100123, private=False, out=False):
    return SimpleNamespace(id=i, message=text, date=now_utc - timedelta(hours=hours_ago), chat_id=chat_id,
                           is_private=private, out=out, chat=SimpleNamespace(username="promos"))


class FakeClient:
    def __init__(self, msgs):
        self.msgs = msgs

    async def iter_messages(self, entity, search, limit):
        assert entity is None  # busca global
        for m in self.msgs:
            yield m


from handlers.message_handler import search_recent

msgs = [
    fake_msg(1, "PS5 Slim por R$ 3.299", 1),
    fake_msg(2, "PS5 Slim por R$ 3.299", 2),               # repostagem: aparece uma vez só
    fake_msg(3, "vendo meu ps5", 3, private=True),         # conversa privada: fora
    fake_msg(4, "ps5 no grupo de controle", 4, chat_id=-1),  # grupo de controle: fora
    fake_msg(5, "xps5 no meio da palavra", 5),             # não bate: precisa começar a palavra
    fake_msg(9, "PS5 que eu mesmo postei", 5, out=True),   # enviada pela própria conta: fora
    fake_msg(6, "PS5 Digital R$ 2.899", 6),
    fake_msg(7, "PS5 antigo R$ 2.500", 24 * 8),            # mais de 7 dias: corta aqui
    fake_msg(8, "PS5 que nunca deveria aparecer", 24 * 9),
]
res = asyncio.run(search_recent(FakeClient(msgs), "ps5", max_price=3000))
assert [r["text"] for r in res] == ["PS5 Slim por R$ 3.299", "PS5 Digital R$ 2.899"]
assert res[0]["price"] == 3299 and res[0]["in_target"] is False
assert res[1]["price"] == 2899 and res[1]["in_target"] is True
assert res[0]["link"] == "https://t.me/promos/1"
assert len(asyncio.run(search_recent(FakeClient(msgs), "ps5", limit=1))) == 1
print("ok")
