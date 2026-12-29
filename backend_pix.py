import os, uuid, requests

MP_ACCESS_TOKEN = os.environ.get("MP_ACCESS_TOKEN", "")
WEBHOOK_URL = "https://us-central1-cache-direto.cloudfunctions.net/webhookMercadoPago"

def criar_pix_reserva_3pct(payload: dict) -> dict:
    base = round(max(0.0, float(payload["valor_cache_base"])), 2)
    taxa_app = round(base * 0.03, 2)
    direto_banda = round(base - taxa_app, 2)
    reserva_id = str(payload["reserva_id"])
    idem_key = payload.get("idempotency_key") or f"res-{reserva_id}-{uuid.uuid4().hex[:10]}"

    body = {
        "transaction_amount": taxa_app,
        "description": f"Cachê Direto - Reserva 3% ({payload.get('data_evento', '')})",
        "payment_method_id": "pix",
        "external_reference": reserva_id,
        "notification_url": WEBHOOK_URL,
        "payer": {"email": payload.get("contratante_email") or "contato@cache-direto.web.app"},
    }
    headers = {
        "Authorization": f"Bearer {MP_ACCESS_TOKEN}",
        "X-Idempotency-Key": idem_key,
        "Content-Type": "application/json",
    }
    r = requests.post("https://api.mercadopago.com/v1/payments", json=body, headers=headers, timeout=15)
    r.raise_for_status()
    mp = r.json()
    tx = (mp.get("point_of_interaction") or {}).get("transaction_data") or {}
    return {
        "pagamento_id": mp.get("id"),
        "status": mp.get("status", "pending"),
        "taxa_app": taxa_app,
        "direto_banda": direto_banda,
        "qr_code": tx.get("qr_code", ""),
        "qr_code_base64": tx.get("qr_code_base64", ""),
    }
