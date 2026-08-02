"""
Auto-responder para Facebook Messenger (Páginas do Facebook)
=============================================================

Este servidor:

1. Recebe os webhooks oficiais do Messenger Platform (Meta) e responde
   automaticamente com uma mensagem pré-definida sempre que uma Página
   recebe uma mensagem nova de um cliente.
2. Expõe um painel web (em "/") pra você cadastrar/editar/remover as
   Páginas monitoradas e a mensagem automática, sem precisar mexer em
   arquivo nenhum na mão.

Funciona com QUALQUER número de Páginas do Facebook ao mesmo tempo.

Requisitos (ver README.md para o passo a passo completo):
  1. Um App no Meta for Developers com o produto "Messenger" adicionado.
  2. Cada Página conectada ao App, com um Page Access Token gerado.
  3. O Webhook do App configurado apontando pra este servidor (precisa de
     HTTPS público — em teste local, use ngrok/cloudflared).
  4. Assinatura do campo "messages" no webhook de cada Página.

Este script usa SOMENTE a API oficial da Meta. Ele não faz login nem
automação de navegador em conta nenhuma — por isso funciona apenas com
Páginas (perfis de negócio), que é o único tipo de conta que a Meta libera
para automação de mensagens.
"""

import hashlib
import hmac
import json
import logging
import os
import secrets
from functools import wraps
from pathlib import Path

import requests
from dotenv import load_dotenv
from flask import Flask, jsonify, redirect, render_template, request, session, url_for, abort

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger("fb-autoresponder")

app = Flask(__name__)

# ---------------------------------------------------------------------------
# Configuração
# ---------------------------------------------------------------------------

VERIFY_TOKEN = os.environ.get("VERIFY_TOKEN", "")
APP_SECRET = os.environ.get("APP_SECRET", "")  # opcional, mas recomendado
FALLBACK_DEFAULT_MESSAGE = os.environ.get(
    "DEFAULT_MESSAGE",
    "Olá! Recebemos sua mensagem e já retornamos em breve. 🙂",
)
GRAPH_API_VERSION = os.environ.get("GRAPH_API_VERSION", "v20.0")
CONFIG_PATH = Path(os.environ.get("PAGES_CONFIG", "config/pages.json"))
SETTINGS_PATH = Path(os.environ.get("SETTINGS_CONFIG", "config/settings.json"))

app.secret_key = os.environ.get("FLASK_SECRET_KEY") or secrets.token_hex(32)

ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD")
if not ADMIN_PASSWORD:
    ADMIN_PASSWORD = secrets.token_urlsafe(9)
    log.warning(
        "ADMIN_PASSWORD não definido no .env — gerada uma senha TEMPORÁRIA "
        "só pra esta execução, use-a pra entrar no painel: %s",
        ADMIN_PASSWORD,
    )
    log.warning(
        "Defina ADMIN_PASSWORD no seu .env pra ter uma senha fixa entre "
        "reinicializações do servidor."
    )


# ---------------------------------------------------------------------------
# Persistência (config/pages.json + config/settings.json)
# ---------------------------------------------------------------------------

def load_pages_raw() -> list:
    """Lê config/pages.json cru (lista de dicts), como está em disco."""
    if not CONFIG_PATH.exists():
        return []
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        log.exception("Não foi possível ler %s", CONFIG_PATH)
        return []


def save_pages_raw(pages: list) -> None:
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(pages, f, ensure_ascii=False, indent=2)


def load_pages_dict() -> dict:
    """dict {page_id: {apelido, access_token, message}}"""
    pages = {}
    for entry in load_pages_raw():
        page_id = str(entry.get("page_id", "")).strip()
        if not page_id:
            continue
        pages[page_id] = {
            "apelido": entry.get("apelido") or f"Página {page_id}",
            "access_token": entry.get("access_token", ""),
            "message": entry.get("message") or None,
        }
    return pages


def get_default_message() -> str:
    if SETTINGS_PATH.exists():
        try:
            with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            msg = data.get("default_message")
            if msg:
                return msg
        except (json.JSONDecodeError, OSError):
            log.exception("Não foi possível ler %s", SETTINGS_PATH)
    return FALLBACK_DEFAULT_MESSAGE


def save_default_message(text: str) -> None:
    SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
        json.dump({"default_message": text}, f, ensure_ascii=False, indent=2)


def mask_token(token: str) -> str:
    if not token:
        return ""
    if len(token) <= 10:
        return "•" * len(token)
    return f"{token[:6]}{'•' * 10}{token[-4:]}"


# ---------------------------------------------------------------------------
# Autenticação simples do painel (sessão + senha única de administrador)
# ---------------------------------------------------------------------------

def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("logged_in"):
            if request.path.startswith("/api/"):
                return jsonify({"error": "not_authenticated"}), 401
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)

    return wrapped


@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        password = request.form.get("password", "")
        if hmac.compare_digest(password, ADMIN_PASSWORD):
            session["logged_in"] = True
            next_url = request.args.get("next") or url_for("dashboard")
            return redirect(next_url)
        error = "Senha incorreta. Tente novamente."
    return render_template("login.html", error=error)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/", methods=["GET"])
@login_required
def dashboard():
    return render_template("dashboard.html")


# ---------------------------------------------------------------------------
# API do painel (protegida por login) — gerencia config/pages.json
# ---------------------------------------------------------------------------

@app.route("/api/settings", methods=["GET"])
@login_required
def api_get_settings():
    return jsonify({"default_message": get_default_message()})


@app.route("/api/settings", methods=["PUT"])
@login_required
def api_update_settings():
    data = request.get_json(silent=True) or {}
    text = (data.get("default_message") or "").strip()
    if not text:
        return jsonify({"error": "A mensagem padrão não pode ficar vazia."}), 400
    save_default_message(text)
    return jsonify({"ok": True, "default_message": text})


@app.route("/api/pages", methods=["GET"])
@login_required
def api_list_pages():
    result = []
    for entry in load_pages_raw():
        page_id = str(entry.get("page_id", ""))
        token = entry.get("access_token", "")
        result.append(
            {
                "page_id": page_id,
                "apelido": entry.get("apelido") or f"Página {page_id}",
                "message": entry.get("message") or None,
                "has_token": bool(token),
                "token_preview": mask_token(token),
            }
        )
    return jsonify(result)


@app.route("/api/pages", methods=["POST"])
@login_required
def api_create_page():
    data = request.get_json(silent=True) or {}
    page_id = str(data.get("page_id", "")).strip()
    apelido = (data.get("apelido") or "").strip()
    access_token = (data.get("access_token") or "").strip()
    message = (data.get("message") or "").strip() or None

    if not page_id or not access_token:
        return jsonify({"error": "Page ID e Access Token são obrigatórios."}), 400

    pages = load_pages_raw()
    if any(str(p.get("page_id")) == page_id for p in pages):
        return jsonify({"error": "Já existe uma página cadastrada com esse Page ID."}), 409

    pages.append(
        {
            "page_id": page_id,
            "apelido": apelido or f"Página {page_id}",
            "access_token": access_token,
            "message": message,
        }
    )
    save_pages_raw(pages)
    log.info("Página %s cadastrada via painel.", page_id)
    return jsonify({"ok": True}), 201


@app.route("/api/pages/<page_id>", methods=["PUT"])
@login_required
def api_update_page(page_id):
    data = request.get_json(silent=True) or {}
    pages = load_pages_raw()

    for entry in pages:
        if str(entry.get("page_id")) == page_id:
            if "apelido" in data:
                entry["apelido"] = (data.get("apelido") or "").strip() or f"Página {page_id}"
            if "message" in data:
                entry["message"] = (data.get("message") or "").strip() or None
            new_token = (data.get("access_token") or "").strip()
            if new_token:
                # Campo de token vazio = manter o token atual (não sobrescrever)
                entry["access_token"] = new_token
            save_pages_raw(pages)
            log.info("Página %s atualizada via painel.", page_id)
            return jsonify({"ok": True})

    return jsonify({"error": "Página não encontrada."}), 404


@app.route("/api/pages/<page_id>", methods=["DELETE"])
@login_required
def api_delete_page(page_id):
    pages = load_pages_raw()
    new_pages = [p for p in pages if str(p.get("page_id")) != page_id]
    if len(new_pages) == len(pages):
        return jsonify({"error": "Página não encontrada."}), 404
    save_pages_raw(new_pages)
    log.info("Página %s removida via painel.", page_id)
    return jsonify({"ok": True})


# ---------------------------------------------------------------------------
# Verificação de assinatura do webhook (recomendado pela Meta)
# ---------------------------------------------------------------------------

def verify_signature(req) -> bool:
    if not APP_SECRET:
        # Sem APP_SECRET configurado, pula a verificação (não recomendado
        # em produção, mas útil pra testar rápido).
        return True

    signature = req.headers.get("X-Hub-Signature-256", "")
    if not signature.startswith("sha256="):
        return False

    expected = hmac.new(
        APP_SECRET.encode("utf-8"), req.data, hashlib.sha256
    ).hexdigest()
    provided = signature.split("sha256=", 1)[1]
    return hmac.compare_digest(expected, provided)


# ---------------------------------------------------------------------------
# Rotas do webhook do Messenger
# ---------------------------------------------------------------------------

@app.route("/webhook", methods=["GET"])
def verify_webhook():
    """Passo de verificação exigido pela Meta ao configurar o webhook."""
    mode = request.args.get("hub.mode")
    token = request.args.get("hub.verify_token")
    challenge = request.args.get("hub.challenge")

    if mode == "subscribe" and token == VERIFY_TOKEN:
        log.info("Webhook verificado com sucesso.")
        return challenge, 200

    log.warning("Falha na verificação do webhook (token incorreto).")
    return "Forbidden", 403


@app.route("/webhook", methods=["POST"])
def handle_webhook():
    if not verify_signature(request):
        log.warning("Assinatura inválida no webhook recebido.")
        abort(403)

    data = request.get_json(silent=True) or {}

    if data.get("object") != "page":
        return "OK", 200

    # Carrega a config na hora, sempre atualizada com o que estiver salvo
    # pelo painel — sem precisar reiniciar o servidor a cada mudança.
    pages = load_pages_dict()
    default_message = get_default_message()

    for entry in data.get("entry", []):
        page_id = str(entry.get("id"))
        for event in entry.get("messaging", []):
            try:
                handle_messaging_event(page_id, event, pages, default_message)
            except Exception:
                log.exception(
                    "Erro inesperado processando evento da página %s", page_id
                )

    # A Meta exige resposta rápida (200) pra não re-tentar o envio do evento.
    return "OK", 200


def handle_messaging_event(page_id: str, event: dict, pages: dict, default_message: str):
    # Ignora eco de mensagens que a própria página enviou, e ignora eventos
    # que não são mensagens de texto de cliente (delivery, read, postback...)
    message = event.get("message")
    if not message or message.get("is_echo"):
        return

    sender_id = event.get("sender", {}).get("id")
    if not sender_id:
        return

    page_cfg = pages.get(page_id)
    if not page_cfg:
        log.warning(
            "Mensagem recebida da página %s, mas ela não está cadastrada no "
            "painel. Ignorando.",
            page_id,
        )
        return

    text = page_cfg.get("message") or default_message
    log.info("Mensagem recebida na página %s de %s", page_id, sender_id)
    send_message(page_cfg["access_token"], sender_id, text)


def send_message(access_token: str, recipient_id: str, text: str):
    """Envia a mensagem via Graph API. Nunca deixa uma exceção subir daqui:
    um erro de rede ou de token não pode derrubar a resposta 200 que a Meta
    espera do webhook (senão ela fica reenviando o mesmo evento)."""
    url = f"https://graph.facebook.com/{GRAPH_API_VERSION}/me/messages"
    payload = {
        "recipient": {"id": recipient_id},
        "messaging_type": "RESPONSE",
        "message": {"text": text},
    }
    params = {"access_token": access_token}

    try:
        resp = requests.post(url, params=params, json=payload, timeout=10)
        if resp.status_code != 200:
            log.error(
                "Falha ao enviar resposta automática (%s): %s",
                resp.status_code,
                resp.text,
            )
        else:
            log.info("Resposta automática enviada para %s", recipient_id)
    except requests.RequestException:
        log.exception(
            "Erro de rede ao tentar enviar resposta automática para %s",
            recipient_id,
        )


@app.route("/health", methods=["GET"])
def health():
    return {"status": "ok", "pages_configured": len(load_pages_dict())}, 200


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
