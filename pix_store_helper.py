from datetime import datetime, timezone


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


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
