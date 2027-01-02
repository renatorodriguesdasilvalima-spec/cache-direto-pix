from pix_store_helper import obter_db_firestore, registar_aprovacao_pix
import hashlib
import hmac
import json
import os
import uuid
from pathlib import Path
import requests

MP_ACCESS_TOKEN = os.environ.get("MP_ACCESS_TOKEN", "")
MP_WEBHOOK_SECRET = os.environ.get("MP_WEBHOOK_SECRET", "")
RESERVAS_PATH = Path(os.environ.get("RESERVAS_DB_PATH", "reservas_pix.json"))


def _carregar_reservas() -> dict:
    if not RESERVAS_PATH.exists():
        return {}
    try:
        return json.loads(RESERVAS_PATH.read_text(encoding="utf-8") or "{}")
    except ValueError:
        return {}


def _salvar_reservas(dados: dict) -> None:
    RESERVAS_PATH.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")


def validar_assinatura_webhook(x_signature: str, x_request_id: str, data_id: str) -> bool:
    if not MP_WEBHOOK_SECRET:
        return False
    ts = ""
    v1 = ""
    for parte in (x_signature or "").split(","):
        if "=" in parte:
            k, v = parte.strip().split("=", 1)
            if k == "ts":
                ts = v
            elif k == "v1":
                v1 = v
    if not ts or not v1 or not data_id:
        return False
    manifesto = f"id:{data_id};request-id:{x_request_id};ts:{ts};"
    esperado = hmac.new(
        MP_WEBHOOK_SECRET.encode("utf-8"),
        manifesto.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(esperado, v1)


def consultar_pagamento_mp(pagamento_id: str) -> dict:
    headers = {"Authorization": f"Bearer {MP_ACCESS_TOKEN}"}
    r = requests.get(
        f"https://api.mercadopago.com/v1/payments/{pagamento_id}",
        headers=headers,
        timeout=15,
    )
    r.raise_for_status()
    return r.json()


def processar_webhook_mp(headers: dict, body: dict) -> dict:
    data_id = str((body.get("data") or {}).get("id") or body.get("id") or "")
    if not data_id:
        return {"ok": False, "motivo": "sem_data_id"}

    sig = headers.get("x-signature") or headers.get("X-Signature") or ""
    req_id = headers.get("x-request-id") or headers.get("X-Request-Id") or ""
    if MP_WEBHOOK_SECRET and not validar_assinatura_webhook(sig, req_id, data_id):
        return {"ok": False, "motivo": "assinatura_invalida"}

    mp = consultar_pagamento_mp(data_id)
    status_mp = mp.get("status", "pending")
    reserva_id = str(mp.get("external_reference") or "")

    reservas = _carregar_reservas()
    reg = reservas.get(reserva_id) or {
        "reserva_id": reserva_id,
        "pagamento_id": data_id,
        "status": "pending",
    }
    reg["pagamento_id"] = data_id
    reg["status_mp"] = status_mp

    if status_mp == "approved":
if reserva_id:
reg = registar_aprovacao_pix(obter_db_firestore(), reserva_id, data_id, reservas)
else:
            reg["status"] = "approved"
    elif status_mp in ("refunded", "cancelled"):
        reg["status"] = "refunded"
    if reserva_id:
        reservas[reserva_id] = reg
        _salvar_reservas(reservas)

    return {"ok": True, "reserva_id": reserva_id, "status": reg["status"]}


def estornar_reserva_100pct(reserva_id: str, motivo: str = "recusa_banda") -> dict:
    reservas = _carregar_reservas()
    reg = reservas.get(str(reserva_id))
    if not reg or not reg.get("pagamento_id"):
        return {"ok": False, "motivo": "reserva_nao_encontrada"}

    if reg.get("status") == "refunded":
        return {"ok": True, "status": "refunded", "idempotente": True}

    pagamento_id = reg["pagamento_id"]
    idem_key = f"refund-{reserva_id}-{uuid.uuid4().hex[:10]}"
    headers = {
        "Authorization": f"Bearer {MP_ACCESS_TOKEN}",
        "X-Idempotency-Key": idem_key,
        "Content-Type": "application/json",
    }
    r = requests.post(
        f"https://api.mercadopago.com/v1/payments/{pagamento_id}/refunds",
        json={},
        headers=headers,
        timeout=15,
    )
    r.raise_for_status()
    refund = r.json()

    reg["status"] = "refunded"
    reg["motivo_estorno"] = motivo
    reg["refund_id"] = refund.get("id")
    reservas[str(reserva_id)] = reg
    _salvar_reservas(reservas)

    return {"ok": True, "status": "refunded", "refund_id": refund.get("id")}
