import re

from conftest import CHAVE_A, CHAVE_B

A = {"X-API-Key": CHAVE_A}
B = {"X-API-Key": CHAVE_B}
URL = "/api/v1/encomendas"


def criar(client, payload, headers=A):
    resposta = client.post(URL, json=payload, headers=headers)
    assert resposta.status_code == 201, resposta.text
    return resposta.json()


def mudar(client, id_encomenda, status, headers=A):
    return client.put(f"{URL}/{id_encomenda}/status", headers=headers,
                      json={"novo_status": status, "localizacao_atual": "CD Ananindeua"})


def assert_erro_padronizado(resposta, status, codigo):
    corpo = resposta.json()
    assert resposta.status_code == status, resposta.text
    assert set(corpo) == {"codigo_erro", "mensagem", "timestamp"}
    assert corpo["codigo_erro"] == codigo
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", corpo["timestamp"])


# Requisito 1: autenticação

def test_health_e_publico(client):
    resposta = client.get("/api/v1/health")
    assert resposta.status_code == 200
    assert resposta.json()["status"] == "ONLINE"


def test_post_sem_chave_retorna_401(client, encomenda_valida):
    resposta = client.post(URL, json=encomenda_valida)
    assert_erro_padronizado(resposta, 401, "NAO_AUTORIZADO")
    assert resposta.json()["mensagem"] == "Cabeçalho 'X-API-Key' ausente."
    assert "WWW-Authenticate" in resposta.headers


def test_chave_invalida_retorna_401(client, encomenda_valida):
    resposta = client.post(URL, json=encomenda_valida,
                           headers={"X-API-Key": "chave-que-nao-existe-123456"})
    assert_erro_padronizado(resposta, 401, "NAO_AUTORIZADO")


def test_todas_as_rotas_exigem_chave(client):
    chamadas = [
        ("post", URL),
        ("get", f"{URL}/LOG-000001"),
        ("put", f"{URL}/qualquer-id/status"),
        ("delete", f"{URL}/qualquer-id"),
    ]
    for metodo, url in chamadas:
        assert getattr(client, metodo)(url).status_code == 401, (metodo, url)


# Endpoint 1: cadastro

def test_cadastro_retorna_201_com_dto(client, encomenda_valida):
    resposta = client.post(URL, json=encomenda_valida, headers=A)
    corpo = resposta.json()
    assert resposta.status_code == 201
    assert re.fullmatch(r"LOG-\d{6}", corpo["codigo_rastreio"])
    assert re.fullmatch(r"[0-9a-f-]{36}", corpo["id_encomenda"])
    assert corpo["status"] == "REGISTRADO"
    assert corpo["valor_frete"] == 27.5  # 15 + 5 x 2,5
    assert resposta.headers["Location"] == f"{URL}/{corpo['codigo_rastreio']}"
    assert corpo["historico"][0]["status"] == "REGISTRADO"


def test_frete_expresso(client, encomenda_valida):
    corpo = criar(client, {**encomenda_valida, "peso_kg": 3, "modalidade": "EXPRESSO"})
    assert corpo["valor_frete"] == 55.0  # 25 + 10 x 3


def test_peso_zero_retorna_400(client, encomenda_valida):
    resposta = client.post(URL, json={**encomenda_valida, "peso_kg": 0}, headers=A)
    assert_erro_padronizado(resposta, 400, "DADOS_INVALIDOS")
    assert "peso_kg" in resposta.json()["mensagem"]


def test_modalidade_invalida_retorna_400(client, encomenda_valida):
    resposta = client.post(URL, json={**encomenda_valida, "modalidade": "AEREO"}, headers=A)
    assert_erro_padronizado(resposta, 400, "DADOS_INVALIDOS")


def test_cep_fora_do_formato_retorna_400(client, encomenda_valida):
    resposta = client.post(URL, json={**encomenda_valida, "cep_destino": "67030000"}, headers=A)
    assert_erro_padronizado(resposta, 400, "DADOS_INVALIDOS")


def test_campo_extra_e_rejeitado(client, encomenda_valida):
    resposta = client.post(URL, json={**encomenda_valida, "status": "ENTREGUE"}, headers=A)
    assert_erro_padronizado(resposta, 400, "DADOS_INVALIDOS")


# Endpoint 2: rastreamento

def test_rastreamento(client, encomenda_valida):
    codigo = criar(client, encomenda_valida)["codigo_rastreio"]
    resposta = client.get(f"{URL}/{codigo}", headers=A)
    assert resposta.status_code == 200
    assert resposta.json()["codigo_rastreio"] == codigo


def test_rastreamento_inexistente_retorna_404(client):
    assert_erro_padronizado(client.get(f"{URL}/LOG-000000", headers=A), 404,
                            "ENCOMENDA_NAO_ENCONTRADA")


# Endpoint 3: status

def test_fluxo_completo_com_historico(client, encomenda_valida):
    encomenda = criar(client, encomenda_valida)
    for status in ["EM_TRANSITO", "EM_TRANSITO", "SAIU_PARA_ENTREGA", "ENTREGUE"]:
        resposta = mudar(client, encomenda["id_encomenda"], status)
        assert resposta.status_code == 200, resposta.text
    corpo = client.get(f"{URL}/{encomenda['codigo_rastreio']}", headers=A).json()
    assert corpo["status"] == "ENTREGUE"
    assert [m["status"] for m in corpo["historico"]] == [
        "REGISTRADO", "EM_TRANSITO", "EM_TRANSITO", "SAIU_PARA_ENTREGA", "ENTREGUE"]


def test_status_final_nao_muda(client, encomenda_valida):
    id_ = criar(client, encomenda_valida)["id_encomenda"]
    client.delete(f"{URL}/{id_}", headers=A)
    assert_erro_padronizado(mudar(client, id_, "EM_TRANSITO"), 400, "STATUS_FINAL")


def test_pular_etapa_retorna_400(client, encomenda_valida):
    id_ = criar(client, encomenda_valida)["id_encomenda"]
    assert_erro_padronizado(mudar(client, id_, "ENTREGUE"), 400, "TRANSICAO_INVALIDA")


def test_status_de_id_inexistente_retorna_404(client):
    assert_erro_padronizado(mudar(client, "nao-existe", "EM_TRANSITO"), 404,
                            "ENCOMENDA_NAO_ENCONTRADA")


# Endpoint 4: cancelamento

def test_cancelamento(client, encomenda_valida):
    id_ = criar(client, encomenda_valida)["id_encomenda"]
    resposta = client.delete(f"{URL}/{id_}", headers=A)
    assert resposta.status_code == 200
    assert resposta.json() == {"mensagem": "Encomenda cancelada com sucesso.",
                               "id_encomenda": id_, "status": "CANCELADO"}


def test_nao_cancela_entregue_nem_cancelada(client, encomenda_valida):
    id_ = criar(client, encomenda_valida)["id_encomenda"]
    for status in ["EM_TRANSITO", "SAIU_PARA_ENTREGA", "ENTREGUE"]:
        mudar(client, id_, status)
    assert_erro_padronizado(client.delete(f"{URL}/{id_}", headers=A), 400, "STATUS_FINAL")

    outro = criar(client, encomenda_valida)["id_encomenda"]
    client.delete(f"{URL}/{outro}", headers=A)
    assert_erro_padronizado(client.delete(f"{URL}/{outro}", headers=A), 400, "STATUS_FINAL")


def test_cancelar_inexistente_retorna_404(client):
    assert_erro_padronizado(client.delete(f"{URL}/nao-existe", headers=A), 404,
                            "ENCOMENDA_NAO_ENCONTRADA")


# Requisito 3: BOLA

def test_cliente_nao_acessa_encomenda_de_outro(client, encomenda_valida):
    encomenda = criar(client, encomenda_valida, A)
    codigo, id_ = encomenda["codigo_rastreio"], encomenda["id_encomenda"]
    assert client.get(f"{URL}/{codigo}", headers=B).status_code == 404
    assert mudar(client, id_, "EM_TRANSITO", B).status_code == 404
    assert client.delete(f"{URL}/{id_}", headers=B).status_code == 404
    assert client.get(f"{URL}/{codigo}", headers=A).json()["status"] == "REGISTRADO"


# Requisito 2: CORS

def test_preflight_options(client):
    resposta = client.options(URL, headers={
        "Origin": "http://localhost:3000",
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "Content-Type, X-API-Key",
    })
    assert resposta.status_code == 200
    assert resposta.headers["access-control-allow-origin"] == "*"
    assert "x-api-key" in resposta.headers["access-control-allow-headers"].lower()


def test_resposta_comum_traz_allow_origin(client):
    resposta = client.get("/api/v1/health", headers={"Origin": "https://painel.exemplo.com"})
    assert resposta.headers["access-control-allow-origin"] == "*"


# Erros genéricos

def test_rota_inexistente_usa_formato_padrao(client):
    assert_erro_padronizado(client.get("/api/v1/nada"), 404, "RECURSO_NAO_ENCONTRADO")


def test_cabecalhos_de_seguranca(client):
    resposta = client.get("/api/v1/health")
    assert resposta.headers["x-content-type-options"] == "nosniff"
    assert resposta.headers["cache-control"] == "no-store"
