"""Bot do Telegram que avisa giveaways (jogos e itens gratis) da Steam, Epic Games
e Android, usando a API gratuita do GamerPower (https://www.gamerpower.com/api-read).

A cada rodada (de hora em hora, no GitHub Actions) ele faz UMA unica requisicao
a API e manda o resultado para todas as pessoas cadastradas, so o que cada uma
ainda nao recebeu.

Comandos: /start (cadastrar), /ativos (ver os giveaways atuais), /parar.

Instalar: pip install requests
Variavel de ambiente: TELEGRAM_TOKEN
"""
import json
import os

import requests

API_GIVEAWAYS = "https://www.gamerpower.com/api/giveaways"
# o filtro de plataformas e feito aqui, sobre o texto do campo "platforms"
PLATAFORMAS = ("steam", "epic games", "android")
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; AlertaJogosBot/1.0)",
    "Accept": "application/json",
}
ARQUIVO = "usuarios.json"
TOKEN = os.environ["TELEGRAM_TOKEN"]
API = f"https://api.telegram.org/bot{TOKEN}"
FONTE = "Dados: https://www.gamerpower.com"

BOAS_VINDAS = (
    "Cadastro feito! Vou te avisar de giveaways novos na Steam, Epic Games e "
    "Android.\n\n"
    "/ativos - ver os giveaways que estão valendo agora\n"
    "/parar - cancelar os avisos\n\n" + FONTE
)
AJUDA = "Comandos:\n/start - receber os avisos\n/ativos - ver os giveaways atuais\n/parar - cancelar\n\n" + FONTE


def de_interesse(g):
    plataformas = str(g.get("platforms", "")).lower()
    return any(p in plataformas for p in PLATAFORMAS)


def buscar_giveaways():
    """Faz a unica requisicao da rodada. Devolve lista (pode ser vazia) ou None se falhar.
    Os motivos de falha aparecem no log da execucao (aba Actions)."""
    try:
        r = requests.get(API_GIVEAWAYS, headers=HEADERS, timeout=30)
    except requests.RequestException as e:
        print(f"Erro de rede ao consultar a API: {e}")
        return None
    if r.status_code == 201:  # sem giveaways ativos
        return []
    if r.status_code != 200:
        print(f"API respondeu {r.status_code}: {r.text[:200]}")
        return None
    try:
        dados = r.json()
    except ValueError:
        print(f"Resposta nao e JSON: {r.text[:200]}")
        return None
    if not isinstance(dados, list):
        print(f"Formato inesperado: {str(dados)[:200]}")
        return None
    return [g for g in dados if de_interesse(g)]


def formata(g):
    linhas = [f"🎮 {g.get('title', 'Giveaway')}"]
    tipo = g.get("type")
    plataformas = g.get("platforms")
    if tipo or plataformas:
        linhas.append(" | ".join(x for x in (tipo, plataformas) if x))
    extras = []
    if g.get("worth") and g["worth"] != "N/A":
        extras.append(f"Valor: {g['worth']}")
    if g.get("end_date") and g["end_date"] != "N/A":
        extras.append(f"Termina: {g['end_date']}")
    if extras:
        linhas.append(" | ".join(extras))
    linhas.append(g.get("open_giveaway_url") or g.get("gamerpower_url") or "")
    linhas.append(FONTE)
    return "\n".join(l for l in linhas if l)


def lista_resumida(giveaways):
    """Mensagens (<= 4000 caracteres cada) com todos os giveaways atuais."""
    if not giveaways:
        return ["Não há giveaways ativos agora."]
    partes, atual = [], "Giveaways ativos agora:\n"
    for g in giveaways:
        item = (
            f"\n• {g.get('title', 'Giveaway')} ({g.get('platforms', '')})\n"
            f"{g.get('open_giveaway_url') or g.get('gamerpower_url') or ''}\n"
        )
        if len(atual) + len(item) > 4000:
            partes.append(atual)
            atual = ""
        atual += item
    partes.append(atual + "\n" + FONTE)
    return partes


def carregar():
    try:
        with open(ARQUIVO) as f:
            estado = json.load(f)
    except FileNotFoundError:
        estado = {}
    estado.setdefault("offset", 0)
    estado.setdefault("usuarios", {})
    return estado


def salvar(estado):
    with open(ARQUIVO, "w") as f:
        json.dump(estado, f, ensure_ascii=False, indent=1)


def enviar(chat_id, texto):
    """Devolve 'ok', 'bloqueado' (a pessoa bloqueou o bot) ou 'erro'."""
    try:
        r = requests.post(
            f"{API}/sendMessage",
            data={"chat_id": chat_id, "text": texto},
            timeout=30,
        )
    except requests.RequestException:
        return "erro"
    if r.status_code == 200:
        return "ok"
    if r.status_code == 403:
        return "bloqueado"
    return "erro"


def ler_mensagens(estado, giveaways):
    r = requests.get(
        f"{API}/getUpdates",
        params={"offset": estado["offset"], "timeout": 0},
        timeout=30,
    )
    for upd in r.json().get("result", []):
        estado["offset"] = upd["update_id"] + 1
        msg = upd.get("message")
        if not msg or "text" not in msg or msg["chat"].get("type") != "private":
            continue
        chat_id = str(msg["chat"]["id"])
        comando = msg["text"].strip().lower().split()[0]
        if comando.startswith("/start"):
            if chat_id in estado["usuarios"]:
                enviar(chat_id, "Você já está cadastrado. Envie /parar para cancelar.")
            else:
                # quem entra agora so recebe os giveaways NOVOS (os atuais ficam no /ativos)
                ja_ativos = [str(g["id"]) for g in giveaways or [] if "id" in g]
                estado["usuarios"][chat_id] = {"enviados": ja_ativos}
                enviar(chat_id, BOAS_VINDAS)
        elif comando.startswith("/ativos"):
            if giveaways is None:
                enviar(chat_id, "Não consegui consultar a API agora. Tente mais tarde.")
            else:
                for parte in lista_resumida(giveaways):
                    enviar(chat_id, parte)
        elif comando.startswith("/parar"):
            estado["usuarios"].pop(chat_id, None)
            enviar(chat_id, "Cadastro cancelado. Para voltar, envie /start.")
        else:
            enviar(chat_id, AJUDA)


def main():
    estado = carregar()
    giveaways = buscar_giveaways()  # unica requisicao a API nesta rodada
    ler_mensagens(estado, giveaways)
    salvar(estado)  # guarda cadastros mesmo se algo falhar depois

    if giveaways is not None:
        ids_ativos = {str(g["id"]) for g in giveaways if "id" in g}
        # do mais antigo para o mais novo, para o mais novo chegar por ultimo
        for g in reversed(giveaways):
            gid = str(g.get("id", ""))
            if not gid:
                continue
            pendentes = [
                u for u, d in estado["usuarios"].items() if gid not in d["enviados"]
            ]
            if not pendentes:
                continue
            mensagem = formata(g)
            for usuario in pendentes:
                resultado = enviar(usuario, mensagem)
                if resultado == "ok":
                    estado["usuarios"][usuario]["enviados"].append(gid)
                elif resultado == "bloqueado":
                    estado["usuarios"].pop(usuario, None)
        # giveaways que acabaram nao voltam: limpa a lista para nao crescer sem fim
        for d in estado["usuarios"].values():
            d["enviados"] = [i for i in d["enviados"] if i in ids_ativos]

    salvar(estado)


if __name__ == "__main__":
    main()
