import os
import hmac
import hashlib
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

@app.route("/webhook_pix", methods=["GET", "POST"])
def webhook_pix():
    if request.method == "GET":
        return jsonify({"status": "ok", "rota": "webhook_pix"}), 200

    if not validar_assinatura_mp(request):
        print("Webhook rejeitado: assinatura inválida")
        return jsonify({"erro": "assinatura inválida"}), 401

    payload = request.get_json(silent=True) or {}
    print("Webhook validado com sucesso:", payload)
    return jsonify({"recebido": True}), 200

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port)
