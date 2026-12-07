from conftest import CHAVE_A, CHAVE_B

A = {"X-API-Key": CHAVE_A}
B = {"X-API-Key": CHAVE_B}


def criar(client, payload, headers=A):
    resposta = client.post("/api/v1/remessas", json=payload, headers=headers)
    assert resposta.status_code == 201, resposta.text
    return resposta.json()


# Requisito 1: autenticação

def test_health_e_publico(client):
    resposta = client.get("/api/v1/health")
    assert resposta.status_code == 200
    assert resposta.json()["status"] == "ONLINE"


def test_post_sem_chave_retorna_401_com_json(client, remessa_valida):
    resposta = client.post("/api/v1/remessas", json=remessa_valida)
    assert resposta.status_code == 401
    assert resposta.json()["detalhe"] == "Cabeçalho 'X-API-Key' ausente."
    assert "WWW-Authenticate" in resposta.headers


def test_chave_invalida_retorna_401(client, remessa_valida):
    resposta = client.post("/api/v1/remessas", json=remessa_valida,
                           headers={"X-API-Key": "chave-que-nao-existe-123456"})
    assert resposta.status_code == 401
    assert resposta.json()["erro"] == "Unauthorized"


def test_todas_as_rotas_de_mutacao_exigem_chave(client):
    codigo = "LGAAAAAAAAAA"
    chamadas = [
        ("post", "/api/v1/remessas"),
        ("put", f"/api/v1/remessas/{codigo}"),
        ("delete", f"/api/v1/remessas/{codigo}"),
        ("post", f"/api/v1/remessas/{codigo}/eventos"),
        ("post", "/api/v1/frete/cotacao"),
    ]
    for metodo, url in chamadas:
        assert getattr(client, metodo)(url).status_code == 401, (metodo, url)


def test_post_com_chave_retorna_201(client, remessa_valida):
    resposta = client.post("/api/v1/remessas", json=remessa_valida, headers=A)
    corpo = resposta.json()
    assert resposta.status_code == 201
    assert resposta.headers["Location"] == f"/api/v1/remessas/{corpo['codigo']}"
    assert corpo["status"] == "CRIADA"
    assert corpo["frete"]["faixa"] == "REGIONAL"
    assert len(corpo["eventos"]) == 1


# Requisito 2: CORS

def test_preflight_options(client):
    resposta = client.options(
        "/api/v1/remessas",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Content-Type, X-API-Key",
        },
    )
    assert resposta.status_code == 200
    assert resposta.headers["access-control-allow-origin"] == "*"
    assert "POST" in resposta.headers["access-control-allow-methods"]
    assert "x-api-key" in resposta.headers["access-control-allow-headers"].lower()


def test_resposta_comum_traz_allow_origin(client):
    resposta = client.get("/api/v1/health", headers={"Origin": "https://painel.exemplo.com"})
    assert resposta.headers["access-control-allow-origin"] == "*"


# Requisito 3: BOLA

def test_cliente_nao_le_remessa_de_outro(client, remessa_valida):
    codigo = criar(client, remessa_valida, A)["codigo"]
    assert client.get(f"/api/v1/remessas/{codigo}", headers=A).status_code == 200
    assert client.get(f"/api/v1/remessas/{codigo}", headers=B).status_code == 404


def test_cliente_nao_altera_nem_cancela_remessa_de_outro(client, remessa_valida):
    codigo = criar(client, remessa_valida, A)["codigo"]
    url = f"/api/v1/remessas/{codigo}"
    assert client.put(url, json=remessa_valida, headers=B).status_code == 404
    assert client.delete(url, headers=B).status_code == 404
    evento = {"status": "COLETADA", "local": "CD Ananindeua - PA"}
    assert client.post(f"{url}/eventos", json=evento, headers=B).status_code == 404
    assert client.get(url, headers=A).json()["status"] == "CRIADA"


def test_listagem_so_mostra_remessas_proprias(client, remessa_valida):
    criar(client, remessa_valida, A)
    criar(client, remessa_valida, A)
    criar(client, remessa_valida, B)
    assert len(client.get("/api/v1/remessas", headers=A).json()) == 2
    assert len(client.get("/api/v1/remessas", headers=B).json()) == 1


def test_campo_cliente_id_no_corpo_e_rejeitado(client, remessa_valida):
    resposta = client.post("/api/v1/remessas", json={**remessa_valida, "cliente_id": "outro"},
                           headers=A)
    assert resposta.status_code == 422


# Regras de negócio

def test_fluxo_completo_de_rastreio(client, remessa_valida):
    codigo = criar(client, remessa_valida)["codigo"]
    url = f"/api/v1/remessas/{codigo}/eventos"
    for status in ["COLETADA", "EM_TRANSITO", "SAIU_PARA_ENTREGA", "ENTREGUE"]:
        resposta = client.post(url, json={"status": status, "local": "Manaus - AM"}, headers=A)
        assert resposta.status_code == 201, resposta.text
    corpo = client.get(f"/api/v1/remessas/{codigo}", headers=A).json()
    assert corpo["status"] == "ENTREGUE"
    assert [e["status"] for e in corpo["eventos"]][-1] == "ENTREGUE"


def test_transicao_invalida_retorna_409(client, remessa_valida):
    codigo = criar(client, remessa_valida)["codigo"]
    resposta = client.post(f"/api/v1/remessas/{codigo}/eventos",
                           json={"status": "ENTREGUE", "local": "Manaus - AM"}, headers=A)
    assert resposta.status_code == 409


def test_nao_cancela_depois_de_coletada(client, remessa_valida):
    codigo = criar(client, remessa_valida)["codigo"]
    client.post(f"/api/v1/remessas/{codigo}/eventos",
                json={"status": "COLETADA", "local": "Ananindeua - PA"}, headers=A)
    assert client.delete(f"/api/v1/remessas/{codigo}", headers=A).status_code == 409
    assert client.put(f"/api/v1/remessas/{codigo}", json=remessa_valida,
                      headers=A).status_code == 409


def test_cancelamento(client, remessa_valida):
    codigo = criar(client, remessa_valida)["codigo"]
    assert client.delete(f"/api/v1/remessas/{codigo}", headers=A).status_code == 204
    assert client.get(f"/api/v1/remessas/{codigo}", headers=A).json()["status"] == "CANCELADA"


def test_atualizacao_recalcula_frete(client, remessa_valida):
    codigo = criar(client, remessa_valida)["codigo"]
    novo = {**remessa_valida, "destino": {"cidade": "Belém", "uf": "PA"}}
    corpo = client.put(f"/api/v1/remessas/{codigo}", json=novo, headers=A).json()
    assert corpo["frete"]["faixa"] == "LOCAL"


def test_cotacao_de_frete(client):
    payload = {
        "origem": {"cidade": "Ananindeua", "uf": "PA"},
        "destino": {"cidade": "São Paulo", "uf": "SP"},
        "peso_kg": 2.2,
        "valor_declarado": 1000,
        "modalidade": "EXPRESSA",
    }
    corpo = client.post("/api/v1/frete/cotacao", json=payload, headers=A).json()
    # (45,00 + 3 kg x 3,10) x 1,6 = 86,88 ; seguro 0,5% de 1000 = 5,00
    assert corpo == {"faixa": "NACIONAL", "valor_frete": 86.88, "valor_seguro": 5.0,
                     "valor_total": 91.88, "prazo_dias_uteis": 4}


# Requisições malformadas

def test_payload_invalido_retorna_422_com_campos(client, remessa_valida):
    resposta = client.post("/api/v1/remessas", json={**remessa_valida, "peso_kg": -1},
                           headers=A)
    assert resposta.status_code == 422
    assert resposta.json()["detalhe"][0]["campo"] == "body.peso_kg"


def test_codigo_fora_do_padrao_retorna_422(client):
    assert client.get("/api/v1/remessas/1", headers=A).status_code == 422


def test_cabecalhos_de_seguranca(client):
    resposta = client.get("/api/v1/health")
    assert resposta.headers["x-content-type-options"] == "nosniff"
    assert resposta.headers["cache-control"] == "no-store"
