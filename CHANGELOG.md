# Changelog

Todas as mudanças notáveis neste projeto são documentadas neste arquivo.

O formato é baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.0.0/),
e este projeto adere ao [Semantic Versioning](https://semver.org/lang/pt-BR/).

---

## [1.3.1] - 2026-12-14

### Fixed

- **Palavras com formatação não geravam alerta.** O monitor procurava as palavras no texto com a marcação markdown do Telethon, em que o itálico vira `__ps5__` e o `_` conta como letra. Por isso, "PS5" em itálico, ou formatado pela metade como `**PS**5`, nunca alertava, mas aparecia no `/buscar`. Agora o monitor usa o texto puro da mensagem, igual ao `/buscar`.
- `/buscar` não mostra mais mensagens enviadas pela própria conta, seguindo as mesmas regras do monitor.

### Changed

- Cada alerta salvo no histórico passa a guardar `chat_id` e `msg_id`, para comparar alertas e resultados de busca com exatidão.

---

## [1.3.0] - 2026-12-14

### Added

- **Prévia ao adicionar** — depois do `/adicionar`, o bot mostra as promoções mais recentes de cada palavra nova (3 para uma palavra, 2 por palavra quando são várias, até 5 palavras).

### Changed

- **`/buscar` procura no histórico de mensagens dos seus grupos** (busca global do Telegram), não mais só nos alertas já enviados. Encontra palavras que não estão na lista e promoções de antes do bot existir. Mostra as mensagens da última semana com preço, marca as que estão dentro do preço-alvo e destaca o menor preço encontrado. Ignora conversas privadas, o grupo de controle e repostagens do mesmo texto.

---

## [1.2.0] - 2026-12-12

### Added

- **Preço-alvo** — `/alvo <palavra> até <valor>` gera um alerta em destaque (🚨 PREÇO-ALVO ATINGIDO), fixado no topo do grupo de controle, quando a promoção sair por até o valor definido. `/alvo <palavra> sem alvo` volta ao alerta normal.
- **Leitura de preço** nas mensagens: entende `R$ 2.899,90`, `R$2899` e `de R$ X por R$ Y`; ignora parcelas, valores de desconto, cupom, cashback e frete, e valores abaixo de 30% do alvo.
- **Sem repetição** — a mesma promoção (mesma palavra e mesmo preço) gera um alerta de preço-alvo só a cada 6h.
- **"🎯 Alvos atingidos"** no topo dos resumos das 09:00 e 21:00.
- Preços lidos e alvos atingidos salvos no histórico de alertas.

### Changed

- `/listar` mostra o preço-alvo ao lado de cada palavra; `/ajuda` e README documentam o recurso.

---

## [1.1.2] - 2026-12-06

### Removed

- Scripts de migração já usados (`check_database.py`, `check_session.py`, `check_keywords.py`) e `generate_session.py`, que repetia o `setup_session.py`.
- Documentos que repetiam o CHANGELOG (`CHANGES.md`, `COMPARISON.md`, `TELETHON_IMPROVEMENTS.md`).
- `mise.toml`: o Railway ignora esse arquivo; o build usa a variável `MISE_PYTHON_GITHUB_ATTESTATIONS=false`.
- Dependências não usadas: `pyrogram` e `tgcrypto`.
- `__pycache__/` do repositório; agora fica no `.gitignore`.

### Changed

- **README reescrito** com o passo a passo de instalação (API do Telegram, MongoDB Atlas, grupo de controle, login), deploy no Railway, comandos, como a busca funciona e problemas comuns.

---

## [1.1.1] - 2026-12-06

### Changed

- **Alerta de palavra encontrada** — enviado como resposta à mensagem encaminhada, com link para a original. Em grupos que bloqueiam encaminhamento, traz um trecho do texto.
- **Textos de todos os comandos reescritos** (`/adicionar`, `/remover`, `/listar`, `/buscar`, `/status`, `/ajuda`) e mensagem de inicialização com o número de palavras monitoradas e o próximo resumo.
- **Resumo automático com saudação** ("Bom dia! Seu resumo da noite" / "Boa noite! Seu resumo do dia").
- `/adicionar`, `/remover` e `/buscar` sem argumento agora respondem com um exemplo de uso.

---

## [1.1.0] - 2026-12-06

### Added

- **Resumo de promoções** — resumo automático todos os dias às 09:00 e 21:00 com o que foi detectado nas últimas 12h, agrupado por palavra-chave e com link para a mensagem original. Também avisa quando nada foi encontrado.
- **`/resumo`** — gera o resumo das últimas 12h na hora.
- **`/buscar <termo>`** — procura nos alertas dos últimos 30 dias.
- **`/status`** — mostra há quanto tempo o bot está no ar, quantas palavras monitora, alertas de hoje, último alerta e próximo resumo.
- **Histórico de alertas** — cada detecção fica salva na coleção `alerts` do MongoDB e é apagada automaticamente após 30 dias (índice TTL).

### Changed

- **`/adicionar` e `/remover` aceitam várias palavras** separadas por vírgula (`/adicionar tenis, camiseta, bermuda`).
- **Match de palavras-chave** ignora acentos ("tenis" encontra "Tênis") e aceita plural ("camiseta" encontra "camisetas"), sem casar no meio de palavras ("ia" não encontra "família").
- **Um alerta por mensagem**, listando todas as palavras encontradas (antes a mensagem era encaminhada uma vez por palavra).
- **Textos dos comandos** reescritos, incluindo o `/ajuda`.
- **Palavras-chave em cache** — não consulta mais o MongoDB a cada mensagem recebida.

### Fixed

- Alerta não era enviado quando o remetente era um canal.
- Alerta deixava de ser enviado quando o grupo bloqueia encaminhamento.
- Comandos disparavam se aparecessem no meio de qualquer frase.
- Bot reiniciava sozinho após ser encerrado (bloco `__main__` duplicado).
- Falha definitiva de reconexão deixava o processo travado em vez de encerrar para o Railway reiniciar.

---

## [1.0.1] - 2026-08-07

### Fixed

- **Compatibilidade de build no Railway** — corrigida a falha de instalação do Python em ambientes que usam `mise` com a verificação de GitHub artifact attestations.
- **Configuração de ambiente para deploy** — adicionado o arquivo `mise.toml` para desativar a verificação de attestations durante a instalação do Python, evitando interrupções no redeploy.

### Why this release

Esta versão foi publicada para corrigir um problema de deploy introduzido por mudanças no comportamento do `mise` ao instalar o Python em ambientes de build mais recentes. O ajuste restaura a compatibilidade e permite que o projeto continue sendo publicado sem erros de instalação.

---

## [1.0.0] - 2026-04-27

### Added

- **Monitoramento em tempo real de palavras-chave** — O bot detecta automaticamente keywords em mensagens de múltiplos chats e canais
- **Sistema de alertas inteligente** — Alertas detalhados com contexto completo (chat, usuário, horário)
- **Gerenciamento de keywords via comandos** — Adicione, remova e liste palavras-chave sem reiniciar o bot
  - `/adicionar <palavra>` — Adiciona uma nova palavra-chave
  - `/remover <palavra>` — Remove uma palavra-chave
  - `/listar` — Lista todas as palavras-chave monitoradas
  - `/ajuda` — Mostra help com todos os comandos
- **Persistência em MongoDB Atlas** — Armazenamento robusto de keywords e sessão Telegram
- **Autenticação segura com Telethon** — Usa session strings para autenticação segura com a conta pessoal
- **Logging estruturado** — Sistema de logs detalhado para debugging e monitoramento
- **Setup assistido** — Script `setup_session.py` para autenticação interativa na primeira execução
- **Arquitetura assíncrona** — Construído 100% com async/await para máxima concorrência
- **Tratamento de erros robusto** — Recuperação elegante de falhas de conexão e timeouts
- **Timezone support** — Alertas em horário local (BRT) configurable

### Technical Details

- **Backend:** Python 3.9+
- **Telegram API:** Telethon 1.34.0
- **Banco de dados:** MongoDB Atlas com Motor (driver async)
- **Autenticação:** python-dotenv para gerenciamento de credenciais
- **Estrutura:** Modular com separação de concerns (handlers, database, config)

### Features Principais

✨ Detecção case-insensitive de palavras-chave  
✨ Suporte a múltiplos chats/canais simultaneously  
✨ Encaminhamento automático de mensagens originais  
✨ Informações detalhadas do remetente (nome, username)  
✨ Índice único no MongoDB para evitar duplicação  
✨ Ignora automaticamente o grupo de controle para evitar loops  

---

## Roadmap para versões futuras

### Planejado

- [ ] Paginação para `/listar` com muitas keywords
- [ ] Busca/filtragem de histórico de alertas
- [ ] Palavras-chave com expressões regulares
- [ ] Notificações em diferentes canais (e-mail, Webhook)
- [ ] Dashboard web para visualizar estatísticas
- [ ] Exportar logs de alertas em CSV/JSON
- [ ] Suporte a múltiplas contas simultâneas
- [ ] Integração com Sentry para error tracking

---

## Notas de Versão

### v1.0.0

Primeira release estável com todas as features essenciais funcionando corretamente em produção. O bot foi testado em múltiplos cenários e ambientes.

**Como instalar v1.0.0:**

```bash
git clone https://github.com/seu-usuario/telegram-keyword-monitor-bot.git
cd telegram-keyword-monitor-bot
pip install -r requirements.txt
python setup_session.py
python main.py
```

Consulte o [README.md](README.md) para instruções detalhadas.

---

## Convenção de Commits

Este projeto segue [Conventional Commits](https://www.conventionalcommits.org/pt-br/):

- `feat:` nova funcionalidade
- `fix:` correção de bug
- `docs:` mudanças na documentação
- `refactor:` refatoração de código (sem mudança de funcionalidade)
- `test:` adição ou modificação de testes
- `chore:` atualizações de build, dependências, etc.

---

**Última atualização:** 14 de Dezembro de 2026
