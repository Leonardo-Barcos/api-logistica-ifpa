# LogiCloud API

API RESTful da LogiCloud Express para gestão de encomendas na Região Metropolitana de Belém: cadastro com cálculo de frete, rastreamento por código, atualização de status e cancelamento. Implementa a ficha do **Domínio 1 (Logística & Frotas)** da disciplina de Computação em Nuvem e Arquitetura Orientada a Serviços (Bacharelado em Ciência da Computação, IFPA Campus Ananindeua) e está publicada como container Docker no Render.

- **URL pública:** https://api-logistica-ifpa.onrender.com (documentação interativa em `/docs`)
- **Stack:** Python 3.11, FastAPI, Pydantic v2, Uvicorn, SQLite, Docker (Alpine)

## Regras de negócio

```
REGISTRADO ──> EM_TRANSITO ──> SAIU_PARA_ENTREGA ──> ENTREGUE
     │               │                 │
     └───────────────┴─────────────────┴──> CANCELADO
```

- `peso_kg` precisa ser maior que zero e `cep_destino` segue o formato `XXXXX-XXX`.
- Frete: R$ 15,00 + R$ 5,00/kg na modalidade `CONVENCIONAL`; R$ 25,00 + R$ 10,00/kg na `EXPRESSO` (cálculo com `Decimal`).
- Encomendas `ENTREGUE` ou `CANCELADO` não mudam mais de status nem podem ser canceladas de novo.
- Pular etapas do fluxo é recusado. Repetir o status atual registra só a nova localização (por exemplo, a passagem por outro centro de distribuição durante o trânsito).
- Cada mudança gera uma movimentação no histórico, devolvido no rastreamento.

## Endpoints

| Método | Rota | Sucesso | Erros |
|---|---|---|---|
| GET | `/api/v1/health` (pública) | 200 | |
| POST | `/api/v1/encomendas` | 201 `EncomendaDTO` | 400, 401 |
| GET | `/api/v1/encomendas/{codigo_rastreio}` | 200 `EncomendaDTO` com histórico | 401, 404 |
| PUT | `/api/v1/encomendas/{id_encomenda}/status` | 200 `EncomendaDTO` | 400, 401, 404 |
| DELETE | `/api/v1/encomendas/{id_encomenda}` | 200 mensagem de cancelamento | 400, 401, 404 |

Todos os erros seguem o formato padronizado da ficha:

```json
{ "codigo_erro": "ENCOMENDA_NAO_ENCONTRADA", "mensagem": "Nenhuma encomenda encontrada para 'LOG-000000'.", "timestamp": "2026-12-07T02:51:43Z" }
```

Dados inválidos retornam **400** (e não o 422 padrão do FastAPI), com a lista de campos e o motivo em português.

## Segurança

| Camada | Como foi implementada |
|---|---|
| Transporte | HTTPS/TLS terminado pelo proxy reverso do Render. O Uvicorn roda com `--proxy-headers` para reconhecer o esquema original. |
| CORS | `CORSMiddleware` com origens configuráveis (`CORS_ORIGINS`), métodos e cabeçalhos explícitos e cache de preflight de 1 hora. `allow_credentials` fica desligado porque a API não usa cookies. |
| Autenticação | Cabeçalho `X-API-Key` validado por dependência do FastAPI antes de qualquer regra de negócio. Comparação com `hmac.compare_digest` (tempo constante). Falha retorna `401` com `WWW-Authenticate`. |
| Autorização por objeto (BOLA) | Cada chave identifica um cliente. Todas as consultas SQL filtram pelo identificador **e** pelo `cliente_id`. Encomenda de outro cliente responde `404`, igual a uma inexistente, para não confirmar que ela existe. O `id_encomenda` é um UUID4 e o código de rastreio é sorteado com `secrets`, mas o formato `LOG-NNNNNN` da ficha tem só um milhão de combinações: a proteção real é o filtro por cliente. |
| Entrada | DTOs Pydantic com limites de tamanho, faixa e formato; campos desconhecidos são rejeitados (`extra="forbid"`), o que impede o cliente de enviar `cliente_id` ou `status` no corpo. Erros inesperados viram `500` com mensagem genérica, sem stack trace. |
| Segredos | Nenhuma chave no código. Sem `API_KEYS` a aplicação não sobe; chaves com menos de 24 caracteres são recusadas. |
| Container | Imagem Alpine multi-stage, processo sem root, sem pip nem cache na imagem final, `.dockerignore` excluindo testes, ambientes virtuais e `.env`. |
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

São 27 testes cobrindo os 4 endpoints, autenticação, CORS, BOLA, máquina de estados, cálculo de frete, formato de erro e validação de entrada. O workflow em `.github/workflows/testes.yml` roda os testes e um build com healthcheck do container a cada push na `main`.

### Testando com curl e Postman

Os corpos de exemplo ficam em `exemplos/`, o que evita problemas de aspas no terminal do Windows. No PowerShell, use `curl.exe` no lugar de `curl`.

```bash
# 200: rota pública
curl -i http://localhost:5000/api/v1/health

# 401: sem chave
curl -i -X POST http://localhost:5000/api/v1/encomendas -H "Content-Type: application/json" --data "@exemplos/encomenda.json"

# 201: com chave
curl -i -X POST http://localhost:5000/api/v1/encomendas -H "Content-Type: application/json" -H "X-API-Key: chave-local-loja-belem-2026-abcdef" --data "@exemplos/encomenda.json"

# 200: atualizar status (use o id_encomenda devolvido no cadastro)
curl -i -X PUT http://localhost:5000/api/v1/encomendas/ID_ENCOMENDA/status -H "Content-Type: application/json" -H "X-API-Key: chave-local-loja-belem-2026-abcdef" --data "@exemplos/status.json"

# Preflight CORS
curl -i -X OPTIONS http://localhost:5000/api/v1/encomendas -H "Origin: http://localhost:3000" -H "Access-Control-Request-Method: POST" -H "Access-Control-Request-Headers: Content-Type, X-API-Key"
```

A coleção `LogiCloud-API-Collection.postman_collection.json` tem 11 requisições com testes automáticos (sucesso e erro de cada endpoint). Depois de importar, preencha as variáveis `baseUrl` e `apiKey` e rode a coleção na ordem.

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
├── main.py          # aplicação, CORS, cabeçalhos de segurança e tratamento padronizado de erros
├── config.py        # leitura e validação das variáveis de ambiente
├── security.py      # dependência de autenticação por X-API-Key
├── schemas.py       # DTOs de entrada e saída
├── services.py      # cálculo de frete e máquina de estados
├── database.py      # persistência SQLite, sempre filtrando por cliente
├── erros.py         # exceção de negócio e formato de erro da ficha
└── routers/
    └── encomendas.py  # os 4 endpoints
tests/               # pytest + TestClient
exemplos/            # corpos JSON para testes com curl
LogiCloud-API-Collection.postman_collection.json
```

## Autores

Leonardo Barcos e Lucas Lobato.
