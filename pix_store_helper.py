from datetime import datetime, timezone


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()

import json
import os

try:
    import firebase_admin
    from firebase_admin import credentials, firestore
except Exception:
    firebase_admin = None
    credentials = None
    firestore = None


def obter_db_firestore():
    if firestore is None:
        return None
    raw = os.getenv("FIREBASE_SERVICE_ACCOUNT_JSON", "").strip()
    if not raw:
        return None
    if not firebase_admin._apps:
        cred = credentials.Certificate(json.loads(raw))
        firebase_admin.initialize_app(cred)
    return firestore.client()
def registar_aprovacao_pix(db, reserva_id: str, payment_id: str, mem_store: dict) -> dict:
    atual = mem_store.get(reserva_id, {})
    patch = {
        "reserva_id": reserva_id,
        "status": "approved",
        "payment_id": payment_id,
        "paid_at": atual.get("paid_at") or _utc_now_iso(),
        "updated_at": _utc_now_iso(),
    }
    if "dia_reserva" in atual and atual["dia_reserva"]:
        patch["dia_reserva"] = atual["dia_reserva"]

    mem_store[reserva_id] = {**atual, **patch}
    if db is not None:
        db.collection("reservas_pix").document(reserva_id).set(patch, merge=True)
    return mem_store[reserva_id]
