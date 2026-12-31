import os
import hmac
import hashlib
import json
import urllib.request
import urllib.error
from flask import Flask, request, jsonify

app = Flask(__name__)

# Rota de saúde (para testar se o servidor está online)
@app.get("/")
def health():
    return jsonify({"status": "ok", "app": "cache-direto-pix"})

# Rota para o app pedir a criação do Pix de 3%
@app.post("/criar-pix-reserva")
def criar_pix():
    dados = request.get_json(silent=True) or {}
    valor_total = float(dados.get("valor_total", 0))
    if valor_total <= 0:
        return jsonify({"erro": "valor_total inválido"}), 400
    
    taxa_3 = round(valor_total * 0.03, 2)
    # Aqui ligamos a chamada real do backend_pix.py
    return jsonify({
        "status": "pendente",
        "valor_total": valor_total,
        "taxa_reserva_3": taxa_3,
        "mensagem": "Endpoint pronto para ligar ao Mercado Pago"
    })

# Rota que o Mercado Pago vai chamar automaticamente quando o Pix for pago
def validar_assinatura_mp(req):
    secret = os.environ.get("MP_WEBHOOK_SECRET", "").strip()
    if not secret:
        return False

    x_signature = req.headers.get("x-signature", "")
    x_request_id = req.headers.get("x-request-id", "")
    if not x_signature or not x_request_id:
        return False

    ts = None
    v1 = None
    for parte in x_signature.split(","):
        chave_valor = parte.strip().split("=", 1)
        if len(chave_valor) == 2:
            if chave_valor[0] == "ts":
                ts = chave_valor[1]
            elif chave_valor[0] == "v1":
                v1 = chave_valor[1]

    if not ts or not v1:
        return False

    data_id = (
        req.args.get("data.id")
        or (req.get_json(silent=True) or {}).get("data", {}).get("id")
        or ""
    )
    data_id = str(data_id).lower()

    manifesto = f"id:{data_id};request-id:{x_request_id};ts:{ts};"
    hash_calculado = hmac.new(
        secret.encode("utf-8"),
        manifesto.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()

    return hmac.compare_digest(hash_calculado, v1)


_PAGAMENTOS_PROCESSADOS = set()

def consultar_pagamento_mp(payment_id):
    token = os.environ.get("MP_ACCESS_TOKEN", "").strip()
    if not token or not payment_id:
        return None

    url = f"https://api.mercadopago.com/v1/payments/{payment_id}"
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            corpo = resp.read().decode("utf-8")
            return json.loads(corpo)
    except urllib.error.HTTPError as e:
        print(f"Erro HTTP ao consultar pagamento {payment_id}: {e.code}")
        return None
    except Exception as e:
        print(f"Erro ao consultar pagamento {payment_id}: {e}")
        return None

def extrair_payment_id(req):
    payload = req.get_json(silent=True) or {}
    data_obj = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    return (
        req.args.get("data.id")
        or data_obj.get("id")
        or (req.args.get("id") if req.args.get("topic") == "payment" else None)
    )

@app.route("/webhook_pix", methods=["GET", "POST"])
def webhook_pix():
    if request.method == "GET":
        return jsonify({"status": "ok", "rota": "webhook_pix"}), 200

    if not validar_assinatura_mp(request):
        print("Webhook rejeitado: assinatura inválida")
        return jsonify({"erro": "assinatura inválida"}), 401

    payload = request.get_json(silent=True) or {}
    payment_id = extrair_payment_id(request)
    if not payment_id:
        print("Webhook validado sem payment_id:", payload)
        return jsonify({"recebido": True, "aviso": "sem data.id"}), 200

    chave_id = str(payment_id).strip()
    pagamento = consultar_pagamento_mp(chave_id)
    if not pagamento:
        # 202/500 para o MP tentar novamente se a API falhar temporariamente
        return jsonify({"recebido": False, "erro": "falha ao consultar pagamento"}), 502

    status = pagamento.get("status")
    valor = pagamento.get("transaction_amount")
    ref_externa = pagamento.get("external_reference")

    # Idempotência em memória (em produção serverless, persistir no Firebase/Firestore)
    chave_dedup = f"{chave_id}:{status}"
    if chave_dedup in _PAGAMENTOS_PROCESSADOS:
        return jsonify({"recebido": True, "idempotente": True, "status": status}), 200

    _PAGAMENTOS_PROCESSADOS.add(chave_dedup)
    print(f"Pagamento {chave_id} | status={status} | valor={valor} | ref={ref_externa}")

    if status == "approved":
        # TODO: marcar reserva de 3% como confirmada no Firebase
        print(f"Reserva confirmada para pagamento {chave_id}")
        _registrar_status_reserva_pix(
            ref_externa,
            "approved",
            payment_id=chave_id,
            paid_at=datetime.now(timezone.utc).isoformat(),
        )
    elif status in ("cancelled", "rejected", "refunded"):
        print(f"Pagamento {chave_id} em estado {status}")

    return jsonify({"recebido": True, "payment_id": chave_id, "status": status}), 200
if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port)
import uuid
from datetime import datetime, timezone

_RESERVAS_PIX_MEM = {}
MP_ACCESS_TOKEN = os.environ.get("MERCADO_PAGO_ACCESS_TOKEN", "")
WEBHOOK_URL = os.environ.get(
    "PIX_WEBHOOK_URL",
    "https://cache-direto-pix.vercel.app/webhook_pix",
)


def _registrar_status_reserva_pix(reserva_id, status, payment_id=None, paid_at=None):
    if not reserva_id:
        return
    atual = _RESERVAS_PIX_MEM.get(reserva_id, {"reserva_id": reserva_id})
    atual["status"] = status
    if payment_id is not None:
        atual["payment_id"] = str(payment_id)
    if paid_at is not None:
        atual["paid_at"] = paid_at
    atual["updated_at"] = datetime.now(timezone.utc).isoformat()
    _RESERVAS_PIX_MEM[reserva_id] = atual


@app.post("/criar_reserva_pix")
def criar_reserva_pix():
    data = request.get_json(silent=True) or {}
    reserva_id = f"res_{uuid.uuid4().hex[:12]}"
    valor_taxa = float(data.get("valor_taxa", 45.0))
    alvo_nome = str(data.get("alvo_nome", "") or "")
    dia_reserva = str(data.get("dia_reserva", "") or "")
    email = str(data.get("pagador_email") or "comprador@cachedireto.app").strip()

    doc = {
        "reserva_id": reserva_id,
        "payment_id": "",
        "status": "pending",
        "alvo_nome": alvo_nome,
        "dia_reserva": dia_reserva,
        "valor_taxa": valor_taxa,
        "qr_code": "",
        "ticket_url": "",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "paid_at": None,
    }

    if MP_ACCESS_TOKEN:
        payload = {
            "transaction_amount": round(valor_taxa, 2),
            "description": f"Reserva CacheDireto - {alvo_nome or 'Banda'} ({dia_reserva})",
            "payment_method_id": "pix",
            "external_reference": reserva_id,
            "notification_url": WEBHOOK_URL,
            "payer": {"email": email},
        }
        req = urllib.request.Request(
            "https://api.mercadopago.com/v1/payments",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {MP_ACCESS_TOKEN}",
                "Content-Type": "application/json",
                "X-Idempotency-Key": reserva_id,
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                mp = json.loads(resp.read().decode("utf-8"))
            tx = (mp.get("point_of_interaction") or {}).get("transaction_data") or {}
            doc["payment_id"] = str(mp.get("id", ""))
            doc["status"] = mp.get("status", "pending")
            doc["qr_code"] = tx.get("qr_code", "")
            doc["ticket_url"] = tx.get("ticket_url", "")
        except urllib.error.HTTPError as exc:
            detalhe = exc.read().decode("utf-8", errors="replace")
            return jsonify({"ok": False, "erro": "mp_error", "detalhe": detalhe}), 502
        except Exception as exc:
            return jsonify({"ok": False, "erro": "mp_network", "detalhe": str(exc)}), 502

    _RESERVAS_PIX_MEM[reserva_id] = doc
    return jsonify({"ok": True, **doc}), 201


@app.get("/status_reserva/<reserva_id>")
def status_reserva(reserva_id):
    doc = _RESERVAS_PIX_MEM.get(reserva_id)
    if not doc:
        return jsonify({"ok": False, "status": "not_found"}), 404
    return jsonify({
        "ok": True,
        "reserva_id": reserva_id,
        "status": doc.get("status", "pending"),
        "paid_at": doc.get("paid_at"),
        "dia_reserva": doc.get("dia_reserva", ""),
        "alvo_nome": doc.get("alvo_nome", ""),
    }), 200
