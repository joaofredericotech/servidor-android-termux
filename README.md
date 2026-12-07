# 🏠 Servidor Doméstico 24/7 - Termux + PM2 + Telegram Bot

## 📋 Visão Geral

Este é um projeto de servidor doméstico completo rodando no Android (Termux), com arquitetura modular e cinco serviços integrados via Telegram. Projeto pronto para publicação no GitHub público sem exposição de segredos.

## 🏗️ Arquitetura Completa

```mermaid
flowchart TD
    subgraph Android/Termux
        A[Termux Environment]:::termux
    end

    subgraph PM2 Process Manager
        B[dashboard]:::pm2
        C[tunel-dashboard]:::pm2
        D[vigia-tunel]:::pm2
        E[bot-ofertas]:::pm2
        F[hermes-agent]:::pm2
    end

    subgraph Telegram Network
        G[@BotFather Bot Token]:::telegram
        H[Telegram API]:::telegram
        I[Telegram User/Chat]:::telegram
    end

    subgraph Cloudflare
        J[Cloudflare Tunnel]:::cloudflare
    end

    style Android fill:#141414,color:#c5c5c5,stroke:#ff6b6b,stroke-width:2px
    style PM2 fill:#70e000,color:#111,stroke:#70e000,stroke-width:1px
    style Telegram fill:#0088cc,color:#fff,stroke:#0088cc,stroke-width:1px
    style Cloudflare fill:#ff6b6b,color:#fff,stroke:#ff6b6b,stroke-width:2px

    %% Flows
    A -->|ligações HTTPS| J
    J -->|tunel| B
    J -->|monitoramento| C
    C -->|alertas| H
    D -->|monitor| H
    E -->|ofertas| H
    F -->|comando| H
    H -->|resposta| A
```

### Sub-serviços dentro de bot-ofertas:

```mermaid
flowchart LR
    subgraph Ofertas Pipeline
        O1[config.yaml - filtros e intervalos]
        O2[ambiente .env - credenciais ML/Amazon/Shopee/AliExpress]
        O3[sources/amazon.py - scraping + Creators API]
        O4[sources/mercadolivre.py - scraping + Linkbuilder]
        O5[sources/shopee.py - scraping]
        O6[sources/aliexpress.py - API dropshipping]
        O7[yaml parser config.py]
        O8[SQLite database ofertas.db]
        O9[telegram_poster.py - envio ao canal]
        O10[pipeline.py - orquestração]
    end

    O1 --> O2
    O2 --> O3
    O2 --> O4
    O2 --> O5
    O2 --> O6
    O3 --> O7
    O4 --> O7
    O5 --> O7
    O6 --> O7
    O7 --> O8
    O8 --> O9
    O9 -->|posts automáticos| H
    O10 -->|agendamento| O1
```

## 📁 Estrutura de Pastas

```
/projeto-github-publico/
├── .env.example          # Modelo de variáveis de ambiente (NUNCA commitar!)
├── .gitignore            # Bloqueia segredos, caches e lixo de navegador
├── README.md             # Esta documentação
├── server.js             # Servidor Node.js/Express (telemetria + controle PM2)
├── avisar_tunel.py       # Monitora logs PM2 e envia alerta Telegram
├── config.yaml           # Configurações do bot-ofertas (intervalos, filtros)
├── hermes-config/
│   └── config.example.yaml  # Config sanitizada do Hermes Agent
├── ofertas/              # Bot de Ofertas (Python + Playwright)
│   ├── __init__.py
│   ├── __main__.py
│   ├── main.py          # Entry point com argparse
│   ├── config.py        # Lê .env + config.yaml via os.getenv()
│   ├── db.py            # SQLite de ofertas (criado automaticamente)
│   ├── pipeline.py      # Orquestração de coleta e disparo
│   ├── painel.py        # Painel interativo (Telegram + HTML)
│   ├── painel_html.py # Template de painel web
│   ├── bot_interativo.py # Conversor de links e formatação
│   ├── telegram_poster.py # Envio de mensagens ao Telegram
│   ├── sources/
│   │   ├── amazon.py
│   │   ├── mercadolivre.py
│   │   ├── shopee.py
│   │   └── aliexpress.py
│   ├── utils.py
│   ├── models.py
│   ├── formatter.py
│   ├── formatter.py
│   ├── nichos.py
│   ├── config.py
│   ├── db.py
│   └── main.py
├── public/
│   └── index.html       # Interface frontend para dashboard
├── package.json          # Dependências Node.js (express, pm2)
├── package-lock.json
├── pyproject.toml        # Dependências Python
├── uv.lock
├── requirements.txt      # <-- Será gerado (ver abaixo)
└── uv/                 # Gerenciador de pacotes Python
```

## 🔧 Variáveis de Ambiente (.env)

Crie um arquivo `.env` na raiz copiando `.env.example` e preenchendo com seus dados reais:

```bash
cp .env.example .env
# Edite com seus valores reais
```

### Todas as variáveis suportadas:

| Seção | Variável | Descrição | Obrigatório |
|-------|----------|-----------|-------------|
| **Dashboard** | `DASHBOARD_AUTH_USER` | Usuário de login Basic Auth | Não |
| | `DASHBOARD_AUTH_PASS` | Senha de login Basic Auth | Não |
| **Vigia do Túnel** | `VIGIA_TELEGRAM_BOT_TOKEN` | Token do bot @BotFather | **Sim** |
| | `VIGIA_CHAT_ID` | ID do chat/usuário para alertas | **Sim** |
| **Bot de Ofertas** | `TELEGRAM_BOT_TOKEN` | Token do bot @BotFather | **Sim** |
| | `TELEGRAM_CHAT_ID` | Canal/grupo destino das ofertas | **Sim** |
| | `TELEGRAM_OWNER_ID` | Seu user ID Telegram | **Sim** |
| | `ML_ETIQUETA` | Etiqueta de afiliado Mercado Livre | **Não** |
| | `AMAZON_TAG` | Tag Amazon Associates | **Não** |
| | `AMAZON_CREDENTIAL_ID` | ID Creators API Amazon | **Não** |
| | `AMAZON_CREDENTIAL_SECRET` | Secret Creators API Amazon | **Não** |
| | `SHOPEE_APP_ID` | App ID Shopee Affiliate | **Não** |
| | `SHOPEE_APP_SECRET` | App Secret Shopee Affiliate | **Não** |
| | `ALIEXPRESS_APP_KEY` | App Key AliExpress API | **Não** |
| | `ALIEXPRESS_APP_SECRET` | App Secret AliExpress API | **Não** |
| | `ALIEXPRESS_TRACKING_ID` | Tracking ID AliExpress | **Não** |
| **Hermes Agent** | `OPENROUTER_API_KEY` | Chave API OpenRouter (IA) | **Não** |

### Como obter cada um:

1. **Bot Telegram**: converse com @BotFather, comando `/newbot`
2. **Chat ID**: rode o bot em privado, envie `/id`, encaminhe um post do seu canal
3. **Etiquetas ML/Amazon**: painéis de afiliados respectivos
4. **Creators API Amazon**: Amazon Associates > Ferramentas > Creators API
5. **OpenRouter**: openrouter.ai > conta > API keys

## ⚙️ Instruções de Execução

### 1. Preparar o Ambiente

```bash
# 1. Clone o repositório
git clone https://github.com/seu-usuario/projeto-github-publico.git
cd projeto-github-publico

# 2. Instale dependências Node.js
npm install  # ou: yarn install

# 3. Instale dependências Python (usando uv recomendado)
uv venv .venv --python 3.12
source .venv/bin/activate  # Windows: .venv\\Scripts\\activate
uv pip install -r requirements.txt

# 4. Copie e edite .env
cp .env.example .env
# Preencha todos os campos obrigatórios listados acima
```

### 2. Inicializar PM2 (Todos os 5 serviços)

```bash
# Inicie o PM2 no boot (opcional)
pm2 startup termux

# Rode todos os serviços (modo fork)
pm2 start ecosystem.config.js  # ou inicie manualmente

# Ou inicie cada um manualmente:
pm2 start server.js --name "dashboard"
pm2 start avisar_tunel.py --name "vigia-tunel"
pm2 start ofertas/__main__.py --name "bot-ofertas"
pm2 start hermes-agent  # Se tiver configurado
```

### 3. Verificar Status

```bash
pm2 list          # Todos os 5 serviços devem aparecer "online"
pm2 logs          # Ver logs em tempo real
```

### 4. Acessar Dashboard

Abra no navegador (qualquer dispositivo na mesma rede):
```
http://localhost:3001
```
ou pelo IP do Android:
```
http://192.168.1.xxx:3001
```

Login (se configurado no .env): `AUTH_USER` / `AUTH_PASS`

## 📦 Dependências

### Node.js (`package.json`)

```json
{
  "dependencies": {
    "express": "^5.3.0",
    "pm2": "^7.1.4"
  }
}
```

### Python (`requirements.txt` - gerado a partir do pyproject.toml)

```text
beautifulsoup4>=4.12
curl-cffi>=0.17.0
lxml>=5.2
python-dotenv>=1.0
pyyaml>=6.0
requests>=2.32
telegram>=21.6
websocket-client>=1.9.2
```

> **Nota**: `uv` é o gerenciador recomendado (mais rápido que pip). O `pyproject.toml` já inclui todas as dependências oficiais listadas acima.

## 🚨 Segurança

- **NUNCA commite o arquivo `.env`** - ele contém credenciais reais
- O `.gitignore` já bloqueia `.env`, `data/`, `*.db`, `*.log`, `node_modules/`, etc.
- Todas as credenciais são lidas via `os.getenv()` / `process.env` - nunca hardcoded
- O servidor dashboard tem proteção Basic Auth (configurável via .env)
- O Cloudflare Tunnel isola seu IP real da internet

## 🛠️ Manutenção

### Atualizar dependências Node.js:
```bash
npm update
npm audit fix
```

### Atualizar dependências Python:
```bash
uv pip install --upgrade -r requirements.txt
# ou com pip: python -m pip install --upgrade -r requirements.txt
```

### Reiniciar serviços após atualizações:
```bash
pm2 restart all
```

### Ver logs de um serviço específico:
```bash
pm2 logs bot-ofertas
pm2 logs dashboard
pm2 logs vigia-tunel
```

## 📜 Licença

MIT - Livre para uso pessoal e projetos abertos. 
Não compartilhe o arquivo `.env` nem credenciais reais em repositórios públicos.
