"""Teste rápido do match de keywords. Rode: python test_matching.py"""
import os

for var, val in {"API_ID": "1", "API_HASH": "x", "MONGO_URI": "mongodb://x", "CONTROL_GROUP_ID": "-1"}.items():
    os.environ.setdefault(var, val)

from handlers.message_handler import match_keywords

assert match_keywords("Minha família", ["ia"]) == []
assert match_keywords("Usando IA no trabalho", ["ia"]) == ["ia"]
assert match_keywords("curso de Machine Learning!", ["machine learning"]) == ["machine learning"]
assert match_keywords("vaga c++ sênior", ["c++"]) == ["c++"]
assert match_keywords("python e java", ["python", "java", "go"]) == ["python", "java"]
# acentos ignorados nos dois lados
assert match_keywords("TÊNIS Nike em promoção", ["tenis"]) == ["tenis"]
assert match_keywords("tenis adidas", ["tênis"]) == ["tênis"]
assert match_keywords("Calção de banho", ["calcao"]) == ["calcao"]
# plural: basta o início da palavra
assert match_keywords("3 camisetas por R$50", ["camiseta"]) == ["camiseta"]
assert match_keywords("Tênis infantis", ["tenis"]) == ["tenis"]
assert match_keywords("subcamiseta", ["camiseta"]) == []
# Armadilha: o `.text` do Telethon traz markdown (itálico = "__ps5__") e o "_" conta como letra.
# Por isso o monitor casa no texto cru (`.message`), nunca no `.text`.
assert match_keywords("__ps5__ por R$ 2.899", ["ps5"]) == []  # como vinha do .text
assert match_keywords("ps5 por R$ 2.899", ["ps5"]) == ["ps5"]  # texto cru da mesma mensagem
print("ok")
