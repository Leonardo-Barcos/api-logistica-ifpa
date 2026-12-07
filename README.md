# API Logística IFPA

API RESTful para gestão de remessas: cotação de frete, registro de envios e rastreio por eventos. Foi desenvolvida na disciplina de Computação em Nuvem e Arquitetura Orientada a Serviços (Bacharelado em Ciência da Computação, IFPA Campus Ananindeua) e está publicada como container Docker no Render.

- **URL pública:** `https://SEU-SERVICO.onrender.com` (documentação interativa em `/docs`)
- **Stack:** Python 3.11, FastAPI, Pydantic v2, Uvicorn, SQLite, Docker (Alpine)

## O que a API resolve

Uma transportadora atende vários clientes (lojas, distribuidoras) que registram remessas pela API. Cada remessa recebe um código de rastreio, tem o frete calculado no servidor e passa por um ciclo de status:

```
CRIADA ──> COLETADA ──> EM_TRANSITO ──> SAIU_PARA_ENTREGA ──> ENTREGUE
   │                          ^                  │
   └──> CANCELADA             └──────────────────┘  (entrega frustrada)
```

Transições fora desse fluxo são recusadas com `409 Conflict`. Alteração e cancelamento só são aceitos enquanto a remessa está em `CRIADA`.

## Endpoints

| Método | Rota | Autenticação | Descrição |
|---|---|---|---|
| GET | `/api/v1/health` | pública | Verificação de saúde |
| POST | `/api/v1/frete/cotacao` | `X-API-Key` | Simula o frete sem registrar |
| POST | `/api/v1/remessas` | `X-API-Key` | Registra remessa (201 + `Location`) |
| GET | `/api/v1/remessas` | `X-API-Key` | Lista remessas do cliente (`?status=`, `limite`, `deslocamento`) |
| GET | `/api/v1/remessas/{codigo}` | `X-API-Key` | Detalhe com histórico de rastreio |
| PUT | `/api/v1/remessas/{codigo}` | `X-API-Key` | Altera dados (só em `CRIADA`) e recalcula o frete |
| DELETE | `/api/v1/remessas/{codigo}` | `X-API-Key` | Cancela (só em `CRIADA`), mantendo o histórico |
| POST | `/api/v1/remessas/{codigo}/eventos` | `X-API-Key` | Registra evento de rastreio e avança o status |

Todos os erros seguem o mesmo formato:

```json
{ "status": 401, "erro": "Unauthorized", "detalhe": "Cabeçalho 'X-API-Key' ausente." }
```

### Cálculo do frete

| Faixa | Quando | Tarifa base | Por kg | Prazo (padrão) |
|---|---|---|---|---|
| LOCAL | mesma UF | R$ 18,00 | R$ 1,20 | 2 dias úteis |
| REGIONAL | UFs diferentes, mesma região | R$ 28,00 | R$ 1,90 | 4 dias úteis |
| NACIONAL | regiões diferentes | R$ 45,00 | R$ 3,10 | 7 dias úteis |

Fração de quilo conta como quilo cheio. A modalidade `EXPRESSA` multiplica o frete por 1,6 e reduz o prazo à metade (arredondado para cima). O seguro (ad valorem) é 0,5% do valor declarado. Os valores são calculados com `Decimal` para evitar erro de arredondamento de ponto flutuante.

## Segurança

| Camada | Como foi implementada |
|---|---|
| Transporte | HTTPS/TLS terminado pelo proxy reverso do Render. O Uvicorn roda com `--proxy-headers` para reconhecer o esquema original. |
| CORS | `CORSMiddleware` com origens configuráveis (`CORS_ORIGINS`), métodos e cabeçalhos explícitos e cache de preflight de 1 hora. `allow_credentials` fica desligado porque a API não usa cookies. |
| Autenticação | Cabeçalho `X-API-Key` validado por dependência do FastAPI antes de qualquer regra de negócio. Comparação com `hmac.compare_digest` (tempo constante). Falha retorna `401` com `WWW-Authenticate`. |
| Autorização por objeto (BOLA) | Cada chave identifica um cliente. Todas as consultas SQL filtram por `codigo` **e** `cliente_id`. Remessa de outro cliente responde `404`, igual a uma inexistente, para não confirmar que o código existe. Os códigos de rastreio são aleatórios (`secrets`), não sequenciais. |
| Entrada | DTOs Pydantic com limites de tamanho e faixa; campos desconhecidos são rejeitados (`extra="forbid"`), o que impede o cliente de enviar `cliente_id` ou `status` no corpo. |
| Segredos | Nenhuma chave no código. Sem `API_KEYS` a aplicação não sobe; chaves com menos de 24 caracteres são recusadas. |
| Container | Imagem Alpine multi-stage, processo sem root, sem cache do pip, `.dockerignore` excluindo testes, ambientes virtuais e `.env`. |
| Respostas | `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer` e `Cache-Control: no-store` nas rotas da API. |

## Variáveis de ambiente

| Variável | Obrigatória | Exemplo | Descrição |
|---|---|---|---|
| `API_KEYS` | sim | `loja-belem:Xk2...,distribuidora-maraba:9Qf...` | Pares `cliente:chave` separados por vírgula |
| `CORS_ORIGINS` | não | `https://painel.exemplo.com` | Origens permitidas, separadas por vírgula (padrão `*`) |
| `DB_PATH` | não | `/app/data/logistica.db` | Caminho do arquivo SQLite |
| `PORT` | não | `10000` | Porta HTTP (o Render define automaticamente) |
| `WEB_CONCURRENCY` | não | `2` | Número de processos do Uvicorn |

Para gerar uma chave forte:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

## Executando localmente

### Com Docker

```bash
docker build -t api-logistica-ifpa:v1 .
docker run -d -p 5000:5000 --name api-teste -e API_KEYS="loja-belem:chave-local-loja-belem-2026-abcdef" api-logistica-ifpa:v1
```

Acesse `http://localhost:5000/docs`. Para encerrar: `docker stop api-teste && docker rm api-teste`.

### Sem Docker

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
export API_KEYS="loja-belem:chave-local-loja-belem-2026-abcdef"   # PowerShell: $env:API_KEYS="..."
uvicorn app.main:app --reload --port 5000
```

### Testes automatizados

```bash
pytest -q
```

São 23 testes cobrindo autenticação, CORS, BOLA, regras de status, cálculo de frete e validação de entrada. O workflow em `.github/workflows/testes.yml` roda os testes e um build com healthcheck do container a cada push na `main`.

### Testando com curl

Os corpos de exemplo ficam em `exemplos/`, o que evita problemas de aspas no terminal do Windows. No PowerShell, use `curl.exe` no lugar de `curl`.

```bash
# 200: rota pública
curl -i http://localhost:5000/api/v1/health

# 401: sem chave
curl -i -X POST http://localhost:5000/api/v1/remessas -H "Content-Type: application/json" --data "@exemplos/remessa.json"

# 201: com chave
curl -i -X POST http://localhost:5000/api/v1/remessas -H "Content-Type: application/json" -H "X-API-Key: chave-local-loja-belem-2026-abcdef" --data "@exemplos/remessa.json"

# Preflight CORS
curl -i -X OPTIONS http://localhost:5000/api/v1/remessas -H "Origin: http://localhost:3000" -H "Access-Control-Request-Method: POST" -H "Access-Control-Request-Headers: Content-Type, X-API-Key"
```

## Deploy no Render

1. No Render, **New + → Web Service** e conecte este repositório.
2. **Runtime:** Docker. **Branch:** `main`. **Instance Type:** Free.
3. Em **Environment Variables**, cadastre `API_KEYS` com chaves geradas para produção (diferentes das usadas localmente).
4. Em **Advanced → Health Check Path**, informe `/api/v1/health`.
5. **Create Web Service.** Com o Auto-Deploy ativo, cada push na `main` gera um novo deploy.

## Limitações conhecidas

- No plano gratuito do Render o disco é efêmero: o SQLite é zerado a cada deploy ou reinício. Para persistência real, o próximo passo é trocar o repositório por PostgreSQL (o Render oferece um gerenciado).
- A instância gratuita hiberna após 15 minutos sem tráfego; a primeira requisição depois disso leva alguns segundos (cold start).
- As chaves são estáticas. Para usuários finais com sessão e expiração, o caminho seria JWT com rota de login.

## Estrutura

```
app/
├── main.py          # criação da aplicação, CORS, cabeçalhos e tratamento de erros
├── config.py        # leitura e validação das variáveis de ambiente
├── security.py      # dependência de autenticação por X-API-Key
├── schemas.py       # DTOs de entrada e saída
├── services.py      # regras de frete e transições de status
├── repository.py    # acesso ao SQLite, sempre filtrando por cliente
└── routers/
    ├── frete.py
    └── remessas.py
tests/               # pytest + TestClient
exemplos/            # corpos JSON para testes com curl
```

## Autores

Leonardo Barcos e Lucas Lobato.
