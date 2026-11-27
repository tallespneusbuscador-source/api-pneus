import re
import requests
from concurrent.futures import ThreadPoolExecutor
from flask import Flask, request, jsonify
from flask_cors import CORS

app = Flask(__name__)
CORS(app)  # Permite que o seu site no Netlify consulte este servidor

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
    "Accept": "application/json"
}

def normalizar_medida(raw):
    limpa = raw.upper().replace(",", ".").strip()
    nums = re.findall(r"\d+(?:\.\d+)?", limpa)
    if len(nums) == 3:
        return f"{nums[0]}/{nums[1]}R{nums[2]}", nums
    return limpa, []

def classificar_banda(titulo):
    t = titulo.upper()
    mt = ["MTR", "M/T", "MT ", "MUD", "LAMA", "TRACAO", "TRAÇÃO", "BORRACHUDO", "DR1", "D802", "HDR", "KMAX D", "LDR", "MS2", "XDE"]
    at = ["ATR", "A/T", "AT ", "ALL TERRAIN", "MISTO", "CROSSCONTACT", "SCORPION", "DUELER", "WRANGLER", "BRUTUS", "G686", "HSR"]
    if any(k in t for k in mt):
        return "BORRACHUDO"
    if any(k in t for k in at):
        return "INTERMEDIARIO"
    return "LISO"

def buscar_vtex(dominio, nome_loja, medida_padrao, marca):
    resultados = []
    termo = f"{medida_padrao} {marca}".strip()
    url = f"https://{dominio}/api/catalog_system/pub/products/search/{requests.utils.quote(termo)}?_from=0&_to=24"
    try:
        r = requests.get(url, headers=HEADERS, timeout=12)
        if r.status_code in (200, 206):
            for p in r.json():
                sku = (p.get("items") or [{}])[0]
                seller = (sku.get("sellers") or [{}])[0]
                oferta = seller.get("commertialOffer") or {}
                preco = oferta.get("Price", 0)
                estoque = oferta.get("AvailableQuantity", 0)
                if preco and preco > 150 and estoque > 0:
                    imgs = sku.get("images") or []
                    resultados.append({
                        "loja": nome_loja,
                        "titulo": (p.get("productName") or "").upper(),
                        "preco": float(preco),
                        "foto": imgs[0].get("imageUrl", "") if imgs else "",
                        "link": p.get("link") or f"https://{dominio}"
                    })
    except Exception as e:
        print(f"Erro {nome_loja}: {e}")
    return resultados

def buscar_mercadolivre(medida_padrao, marca):
    resultados = []
    termo = f"pneu {medida_padrao} {marca}".strip()
    url = f"https://api.mercadolibre.com/sites/MLB/search?q={requests.utils.quote(termo)}&limit=35"
    try:
        r = requests.get(url, headers=HEADERS, timeout=12)
        if r.status_code == 200:
            for item in r.json().get("results", []):
                if item.get("price", 0) > 150 and item.get("condition") == "new":
                    loja_oficial = item.get("official_store_name")
                    nome_loja = f"ML • {loja_oficial.upper()}" if loja_oficial else "MERCADO LIVRE"
                    resultados.append({
                        "loja": nome_loja,
                        "titulo": (item.get("title") or "").upper(),
                        "preco": float(item["price"]),
                        "foto": item.get("thumbnail", ""),
                        "link": item.get("permalink", "")
                    })
    except Exception as e:
        print(f"Erro Mercado Livre: {e}")
    return resultados

@app.route("/api/buscar", methods=["GET"])
def api_buscar():
    raw_medida = request.args.get("medida", "205/55R16")
    marca = request.args.get("marca", "").strip().upper()
    banda_filtro = request.args.get("banda", "").strip().upper()

    medida_padrao, nums = normalizar_medida(raw_medida)

    with ThreadPoolExecutor(max_workers=4) as executor:
        f1 = executor.submit(buscar_vtex, "www.pneustore.com.br", "PNEUSTORE", medida_padrao, marca)
        f2 = executor.submit(buscar_vtex, "www.acheipneus.com.br", "ACHEI PNEUS", medida_padrao, marca)
        f3 = executor.submit(buscar_vtex, "www.pneufree.com.br", "PNEUFREE", medida_padrao, marca)
        f4 = executor.submit(buscar_mercadolivre, medida_padrao, marca)
        brutos = f1.result() + f2.result() + f3.result() + f4.result()

    filtrados = []
    vistos = set()

    for item in brutos:
        titulo_norm = item["titulo"].replace(",", ".")
        if len(nums) == 3:
            if not (nums[0] in titulo_norm and nums[1] in titulo_norm and nums[2] in titulo_norm):
                continue
        elif medida_padrao not in titulo_norm:
            continue

        if marca and marca not in titulo_norm:
            continue

        if re.search(r"\b(KIT|JOGO|PAR|2 PNEUS|4 PNEUS|CAMARA|CÂMARA|PROTETOR)\b", titulo_norm):
            continue

        banda = classificar_banda(titulo_norm)
        if banda_filtro and banda != banda_filtro:
            continue

        chave = (item["loja"], item["titulo"], item["preco"])
        if chave not in vistos:
            vistos.add(chave)
            item["banda"] = banda
            item["medida"] = medida_padrao
            filtrados.append(item)

    filtrados.sort(key=lambda x: x["preco"])
    return jsonify({"medida": medida_padrao, "total": len(filtrados), "resultados": filtrados})

@app.route("/", methods=["GET"])
def health():
    return jsonify({"status": "API Buscador de Pneus Online"})

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)