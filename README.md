# telegram-keyword-monitor-bot

![Python](https://img.shields.io/badge/python-3.10%2B-blue?logo=python&logoColor=white)
![License](https://img.shields.io/badge/license-MIT-green)

Monitor de palavras-chave para o Telegram. Ele lê os grupos e canais em que você está e, quando aparece uma palavra da sua lista, avisa num grupo privado seu. Foi feito para **caçar promoções**: você entra em vários grupos de ofertas, cadastra `tenis`, `air fryer`, `notebook`, e recebe só o que interessa.

[Como funciona](#como-funciona) · [Instalação](#instalação) · [Deploy no Railway](#deploy-no-railway) · [Comandos](#comandos) · [Problemas comuns](#problemas-comuns)

---

## Como funciona

O bot roda **na sua própria conta do Telegram** (um *userbot*, via [Telethon](https://docs.telethon.dev/)), não como um bot do BotFather. Por isso ele enxerga todos os grupos e canais em que você já está, sem precisar ser adicionado a eles.

Quando uma mensagem bate com uma palavra-chave, o bot encaminha a mensagem para o seu **grupo de controle** e responde a ela com um alerta:

```
🔔 Achei: tenis

📍 Promoções Tech
👤 João Silva (@joao)
🕐 06/12 às 14:05
🔗 Abrir mensagem original
```

Todo dia às **09:00** e às **21:00** (horário de Brasília) chega um resumo do que apareceu nas últimas 12h:

```
☀️ Bom dia! Seu resumo da noite
05/12 21:00 → 06/12 09:00

🔹 tenis · 2 promoções
• 🔥 Tênis Nike Revolution 7 por R$ 199,90 no Pix…
   Promoções Tech · ontem, 22:14
• Tênis Adidas Run 50% off só hoje
   Ofertas BR · 07:02

✅ Total: 2 promoções em 1 palavra-chave
⏰ Próximo resumo: hoje às 21:00
```

### Recursos

- **Busca tolerante:** acentos e maiúsculas não importam (`tenis` encontra "TÊNIS") e o plural conta (`camiseta` encontra "camisetas"). O bot não confunde pedaços de palavras: `ia` não encontra "família".
- **Lista gerenciada pelo próprio Telegram:** adicione e remova palavras com comandos, sem reiniciar nada.
- **Preço-alvo:** `/alvo playstation 5 até 3000` gera um alerta em destaque, fixado no topo, quando o preço chegar lá.
- **Resumos automáticos** às 09:00 e 21:00, e sob demanda com `/resumo`.
- **Busca nos seus grupos:** `/buscar ps5` mostra as promoções da última semana em todos os grupos e canais em que você está, com preço e o menor valor encontrado, mesmo que a palavra não esteja na sua lista.
- **Prévia ao adicionar:** ao cadastrar uma palavra, o bot já mostra as promoções mais recentes dela.
- **Tudo salvo no MongoDB:** palavras-chave, sessão do Telegram e histórico de alertas.

> ⚠️ **Antes de usar**
> - O bot age com a sua conta pessoal. Use com bom senso: ele só lê mensagens e escreve no seu grupo de controle, mas automação em contas de usuário fica a critério dos [termos do Telegram](https://telegram.org/tos).
> - A **sessão** salva no MongoDB dá acesso total à sua conta. Não compartilhe a `MONGO_URI` nem o banco. Se desconfiar de vazamento, encerre a sessão em *Configurações > Dispositivos* no Telegram.

---

## Instalação

Você vai precisar de:
- **Python 3.10 ou superior**
- Uma **conta do Telegram**
- Uma conta gratuita no **[MongoDB Atlas](https://www.mongodb.com/cloud/atlas)**

### 1. Crie as credenciais da API do Telegram

1. Entre em [my.telegram.org](https://my.telegram.org) com o seu número.
2. Clique em **API development tools** e crie um app. Nome e descrição podem ser qualquer coisa.
3. Anote o **`api_id`** e o **`api_hash`**.

### 2. Crie o banco no MongoDB Atlas

1. Crie um cluster gratuito (**M0**).
2. Em **Database Access**, crie um usuário com senha.
3. Em **Network Access**, libere o seu IP. Se for rodar no Railway ou em outra nuvem, use `0.0.0.0/0`.
4. Em **Connect > Drivers**, copie a string de conexão (`mongodb+srv://...`) e coloque a senha do usuário no lugar de `<password>`.

O bot cria sozinho o banco `telegram_keyword_bot` e as coleções que precisa.

### 3. Crie o grupo de controle

É onde chegam os alertas e onde você digita os comandos.

1. No Telegram, crie um grupo só com você. Se o Telegram exigir mais um membro, adicione alguém e remova logo depois.
2. Descubra o **ID do grupo**, que é um número negativo como `-1001234567890`. Duas formas:
   - Abra o grupo em [web.telegram.org/a](https://web.telegram.org/a). O ID aparece no fim do endereço, depois do `#`.
   - Ou adicione temporariamente um bot como o [@RawDataBot](https://t.me/RawDataBot): ele responde com os dados do chat (procure `"chat": {"id": ...}`). Depois remova o bot.

### 4. Baixe o projeto e instale as dependências

```bash
git clone https://github.com/kaiquebondezan/telegram-keyword-monitor-bot.git
cd telegram-keyword-monitor-bot

python -m venv venv
# Windows
venv\Scripts\activate
# Linux/macOS
source venv/bin/activate

pip install -r requirements.txt
```

### 5. Configure o `.env`

Copie o modelo e preencha com os dados dos passos anteriores:

```bash
cp .env.example .env
```

| Variável | O que é | Exemplo |
|---|---|---|
| `API_ID` | `api_id` do passo 1 | `12345678` |
| `API_HASH` | `api_hash` do passo 1 | `0123456789abcdef0123456789abcdef` |
| `MONGO_URI` | String de conexão do passo 2 | `mongodb+srv://usuario:senha@cluster0.xxxxx.mongodb.net/` |
| `CONTROL_GROUP_ID` | ID do grupo do passo 3 | `-1001234567890` |

O `.env` está no `.gitignore` e nunca deve ir para o repositório.

### 6. Faça login no Telegram (uma vez só)

```bash
python setup_session.py
```

O script pede o seu número, o código que o Telegram envia e, se você tiver, a senha de verificação em duas etapas. A sessão fica salva no MongoDB, então você não precisa repetir esse passo, nem mesmo no deploy.

### 7. Inicie o bot

```bash
python main.py
```

Em alguns segundos chega no grupo de controle:

```
🟢 Bot no ar!

Ainda não há palavras-chave cadastradas. Comece com /adicionar tenis.
📊 Próximo resumo: hoje às 21:00
```

Agora é só cadastrar o que você quer acompanhar:

```
/adicionar tenis, air fryer, notebook
```

---

## Deploy no Railway

Para o bot ficar ligado 24h sem depender do seu computador:

1. Faça os passos 1 a 6 da instalação. O login (`setup_session.py`) precisa ser feito no seu computador uma vez; depois o Railway usa a sessão salva no MongoDB.
2. No [Railway](https://railway.app), crie um projeto a partir do seu fork deste repositório.
3. Em **Variables**, cadastre as 4 variáveis do `.env` e também:
   ```
   MISE_PYTHON_GITHUB_ATTESTATIONS=false
   ```
   Sem ela, o build pode falhar ao instalar o Python com o erro *"No GitHub artifact attestations found"*.
4. O Railway detecta o projeto Python e roda `python main.py`. Se ele pedir um comando de start, use esse.

A cada push na `main`, o Railway faz o deploy de novo sozinho.

> ⚠️ **Não rode o bot no seu computador e no Railway ao mesmo tempo.** As duas cópias usariam a mesma sessão, e o Telegram derruba sessões conectadas em dois lugares (erro `AuthKeyDuplicated`). Se isso acontecer, rode `python setup_session.py` de novo.

---

## Comandos

Todos funcionam só dentro do grupo de controle. Como o bot roda na sua conta, os comandos não aparecem no menu do `/`: digite o comando inteiro.

| Comando | O que faz |
|---|---|
| `/adicionar <palavras>` | Começa a monitorar. Separe várias com vírgula. |
| `/remover <palavras>` | Para de monitorar. |
| `/listar` | Mostra as palavras-chave cadastradas e os preços-alvo. |
| `/alvo <palavra> até <valor>` | Define um preço-alvo: alerta em destaque, fixado no topo do grupo. |
| `/alvo <palavra> sem alvo` | Tira o preço-alvo; a palavra continua monitorada. |
| `/resumo` | Promoções encontradas nas últimas 12h. |
| `/buscar <termo>` | Procura promoções da última semana em todos os seus grupos e canais, mesmo de palavras fora da lista. |
| `/status` | Mostra se o bot está funcionando, os alertas de hoje e o próximo resumo. |
| `/ajuda` | Lista os comandos. |

Exemplos:

```
/adicionar tenis
/adicionar air fryer, notebook gamer, whey
/remover whey
/buscar air fryer
```

### Como a busca funciona

| Palavra-chave | Encontra | Não encontra |
|---|---|---|
| `tenis` | "Tênis", "TENIS", "tênis infantis" | — |
| `camiseta` | "camisetas", "Camiseta" | "subcamiseta" |
| `ia` | "IA generativa" | "família", "via" |
| `air fryer` | "Air Fryer Mondial" | "air" sozinho |

Para não confundir pedaços de palavras, a palavra-chave precisa estar no **começo** de uma palavra da mensagem. Por isso `tenis` também encontra "tenista".

### Preço-alvo

Para ser avisado com destaque quando um produto chegar a um preço:

```
/alvo playstation 5 até 3000
```

Toda mensagem com "playstation 5" continua gerando o alerta normal. Quando o preço for de **até R$ 3.000**, o alerta vira este e fica fixado no topo do grupo:

```
🚨🚨🚨 PREÇO-ALVO ATINGIDO 🚨🚨🚨

🎯 playstation 5
💰 R$ 2.899,90
📉 Seu alvo: até R$ 3.000 (R$ 100,10 abaixo)

📍 Promoções Tech
🕐 12/12 às 14:05
🔗 Abrir promoção
```

Os alvos atingidos também aparecem no topo dos resumos das 09:00 e 21:00.

**Como o preço é lido:**

| Na mensagem | Conta como preço? |
|---|---|
| `R$ 2.899,90` · `R$2899` · `R$ 3.000` | ✅ Sim |
| `de R$ 4.299 por R$ 2.999` | ✅ Usa o menor (R$ 2.999) |
| `10x de R$ 299` · `12 vezes sem juros de R$ 250` | ❌ É parcela |
| `R$ 200 OFF` · `cupom de R$ 50` · `cashback de R$ 100` · `frete R$ 15` | ❌ É desconto ou frete |
| Valores abaixo de 30% do alvo (abaixo de R$ 900 num alvo de R$ 3.000) | ❌ Ignorados: costumam ser frete, cupom ou acessório |
| `por 2.899` (sem "R$") | ❌ Não é lido |

A mesma promoção repostada em vários grupos (mesma palavra e mesmo preço) gera um alerta de preço-alvo só a cada 6h. As repetições chegam como alerta normal.

O preço é lido automaticamente do texto e pode errar em mensagens com vários produtos. Por isso o alerta sempre mostra o valor lido. Dica: muitos grupos escrevem só "PS5", então cadastre as variações (`/alvo ps5 até 3000`).

---

## Estrutura do projeto

```
├── main.py                  # Inicia o bot: MongoDB, sessão, handlers e agenda dos resumos
├── config.py                # Lê as variáveis do .env
├── setup_session.py         # Login no Telegram (rodar uma vez)
├── session_manager.py       # Conexão com o Telegram usando a sessão salva
├── summary.py               # Resumos, agenda das 09h/21h e todos os textos enviados pelo bot
├── database/
│   └── mongodb.py           # Palavras-chave, sessão e histórico de alertas
├── handlers/
│   ├── command_handler.py   # Comandos do grupo de controle
│   └── message_handler.py   # Lê as mensagens, encontra as palavras e envia os alertas
├── test_matching.py         # Testes da busca de palavras
├── test_prices.py           # Testes da leitura de preço e do preço-alvo
└── test_summary.py          # Testes dos resumos e dos textos
```

### Testes

```bash
python test_matching.py
python test_prices.py
python test_summary.py
```

Cada um imprime `ok`. Eles não precisam de Telegram nem de MongoDB.

---

## Problemas comuns

**"Nenhuma sessão encontrada no MongoDB"**
Rode `python setup_session.py` com a mesma `MONGO_URI` que o bot usa.

**"Sessão expirada" ou `AuthKeyDuplicated`**
A sessão foi encerrada (por você, em *Dispositivos*, ou porque o bot rodou em dois lugares ao mesmo tempo). Rode `python setup_session.py` de novo.

**O bot não conecta no MongoDB**
Confira a `MONGO_URI`, a senha do usuário e se o IP está liberado em *Network Access*. No Railway, use `0.0.0.0/0`.

**Os comandos não respondem**
Confira se o `CONTROL_GROUP_ID` é o ID do grupo onde você está digitando (com o sinal de menos). Os comandos só funcionam nesse grupo.

**Um alerta não chegou**
O bot só vê mensagens de grupos e canais em que a sua conta está. Use `/buscar` para ver se a mensagem existe nos seus grupos e `/status` para confirmar que o bot está no ar.

**O `/buscar` não acha algo que eu sei que existe**
Ele usa a busca do próprio Telegram, a mesma da lupa do app. Se a lupa não encontrar com aquela grafia (por exemplo, sem acento), o bot também não encontra. Tente outra grafia: `/buscar tênis`.

---

## Contribuindo

Sugestões e correções são bem-vindas. Veja o [CONTRIBUTING.md](CONTRIBUTING.md) e abra uma issue antes de mudanças grandes.

## Licença

[MIT](LICENSE)
