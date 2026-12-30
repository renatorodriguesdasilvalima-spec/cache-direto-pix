import os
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
@app.route("/webhook_pix", methods=["GET", "POST"])
def webhook_pix():
    payload = request.get_json(silent=True) or {}
    print("Webhook recebido:", payload)
    # Aqui validamos a assinatura (MP_WEBHOOK_SECRET) e liberamos a reserva
    return jsonify({"recebido": True}), 200

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port)
