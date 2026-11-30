import io
import json
import os
import re
from urllib.parse import quote, unquote

import numpy as np
import pandas as pd
import requests
import streamlit as st

st.set_page_config(
    page_title="Completador Matriz MeLi — Cascada + Respaldo Web",
    page_icon="📦",
    layout="wide",
)

APP_VERSION = "v192.0-cascada-403"


def get_meli_headers(token: str = "") -> dict:
    headers = {
        "Accept": "application/json",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    }
    if token and token.strip():
        headers["Authorization"] = f"Bearer {token.strip()}"
    return headers


def get_web_headers() -> dict:
    return {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "es-AR,es;q=0.9,en;q=0.8",
    }


def limpiar_precio_moneda(valor_raw) -> float:
    if valor_raw is None or (isinstance(valor_raw, float) and np.isnan(valor_raw)):
        return 0.0
    if isinstance(valor_raw, (int, float)):
        return float(valor_raw)
    val_str = str(valor_raw).strip().replace("$", "").strip()
    if "," in val_str and "." in val_str:
        val_str = val_str.replace(".", "").replace(",", ".")
    elif "." in val_str and "," not in val_str:
        partes = val_str.split(".")
        if len(partes[-1]) == 3:
            val_str = val_str.replace(".", "")
        else:
            val_str = val_str.replace(",", ".")
    elif "," in val_str:
        val_str = val_str.replace(",", ".")
    try:
        return float(val_str)
    except Exception:
        return 0.0


def dataframe_a_excel_bytes(df: pd.DataFrame, sheet_name: str = "Hoja1") -> bytes:
    """Genera bytes .xlsx saneando el nombre de pestaña sin regex roto."""
    output = io.BytesIO()
    raw_name = str(sheet_name or "Hoja1").strip()
    safe_sheet = re.sub(r"[\[\]:*?/\\]", "_", raw_name).strip("'")[:31] or "Hoja1"
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name=safe_sheet)
    return output.getvalue()


def extraer_ids_meli_avanzado(input_raw: str) -> dict:
    raw = unquote(str(input_raw or "").strip())
    res = {
        "tipo": "TEXT",
        "catalog_id": "",
        "item_id": "",
        "alt_item_id": "",
        "ean": "",
        "url_original": raw if raw.startswith("http") else "",
        "raw": raw,
    }
    cat_match = re.search(r"/p/(MLA[A-Z]?\d+)", raw, re.IGNORECASE)
    if cat_match:
        res["catalog_id"] = cat_match.group(1).upper()
        res["tipo"] = "MELI_URL_OR_ID"

    item_match = re.search(r"(?:item_id=|wid=|/up/|/)(MLA-?[A-Z]?\d+)", raw, re.IGNORECASE)
    if item_match:
        res["item_id"] = item_match.group(1).upper().replace("-", "")
        res["tipo"] = "MELI_URL_OR_ID"

    if not res["catalog_id"] and not res["item_id"]:
        direct_mla = re.match(r"^(MLA-?[A-Z]?\d+)$", raw, re.IGNORECASE)
        if direct_mla:
            clean_mla = direct_mla.group(1).upper().replace("-", "")
            res["tipo"] = "MELI_URL_OR_ID"
            res["item_id"] = clean_mla
            if clean_mla.startswith("MLAU"):
                res["catalog_id"] = clean_mla

    if re.fullmatch(r"[\d\s\-\.]+", raw):
        clean_digits = re.sub(r"\D", "", raw)
        if len(clean_digits) >= 8:
            res["tipo"] = "EAN"
            res["ean"] = clean_digits
    return res


def _extraer_precios_y_items_de_html(html: str, origen: str, fallback_id: str = "") -> tuple[str, list[dict]]:
    """Extrae título y precios/ofertas desde JSON-LD, __PRELOADED_STATE__ o precios visibles."""
    titulo = ""
    ofertas: list[dict] = []

    og_title = re.search(r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)["\']', html, re.IGNORECASE)
    if og_title:
        titulo = og_title.group(1).strip()

    # 1. JSON-LD (Product / Offer / AggregateOffer)
    for m in re.finditer(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', html, re.DOTALL | re.IGNORECASE):
        raw_json = m.group(1).strip()
        if not raw_json:
            continue
        try:
            data = json.loads(raw_json)
        except Exception:
            continue
        nodos = data if isinstance(data, list) else [data]
        for nodo in nodos:
            if not isinstance(nodo, dict):
                continue
            if not titulo and nodo.get("name"):
                titulo = str(nodo["name"]).strip()
            offers = nodo.get("offers")
            lista_ofertas = []
            if isinstance(offers, dict):
                if isinstance(offers.get("offers"), list):
                    lista_ofertas.extend(offers["offers"])
                lista_ofertas.append(offers)
            elif isinstance(offers, list):
                lista_ofertas.extend(offers)

            for of in lista_ofertas:
                if not isinstance(of, dict):
                    continue
                precio_raw = of.get("price") or of.get("lowPrice") or of.get("highPrice")
                precio = limpiar_precio_moneda(precio_raw)
                if precio > 0:
                    url_of = str(of.get("url") or "").strip()
                    m_item = re.search(r"(MLA-?\d+)", url_of, re.IGNORECASE)
                    item_id = m_item.group(1).upper().replace("-", "") if m_item else fallback_id
                    ofertas.append({
                        "id": item_id,
                        "title": titulo or fallback_id,
                        "price": precio,
                        "permalink": url_of,
                        "vendedor_name": origen,
                        "origen": origen,
                    })

    # 2. Respaldo regex para precios en estado precargado / HTML si no hubo JSON-LD
    if not ofertas:
        ids_encontrados = [x.upper().replace("-", "") for x in re.findall(r"\bMLA-?\d{6,12}\b", html)]
        precios_encontrados = []
        for m in re.finditer(r'"price"\s*:\s*(\d+(?:\.\d+)?)', html):
            p = limpiar_precio_moneda(m.group(1))
            if 100 <= p <= 100_000_000:
                precios_encontrados.append(p)
        for idx, p in enumerate(precios_encontrados[:10]):
            item_id = ids_encontrados[idx] if idx < len(ids_encontrados) else fallback_id
            ofertas.append({
                "id": item_id,
                "title": titulo or fallback_id,
                "price": p,
                "permalink": "",
                "vendedor_name": origen,
                "origen": origen,
            })

    return titulo, ofertas


@st.cache_data(ttl=900, show_spinner=False)
def extraer_web_fallback_catalogo(catalog_id: str) -> dict:
    """Consulta ficha pública /p/{catalog_id} cuando la API de catálogo da 403 o viene vacía."""
    cat_clean = str(catalog_id or "").strip().upper()
    if not cat_clean:
        return {"titulo": "", "items": [], "status": 0}
    url = f"https://www.mercadolibre.com.ar/p/{cat_clean}"
    try:
        r = requests.get(url, headers=get_web_headers(), timeout=10)
        if r.status_code == 200:
            titulo, items = _extraer_precios_y_items_de_html(r.text, "Web Catálogo", fallback_id=cat_clean)
            for it in items:
                if not it.get("permalink"):
                    it["permalink"] = url
            return {"titulo": titulo, "items": items, "status": 200}
        return {"titulo": "", "items": [], "status": r.status_code}
    except Exception:
        return {"titulo": "", "items": [], "status": 0}


@st.cache_data(ttl=900, show_spinner=False)
def buscar_web_listado_fallback(query_text: str) -> list[dict]:
    """Consulta buscador web público listado.mercadolibre.com.ar cuando Search API devuelve 403."""
    q_limpio = re.sub(r"[^\w\sáéíóúñÁÉÍÓÚÑ-]", " ", str(query_text or "")).strip()
    q_limpio = re.sub(r"\s+", " ", q_limpio)
    if not q_limpio:
        return []
    slug = quote(q_limpio.lower().replace(" ", "-"))
    url = f"https://listado.mercadolibre.com.ar/{slug}"
    try:
        r = requests.get(url, headers=get_web_headers(), timeout=10)
        if r.status_code == 200:
            _, items = _extraer_precios_y_items_de_html(r.text, "Web Listado", fallback_id=q_limpio[:20])
            return items
    except Exception:
        pass
    return []


def buscar_costo_y_titulo_en_lista_gold(clave_busqueda: str, gold_df: pd.DataFrame | None) -> tuple[bool, float, str, str]:
    if gold_df is None or gold_df.empty:
        return False, 0.0, "", ""
    q_clean = re.sub(r"\D", "", str(clave_busqueda or "").strip())
    q_raw = str(clave_busqueda or "").strip().lower()

    for col in gold_df.columns:
        col_str = str(col).lower()
        if any(term in col_str for term in ["ean", "sku", "codigo", "código", "articulo", "artículo", "gtin"]):
            series_clean = (
                gold_df[col]
                .fillna("")
                .astype(str)
                .str.split(".")
                .str[0]
                .str.replace(r"\D", "", regex=True)
            )
            matches = gold_df[series_clean == q_clean] if (q_clean and len(q_clean) >= 6) else pd.DataFrame()
            if matches.empty and q_raw:
                matches = gold_df[gold_df[col].astype(str).str.lower().str.contains(q_raw, na=False, regex=False)]

            if not matches.empty:
                cost_cols = [c for c in gold_df.columns if any(k in str(c).lower() for k in ["costo", "precio", "lista", "valor"])]
                val_col = cost_cols[0] if cost_cols else gold_df.columns[-1]

                desc_cols = [c for c in gold_df.columns if any(k in str(c).lower() for k in ["descrip", "nombre", "titulo", "producto"])]
                desc_val = str(matches.iloc[0][desc_cols[0]]) if desc_cols else ""

                art_cols = [c for c in gold_df.columns if any(k in str(c).lower() for k in ["articul", "modelo", "codigo"])]
                art_val = str(matches.iloc[0][art_cols[0]]) if art_cols and pd.notna(matches.iloc[0][art_cols[0]]) else ""

                costo_parsed = limpiar_precio_moneda(matches.iloc[0][val_col])
                return True, costo_parsed, desc_val, art_val

    return False, 0.0, "", ""


def consultar_ofertas_ean_para_matriz(
    ean: str,
    articulo: str,
    descripcion: str,
    access_token: str = "",
    gold_df: pd.DataFrame | None = None,
    estado_corrida: dict | None = None,
) -> dict:
    """
    Cascada optimizada para completado masivo ante bloqueo 403 en /sites/MLA/search:
    1. /products/search (EAN -> texto limpio) -> catalog_id y buy_box_winner
    2. Respaldo Web Catálogo (/p/{catalog_id}) + Listado Web (listado.mercadolibre.com.ar)
    3. /sites/MLA/search con cortacircuitos (se desactiva tras 3 respuestas HTTP 403 consecutivas)
    4. Respaldo Lista Gold o Sin ofertas/datos
    """
    if estado_corrida is None:
        estado_corrida = {"search_403_consecutivos": 0, "search_bloqueado": False}

    headers_api = get_meli_headers(access_token)
    ean_limpio = re.sub(r"\D", "", str(ean or "").split(".")[0])
    desc_limpia = re.sub(r"\s+", " ", str(descripcion or "")).strip()
    art_limpio = str(articulo or "").strip()

    catalog_id = ""
    titulo_catalogo = ""
    ofertas: list[dict] = []
    hubo_403_search = False

    # 1. VÍA CATÁLOGO API (/products/search -> HTTP 200)
    consultas_cat = []
    if len(ean_limpio) >= 8:
        consultas_cat.append(
            f"https://api.mercadolibre.com/products/search?status=active&site_id=MLA&product_identifier={ean_limpio}"
        )
    if desc_limpia:
        consultas_cat.append(
            f"https://api.mercadolibre.com/products/search?status=active&site_id=MLA&q={quote(desc_limpia)}"
        )

    for url_cat in consultas_cat:
        try:
            r = requests.get(url_cat, headers=headers_api, timeout=8)
            if r.status_code == 200:
                results = r.json().get("results", [])
                if results:
                    prod = results[0]
                    catalog_id = str(prod.get("id") or "").strip()
                    titulo_catalogo = str(prod.get("name") or desc_limpia).strip()
                    winner = prod.get("buy_box_winner")
                    if isinstance(winner, dict) and winner.get("price"):
                        p = limpiar_precio_moneda(winner["price"])
                        if p > 0:
                            item_w = str(winner.get("item_id") or "").strip()
                            link_w = f"https://articulo.mercadolibre.com.ar/{item_w.replace('-', '')}" if item_w else (
                                f"https://www.mercadolibre.com.ar/p/{catalog_id}" if catalog_id else ""
                            )
                            ofertas.append({
                                "price": p,
                                "item_id": item_w or catalog_id,
                                "permalink": link_w,
                                "vendedor_id": str(winner.get("seller_id") or ""),
                                "origen": "Catálogo API",
                            })
                    break
        except Exception:
            pass

    # 2. VÍA RESPALDO WEB (/p/{catalog_id} + listado.mercadolibre.com.ar)
    if not ofertas:
        items_web: list[dict] = []
        if catalog_id:
            res_web_cat = extraer_web_fallback_catalogo(catalog_id)
            if not titulo_catalogo and res_web_cat.get("titulo"):
                titulo_catalogo = res_web_cat["titulo"]
            items_web.extend(res_web_cat.get("items", []))

        if not items_web:
            termino_web = f"{desc_limpia} {art_limpio}".strip() or ean_limpio
            if termino_web:
                items_web.extend(buscar_web_listado_fallback(termino_web))

        for it in items_web:
            p = limpiar_precio_moneda(it.get("price") or it.get("precio"))
            if p > 0:
                ofertas.append({
                    "price": p,
                    "item_id": str(it.get("id") or catalog_id or art_limpio),
                    "permalink": str(it.get("permalink") or (f"https://www.mercadolibre.com.ar/p/{catalog_id}" if catalog_id else "")),
                    "vendedor_id": str(it.get("vendedor_name") or "Web MeLi"),
                    "origen": str(it.get("origen") or "Respaldo Web"),
                })

    # 3. VÍA /sites/MLA/search CON CORTACIRCUITOS
    if not ofertas and not estado_corrida.get("search_bloqueado", False):
        q_search = ean_limpio if len(ean_limpio) >= 8 else desc_limpia
        if q_search:
            try:
                url_s = f"https://api.mercadolibre.com/sites/MLA/search?q={quote(q_search)}&limit=10"
                rs = requests.get(url_s, headers=headers_api, timeout=8)
                if rs.status_code == 200:
                    estado_corrida["search_403_consecutivos"] = 0
                    for it in rs.json().get("results", []):
                        p = limpiar_precio_moneda(it.get("price"))
                        if p > 0:
                            ofertas.append({
                                "price": p,
                                "item_id": str(it.get("id") or ""),
                                "permalink": str(it.get("permalink") or ""),
                                "vendedor_id": str((it.get("seller") or {}).get("id") or ""),
                                "origen": "Search API",
                            })
                elif rs.status_code == 403:
                    hubo_403_search = True
                    estado_corrida["search_403_consecutivos"] = estado_corrida.get("search_403_consecutivos", 0) + 1
                    if estado_corrida["search_403_consecutivos"] >= 3:
                        estado_corrida["search_bloqueado"] = True
            except Exception:
                pass

    # 4. CONSOLIDACIÓN DE OFERTAS
    if ofertas:
        ofertas_ordenadas = sorted([o for o in ofertas if o["price"] > 0], key=lambda x: x["price"])
        precios = [o["price"] for o in ofertas_ordenadas]
        ganador = ofertas_ordenadas[0]
        segundo = ofertas_ordenadas[1]["price"] if len(ofertas_ordenadas) > 1 else None
        return {
            "ok": True,
            "fuente": ganador["origen"],
            "catalog_id": catalog_id,
            "titulo_meli": titulo_catalogo or desc_limpia,
            "pvg_ganador": ganador["price"],
            "pvp_2": segundo,
            "pvp_mediana": float(pd.Series(precios).median()),
            "pvp_max": precios[-1],
            "link": ganador["permalink"],
            "vendedor_ganador": ganador["vendedor_id"],
            "cantidad_ofertas": len(precios),
            "bloqueo_403": hubo_403_search,
        }

    # 5. RESPALDO LISTA GOLD
    found_gold, costo_gold, desc_g, _ = buscar_costo_y_titulo_en_lista_gold(ean_limpio or art_limpio, gold_df)
    if found_gold and costo_gold > 0:
        return {
            "ok": False,
            "fuente": "Respaldo Lista Gold",
            "catalog_id": catalog_id,
            "titulo_meli": titulo_catalogo or desc_g or desc_limpia,
            "pvg_ganador": None,
            "pvp_2": None,
            "pvp_mediana": None,
            "pvp_max": None,
            "link": f"https://www.mercadolibre.com.ar/p/{catalog_id}" if catalog_id else "",
            "vendedor_ganador": "",
            "cantidad_ofertas": 0,
            "costo_gold": float(costo_gold),
            "bloqueo_403": hubo_403_search,
        }

    return {
        "ok": False,
        "fuente": "Sin ofertas/datos",
        "catalog_id": catalog_id,
        "titulo_meli": titulo_catalogo or desc_limpia,
        "pvg_ganador": None,
        "pvp_2": None,
        "pvp_mediana": None,
        "pvp_max": None,
        "link": f"https://www.mercadolibre.com.ar/p/{catalog_id}" if catalog_id else "",
        "vendedor_ganador": "",
        "cantidad_ofertas": 0,
        "bloqueo_403": hubo_403_search,
    }


def completar_matriz_dataframe(df_base: pd.DataFrame, access_token: str = "", gold_df: pd.DataFrame | None = None) -> tuple[pd.DataFrame, dict]:
    df_out = df_base.copy()
    for col_obj in ["PVG GANADOR", "PVP 2", "LINK", "VENDEDOR GANADOR", "FUENTE DATO", "CATALOG_ID"]:
        if col_obj not in df_out.columns:
            df_out[col_obj] = np.nan

    estado_corrida = {"search_403_consecutivos": 0, "search_bloqueado": False}
    resumen = {
        "total": len(df_out),
        "catalogo_api": 0,
        "respaldo_web": 0,
        "search_api": 0,
        "respaldo_lista_gold": 0,
        "sin_ofertas_datos": 0,
        "bloqueos_403_search": 0,
    }

    barra = st.progress(0.0, text="Iniciando completado de matriz...")
    total = max(len(df_out), 1)

    for idx, row in df_out.iterrows():
        ean_val = row.get("ean", "")
        art_val = row.get("Articulo", "")
        desc_val = row.get("Descripcion", "")

        info = consultar_ofertas_ean_para_matriz(
            ean=str(ean_val if pd.notna(ean_val) else ""),
            articulo=str(art_val if pd.notna(art_val) else ""),
            descripcion=str(desc_val if pd.notna(desc_val) else ""),
            access_token=access_token,
            gold_df=gold_df,
            estado_corrida=estado_corrida,
        )

        fuente = info["fuente"]
        df_out.at[idx, "FUENTE DATO"] = fuente
        df_out.at[idx, "CATALOG_ID"] = info.get("catalog_id", "")

        if info.get("pvg_ganador") is not None:
            df_out.at[idx, "PVG GANADOR"] = info["pvg_ganador"]
        if info.get("pvp_2") is not None:
            df_out.at[idx, "PVP 2"] = info["pvp_2"]
        if info.get("link"):
            df_out.at[idx, "LINK"] = info["link"]
        if info.get("vendedor_ganador"):
            df_out.at[idx, "VENDEDOR GANADOR"] = info["vendedor_ganador"]

        if info.get("bloqueo_403"):
            resumen["bloqueos_403_search"] += 1

        if fuente == "Catálogo API":
            resumen["catalogo_api"] += 1
        elif fuente == "Respaldo Web":
            resumen["respaldo_web"] += 1
        elif fuente == "Search API":
            resumen["search_api"] += 1
        elif fuente == "Respaldo Lista Gold":
            resumen["respaldo_lista_gold"] += 1
        else:
            resumen["sin_ofertas_datos"] += 1

        pos = list(df_out.index).index(idx) + 1
        barra.progress(min(pos / total, 1.0), text=f"Procesando {pos}/{len(df_out)}: {art_val} ({fuente})")

    barra.empty()
    return df_out, resumen


# --- INTERFAZ STREAMLIT ---
st.title("📦 Completador de Matriz MeLi — Cascada + Respaldo Web")
st.caption(f"Versión {APP_VERSION} · Prioriza /products/search y Respaldo Web; corta /sites/MLA/search tras 3 bloqueos 403.")

with st.sidebar:
    st.header("Configuración")
    token_input = st.text_input("Access Token MeLi (opcional)", type="password")
    if st.button("🧹 Limpiar caché (@st.cache_data)", use_container_width=True):
        st.cache_data.clear()
        st.success("Caché limpiada.")

    gold_file = st.file_uploader("Lista Gold opcional (.xlsx / .csv)", type=["xlsx", "csv"])
    gold_df = None
    if gold_file is not None:
        gold_df = pd.read_csv(gold_file) if gold_file.name.lower().endswith(".csv") else pd.read_excel(gold_file)

matriz_file = st.file_uploader("Subí tu Matriz de Artículos (.xlsx)", type=["xlsx"])
hoja_final = st.text_input("Nombre de hoja de salida", value="Hoja1")

if matriz_file is not None:
    xls = pd.ExcelFile(matriz_file)
    hoja_origen = st.selectbox("Hoja de origen", xls.sheet_names, index=0)
    df_base = pd.read_excel(matriz_file, sheet_name=hoja_origen)
    st.dataframe(df_base.head(10), use_container_width=True, hide_index=True)

    if st.button("🚀 COMPLETAR MATRIZ DESDE MELI", type="primary", use_container_width=True):
        df_final_c, res = completar_matriz_dataframe(df_base, access_token=token_input, gold_df=gold_df)
        st.session_state["df_final_c"] = df_final_c
        st.session_state["resumen_c"] = res

if "df_final_c" in st.session_state:
    df_final_c = st.session_state["df_final_c"]
    res = st.session_state.get("resumen_c", {})

    st.markdown(
        f"**Catálogo API:** `{res.get('catalogo_api', 0)}` | "
        f"**Respaldo Web:** `{res.get('respaldo_web', 0)}` | "
        f"**Search API:** `{res.get('search_api', 0)}` | "
        f"**Respaldo Lista Gold:** `{res.get('respaldo_lista_gold', 0)}` | "
        f"**Sin ofertas/datos:** `{res.get('sin_ofertas_datos', 0)}` | "
        f"**Bloqueos 403 en Search:** `{res.get('bloqueos_403_search', 0)}`"
    )

    st.dataframe(df_final_c, use_container_width=True, hide_index=True)
    excel_bytes_c = dataframe_a_excel_bytes(df_final_c, sheet_name=hoja_final)
    st.download_button(
        label="⬇️ Descargar Matriz Completada (.xlsx)",
        data=excel_bytes_c,
        file_name="Matriz_Articulos_Completada.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        use_container_width=True,
    )
