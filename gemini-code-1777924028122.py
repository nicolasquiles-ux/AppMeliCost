import difflib
import functools
import inspect
import io
import os
import re
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import unquote

import numpy as np
import pandas as pd
import requests
import streamlit as st
from PIL import Image, ImageOps

APP_VERSION = "v198.4"

st.set_page_config(
    page_title=f"NQ Sales Intelligence Matrix Pro ({APP_VERSION})",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded",
)


# ------------------------------------------------------------------------------
# HELPERS DE COMPATIBILIDAD CON VERSIONES DE STREAMLIT
# ------------------------------------------------------------------------------
def _stretch(fn: Any) -> Dict[str, Any]:
    """Devuelve el kwarg correcto para ancho completo según la versión instalada de Streamlit."""
    try:
        partes = [int(x) for x in re.findall(r"\d+", st.__version__)[:2]]
        version_nueva = (partes[0], partes[1]) >= (1, 50)
    except Exception:
        version_nueva = False
    try:
        params = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        params = {}
    if version_nueva and "width" in params:
        return {"width": "stretch"}
    if "use_container_width" in params:
        return {"use_container_width": True}
    return {}


S_BTN = _stretch(st.button)
S_DF = _stretch(st.dataframe)
S_IMG = _stretch(st.image)
S_LINK = _stretch(st.link_button)
S_DL = _stretch(st.download_button)

# Formatos válidos de columna (sin separador de miles: "%,.2f" no es válido en Streamlit)
FMT_ARS2 = "$%.2f"
FMT_ARS0 = "$%.0f"


def fm(valor: Any, dec: int = 2) -> str:
    """Formatea dinero escapando el '$' (&#36;) para que Streamlit no lo interprete como LaTeX."""
    try:
        return "&#36;" + f"{float(valor):,.{dec}f}"
    except Exception:
        return "&#36;0"


# ------------------------------------------------------------------------------
# ESTÉTICA EJECUTIVA SLATE & ESMERALDA - ALTO CONTRASTE Y DENSIDAD DE DATOS
# ------------------------------------------------------------------------------
st.markdown(
    """
<style>
.main { background-color: #f8fafc; font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif; }

.exec-hero-banner {
    background: linear-gradient(135deg, #0f172a 0%, #1e293b 60%, #0f2922 100%);
    padding: 14px 22px;
    border-radius: 12px;
    margin-bottom: 12px;
    border-bottom: 3px solid #10b981;
    box-shadow: 0 6px 18px -4px rgba(15, 23, 42, 0.25);
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 12px;
    position: relative;
    overflow: hidden;
}
.exec-hero-left { display: flex; align-items: center; gap: 14px; z-index: 1; }
.exec-logo-badge {
    background: linear-gradient(135deg, #10b981 0%, #059669 100%);
    color: #ffffff; width: 42px; height: 42px; border-radius: 10px;
    display: flex; align-items: center; justify-content: center;
    font-weight: 900; font-size: 17px; letter-spacing: -0.5px;
    box-shadow: 0 3px 10px rgba(16, 185, 129, 0.35); flex-shrink: 0;
}
.exec-hero-title {
    font-size: 19px; font-weight: 800; color: #f8fafc; margin: 0;
    letter-spacing: -0.4px; line-height: 1.1;
    display: flex; align-items: center; gap: 8px; flex-wrap: wrap;
}
.exec-hero-title span { color: #34d399; }
.exec-version-tag {
    background: rgba(16, 185, 129, 0.18); color: #6ee7b7;
    border: 1px solid rgba(52, 211, 153, 0.45);
    font-size: 11px; font-weight: 800; padding: 2px 8px; border-radius: 999px;
}
.exec-hero-subtitle { font-size: 11px; color: #94a3b8; margin-top: 3px; font-weight: 400; }
.exec-status-group { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; z-index: 1; }
.exec-status-pill {
    background: rgba(255, 255, 255, 0.06); backdrop-filter: blur(6px);
    border: 1px solid rgba(255, 255, 255, 0.12);
    padding: 6px 12px; border-radius: 10px; min-width: 118px;
}
.exec-pill-lbl { font-size: 9px; font-weight: 700; color: #6ee7b7; text-transform: uppercase; letter-spacing: 0.5px; margin-bottom: 1px; }
.exec-pill-val { font-size: 13px; font-weight: 800; color: #ffffff; display: flex; align-items: center; gap: 5px; }

h1 { font-size: 20px !important; font-weight: 800 !important; color: #0f172a !important; padding-top: 0px !important; margin-bottom: 2px !important; }
h2 { font-size: 17px !important; font-weight: 750 !important; color: #1e293b !important; padding-top: 0px !important; margin-bottom: 2px !important; }
h3 { font-size: 14px !important; font-weight: 700 !important; color: #334155 !important; padding-top: 0px !important; margin-bottom: 2px !important; }
.stCaptionContainer { font-size: 12px !important; color: #64748b !important; margin-bottom: 6px !important; }

button[kind="primary"],
button[data-testid="stBaseButton-primary"],
a[kind="primary"],
a[data-testid="stBaseLinkButton-primary"] {
    background-color: #059669 !important; border: 1px solid #047857 !important;
    color: #ffffff !important; font-weight: 700 !important; border-radius: 10px !important;
    box-shadow: 0 2px 6px rgba(5, 150, 105, 0.25) !important; transition: all 0.2s ease !important;
}
button[kind="primary"] p, button[data-testid="stBaseButton-primary"] p,
button[kind="primary"] span, button[data-testid="stBaseButton-primary"] span,
a[kind="primary"] p, a[data-testid="stBaseLinkButton-primary"] p {
    color: #ffffff !important; font-weight: 700 !important;
}
button[kind="primary"]:hover, button[data-testid="stBaseButton-primary"]:hover,
a[kind="primary"]:hover, a[data-testid="stBaseLinkButton-primary"]:hover {
    background-color: #047857 !important; border-color: #065f46 !important;
    color: #ffffff !important; transform: translateY(-1px);
}

/* Navegación: Streamlit agrega la clase st-key-<key> al contenedor de cada botón */
[class*="st-key-nav_btn_"] button {
    border-radius: 10px !important; padding: 9px 8px !important;
    font-weight: 700 !important; font-size: 12px !important;
    background: #ffffff !important; color: #334155 !important;
    border: 1px solid #cbd5e1 !important;
    box-shadow: 0 1px 4px rgba(15, 23, 42, 0.04) !important;
    transition: all 0.2s ease !important;
}
[class*="st-key-nav_btn_"] button p { color: #334155 !important; }
[class*="st-key-nav_btn_"] button:hover {
    background: #ecfdf5 !important; border-color: #10b981 !important;
}

.kpi-card { background: #ffffff; padding: 12px 16px; border-radius: 10px; border: 1px solid #e2e8f0; box-shadow: 0 2px 6px rgba(0, 0, 0, 0.02); }
.kpi-label { font-size: 11px; font-weight: 700; color: #64748b; text-transform: uppercase; letter-spacing: 0.4px; }
.kpi-value { font-size: 20px; font-weight: 800; color: #0f172a; margin: 2px 0; }

.card-viable { background: #ecfdf5; color: #064e3b; padding: 12px 16px; border-radius: 10px; border: 1px solid #a7f3d0; font-size: 13px; font-weight: 700; }
.card-noviable { background: #fef2f2; color: #991b1b; padding: 12px 16px; border-radius: 10px; border: 1px solid #fecaca; font-size: 13px; font-weight: 700; }
.warning-stock { background: linear-gradient(135deg, #fff7ed 0%, #ffedd5 100%); color: #9a3412; padding: 12px 16px; border-radius: 10px; border-left: 5px solid #ea580c; font-size: 13px; }
.ai-bubble { background: #ecfdf5; color: #064e3b; padding: 14px; border-radius: 10px; border-left: 5px solid #10b981; border: 1px solid #a7f3d0; font-size: 13px; }
.badge-missing { background-color: #fef2f2; color: #991b1b; padding: 8px 12px; border-radius: 8px; font-weight: 700; border: 1px solid #fca5a5; font-size: 12px; }
.mla-focus-box { background: linear-gradient(135deg, #f8fafc 0%, #f1f5f9 100%); border: 1px solid #cbd5e1; border-left: 5px solid #0284c7; padding: 14px 18px; border-radius: 10px; margin-bottom: 12px; }
</style>
""",
    unsafe_allow_html=True,
)


# ------------------------------------------------------------------------------
# SECRETOS, ACCESO Y CONFIGURACIÓN OAUTH
# ------------------------------------------------------------------------------
def _secret(nombre: str, default: str = "") -> str:
    try:
        return str(st.secrets.get(nombre, default))
    except Exception:
        return default


CLIENT_ID = _secret("MELI_CLIENT_ID", "7265495583900621")
CLIENT_SECRET = _secret("MELI_CLIENT_SECRET", "")
REDIRECT_URI = _secret("REDIRECT_URI", "https://melicost.streamlit.app").strip().rstrip("/")
APP_PASSWORD = _secret("APP_PASSWORD", "")

if APP_PASSWORD and not st.session_state.get("auth_ok"):
    st.title("🔒 Acceso restringido")
    pw_in = st.text_input("Contraseña de acceso", type="password", key="pw_gate")
    if pw_in and pw_in == APP_PASSWORD:
        st.session_state["auth_ok"] = True
        st.rerun()
    elif pw_in:
        st.error("Contraseña incorrecta.")
    st.stop()

ALICUOTA_IVA = 0.21
ALICUOTA_IIBB = 0.035

DEFAULTS_STATE: Dict[str, Any] = {
    "access_token": "",
    "refresh_token": "",
    "user_info": {},
    "lista_gold_df": None,
    "matriz_custom_df": None,
    "q_costos": "",
    "search_query_mon": "",
    "q_builder": "",
    "q_mercado_mla": "",
    "active_tab": 0,
    "tarifas_consultadas": False,
    "pvp_incluye_iva": True,
    "login_error": "",
    "code_usado": "",
    "gold_sig": None,
    "matriz_sig": None,
}
for _k, _v in DEFAULTS_STATE.items():
    if _k not in st.session_state:
        st.session_state[_k] = _v

if "tasas_cuotas" not in st.session_state:
    st.session_state["tasas_cuotas"] = {
        "1 Pago / Clásica": {"comision_base": 0.145, "tasa_finan": 0.000},
        "3 Cuotas Sin Interés": {"comision_base": 0.145, "tasa_finan": 0.085},
        "6 Cuotas Sin Interés": {"comision_base": 0.145, "tasa_finan": 0.129},
        "9 Cuotas Sin Interés": {"comision_base": 0.145, "tasa_finan": 0.173},
        "12 Cuotas Sin Interés": {"comision_base": 0.145, "tasa_finan": 0.208},
    }


def tasa_iva_sobre_pvp() -> float:
    if st.session_state.get("pvp_incluye_iva", True):
        return ALICUOTA_IVA / (1.0 + ALICUOTA_IVA)
    return ALICUOTA_IVA


# ------------------------------------------------------------------------------
# CACHÉ QUE NO GUARDA RESULTADOS VACÍOS
# ------------------------------------------------------------------------------
@st.cache_resource
def _cache_store() -> Dict[Any, Tuple[float, Any]]:
    return {}


def ttl_cache(ttl: int, is_ok: Any = None) -> Any:
    def deco(fn: Any) -> Any:
        @functools.wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            store = _cache_store()
            if len(store) > 3000:
                store.clear()
            key = (fn.__name__, args, tuple(sorted(kwargs.items())))
            ahora = time.time()
            hit = store.get(key)
            if hit and ahora - hit[0] < ttl:
                return hit[1]
            res = fn(*args, **kwargs)
            try:
                ok = bool(is_ok(res)) if is_ok else bool(res)
            except Exception:
                ok = False
            if ok:
                store[key] = (ahora, res)
            return res

        return wrapper

    return deco


def limpiar_todas_las_cachés() -> None:
    st.cache_data.clear()
    _cache_store().clear()
    st.session_state.pop("api_bloqueos", None)


def esta_bloqueado(nombre: str) -> bool:
    return bool(st.session_state.get("api_bloqueos", {}).get(nombre))


def marcar_bloqueo(nombre: str, resp: Optional[requests.Response]) -> None:
    if resp is not None and resp.status_code == 403:
        st.session_state.setdefault("api_bloqueos", {})[nombre] = True


# ------------------------------------------------------------------------------
# HTTP + OAUTH
# ------------------------------------------------------------------------------
def get_meli_headers(token: str = "") -> Dict[str, str]:
    headers = {
        "Accept": "application/json",
        "User-Agent": f"NQ-MeLi-Intelligence/{APP_VERSION}",
    }
    if token and token.strip():
        headers["Authorization"] = f"Bearer {token.strip()}"
    return headers


def get_web_headers() -> Dict[str, str]:
    return {
        "User-Agent": f"NQ-MeLi-Intelligence/{APP_VERSION}",
        "Accept": "image/*,*/*;q=0.8",
    }


def _http_get_loop(
    url: str,
    hdrs: Dict[str, str],
    params: Optional[Dict[str, Any]],
    timeout: int,
    max_reintentos: int,
) -> Optional[requests.Response]:
    last_resp: Optional[requests.Response] = None
    for intento in range(max_reintentos + 1):
        try:
            resp = requests.get(url, headers=hdrs, params=params, timeout=timeout)
            last_resp = resp
            if resp.status_code == 200:
                return resp
            if resp.status_code in (429, 500, 502, 503, 504) and intento < max_reintentos:
                time.sleep(0.35 * (intento + 1))
                continue
            return resp
        except Exception:
            if intento < max_reintentos:
                time.sleep(0.35 * (intento + 1))
                continue
    return last_resp


def http_get_con_reintentos(
    url: str,
    headers: Optional[Dict[str, str]] = None,
    params: Optional[Dict[str, Any]] = None,
    timeout: int = 8,
    max_reintentos: int = 2,
) -> Optional[requests.Response]:
    hdrs = dict(headers or get_meli_headers())
    resp = _http_get_loop(url, hdrs, params, timeout, max_reintentos)
    if (
        resp is not None
        and resp.status_code == 401
        and hdrs.get("Authorization")
        and st.session_state.get("refresh_token")
        and CLIENT_SECRET
    ):
        ok, _ = refrescar_access_token_meli(st.session_state["refresh_token"])
        if ok:
            hdrs["Authorization"] = f"Bearer {st.session_state['access_token']}"
            resp = _http_get_loop(url, hdrs, params, timeout, max_reintentos)
    return resp


def obtener_url_login_meli() -> str:
    return (
        "https://auth.mercadolibre.com.ar/authorization?response_type=code"
        f"&client_id={CLIENT_ID}&redirect_uri={REDIRECT_URI}"
    )


def intercambiar_code_por_token(code: str) -> Tuple[bool, Any]:
    url = "https://api.mercadolibre.com/oauth/token"
    payload = {
        "grant_type": "authorization_code",
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
        "code": code,
        "redirect_uri": REDIRECT_URI,
    }
    headers = {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"}
    try:
        res = requests.post(url, data=payload, headers=headers, timeout=10)
        if res.status_code == 200:
            return True, res.json()
        err_data = res.json() if res.content else {}
        return False, err_data.get("message", f"Error HTTP {res.status_code}")
    except Exception as e:
        return False, str(e)


def refrescar_access_token_meli(refresh_tok: str) -> Tuple[bool, str]:
    if not refresh_tok or not CLIENT_SECRET:
        return False, "Falta refresh_token o CLIENT_SECRET."
    url = "https://api.mercadolibre.com/oauth/token"
    payload = {
        "grant_type": "refresh_token",
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
        "refresh_token": refresh_tok.strip(),
    }
    headers = {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"}
    try:
        res = requests.post(url, data=payload, headers=headers, timeout=10)
        if res.status_code == 200:
            data = res.json()
            st.session_state["access_token"] = data.get("access_token", "")
            if data.get("refresh_token"):
                st.session_state["refresh_token"] = data["refresh_token"]
            st.session_state.pop("token_check", None)
            return True, "OK"
        err_data = res.json() if res.content else {}
        return False, err_data.get("message", f"HTTP {res.status_code}")
    except Exception as e:
        return False, str(e)


def obtener_perfil_meli(token: str) -> Dict[str, Any]:
    if not token:
        return {}
    res = http_get_con_reintentos("https://api.mercadolibre.com/users/me", headers=get_meli_headers(token), timeout=6)
    if res is not None and res.status_code == 200:
        return res.json()
    return {}


def validar_estado_token(forzar: bool = False) -> str:
    tok = st.session_state.get("access_token", "")
    if not tok:
        return "sin_token"
    last = st.session_state.get("token_check")
    if not forzar and last and last.get("tok") == tok and time.time() - last.get("ts", 0) < 600:
        return last["estado"]
    res = http_get_con_reintentos(
        "https://api.mercadolibre.com/users/me", headers=get_meli_headers(tok), timeout=6, max_reintentos=0
    )
    if res is not None and res.status_code == 200:
        estado = "ok"
        st.session_state["user_info"] = res.json()
    elif res is not None and res.status_code in (401, 403):
        estado = "vencido"
    else:
        estado = "error"
    st.session_state["token_check"] = {"tok": st.session_state["access_token"], "ts": time.time(), "estado": estado}
    return estado


def sincronizar_tarifas_financiacion_meli(token: str = "") -> None:
    st.session_state["tarifas_consultadas"] = True
    http_get_con_reintentos("https://api.mercadolibre.com/sites/MLA/listing_types", headers=get_meli_headers(token), timeout=6, max_reintentos=0)


def obtener_comisiones_listing_prices(precio: float, category_id: str, token: str = "") -> List[Dict[str, Any]]:
    if not category_id:
        return []
    res = http_get_con_reintentos(
        "https://api.mercadolibre.com/sites/MLA/listing_prices",
        headers=get_meli_headers(token),
        params={"price": float(precio), "category_id": category_id},
        timeout=8,
    )
    if res is None or res.status_code != 200:
        return []
    data = res.json()
    items = data if isinstance(data, list) else [data]
    filas: List[Dict[str, Any]] = []
    for d in items:
        if not isinstance(d, dict):
            continue
        det = d.get("sale_fee_details") or {}
        filas.append(
            {
                "Tipo": d.get("listing_type_name") or d.get("listing_type_id"),
                "ID": d.get("listing_type_id"),
                "Comisión ($)": float(d.get("sale_fee_amount") or 0.0),
                "Comisión (%)": float(det.get("percentage_fee") or 0.0),
                "Cargo fijo ($)": float(det.get("fixed_fee") or 0.0),
                "Financiación (%)": float(det.get("financing_add_on_fee") or 0.0),
            }
        )
    return filas


query_params = st.query_params
code_auth = query_params.get("code", None)

if code_auth and code_auth != st.session_state["code_usado"] and not st.session_state["access_token"]:
    st.session_state["code_usado"] = code_auth
    with st.spinner("Autenticando con Mercado Libre..."):
        exito, token_resp = intercambiar_code_por_token(code_auth)
        if exito:
            st.session_state["access_token"] = token_resp.get("access_token", "")
            st.session_state["refresh_token"] = token_resp.get("refresh_token", "")
            st.session_state["user_info"] = obtener_perfil_meli(st.session_state["access_token"])
            st.session_state["login_error"] = ""
            sincronizar_tarifas_financiacion_meli(st.session_state["access_token"])
        else:
            st.session_state["login_error"] = f"No se pudo completar el login con Mercado Libre: {token_resp}"
        st.query_params.clear()
        st.rerun()

if st.session_state["access_token"] and not st.session_state["tarifas_consultadas"]:
    sincronizar_tarifas_financiacion_meli(st.session_state["access_token"])


# ------------------------------------------------------------------------------
# FUNCIONES DE CATEGORÍAS, COSTOS, MATRIZ LOGÍSTICA Y PARSERS MELI
# ------------------------------------------------------------------------------
@ttl_cache(3600, is_ok=lambda r: isinstance(r, str) and bool(r) and not r.startswith("MLA"))
def obtener_nombre_categoria_meli(category_id: str) -> str:
    if not category_id or not str(category_id).startswith("MLA"):
        return category_id
    res = http_get_con_reintentos(f"https://api.mercadolibre.com/categories/{category_id}", headers=get_meli_headers(), timeout=5)
    if res is not None and res.status_code == 200:
        data = res.json()
        path_from_root = data.get("path_from_root", [])
        nombres = [cat.get("name", "") for cat in path_from_root if cat.get("name")]
        if nombres:
            return " > ".join(nombres)
        return data.get("name", category_id)
    return category_id


@ttl_cache(1800)
def predecir_categorias_meli(titulo_producto: str) -> List[Tuple[str, str]]:
    if not titulo_producto or len(titulo_producto.strip()) < 3:
        return []
    sugerencias: List[Tuple[str, str]] = []
    url_pred = f"https://api.mercadolibre.com/sites/MLA/domain_discovery/search?limit=5&q={requests.utils.quote(titulo_producto.strip())}"
    res = http_get_con_reintentos(url_pred, headers=get_meli_headers(st.session_state.get("access_token", "")), timeout=6)
    if res is not None and res.status_code == 200:
        for entry in res.json():
            cat_id = entry.get("category_id")
            if cat_id and cat_id not in [s[0] for s in sugerencias]:
                ruta = obtener_nombre_categoria_meli(cat_id)
                sugerencias.append((cat_id, ruta))
    return sugerencias


def procesar_archivo_lista_gold(file: Any) -> Optional[pd.DataFrame]:
    try:
        df = pd.read_csv(file) if file.name.endswith(".csv") else pd.read_excel(file)
        if not any("ean" in str(c).lower() for c in df.columns):
            for i in range(min(5, len(df))):
                row_vals = [str(x).lower() for x in df.iloc[i].values]
                if any("ean" in v for v in row_vals):
                    file.seek(0)
                    df = pd.read_csv(file, header=i + 1) if file.name.endswith(".csv") else pd.read_excel(file, header=i + 1)
                    break
        return df
    except Exception as e:
        st.error(f"Error al procesar archivo: {e}")
        return None


def calcular_costo_envio_por_peso_facturable(peso_facturable: float, pvp: float = 208000.0) -> float:
    peso = float(peso_facturable) if pd.notna(peso_facturable) and peso_facturable > 0 else 10.0
    pvp_val = float(pvp) if pd.notna(pvp) and pvp > 0 else 208000.0

    if pvp_val < 33000:
        col_idx = 0
    elif 33000 <= pvp_val < 50000:
        col_idx = 1
    else:
        col_idx = 2

    if peso <= 0.3:
        costos = (8666, 6190, 6790)
    elif peso <= 0.5:
        costos = (9506, 6790, 7290)
    elif peso <= 1.0:
        costos = (10906, 7790, 8290)
    elif peso <= 1.5:
        costos = (11186, 7990, 8590)
    elif peso <= 2.0:
        costos = (11606, 8290, 8790)
    elif peso <= 3.0:
        costos = (12446, 8890, 9590)
    elif peso <= 4.0:
        costos = (13706, 9790, 10890)
    elif peso <= 5.0:
        costos = (15106, 10790, 11890)
    elif peso <= 8.0:
        costos = (16506, 11790, 13090)
    elif peso <= 10.0:
        costos = (17906, 12790, 14190)
    elif peso <= 13.0:
        costos = (19306, 13790, 15190)
    elif peso <= 15.0:
        costos = (20706, 14790, 16290)
    elif peso <= 20.0:
        costos = (24626, 17590, 19390)
    elif peso <= 25.0:
        costos = (29246, 20890, 23390)
    elif peso <= 30.0:
        costos = (40026, 28590, 32090)
    elif peso <= 40.0:
        costos = (45626, 32590, 36990)
    elif peso <= 50.0:
        costos = (48146, 34390, 39090)
    elif peso <= 60.0:
        costos = (53326, 38090, 43590)
    elif peso <= 70.0:
        costos = (55426, 39590, 45490)
    elif peso <= 80.0:
        costos = (64106, 45790, 52690)
    elif peso <= 90.0:
        costos = (78946, 56390, 65190)
    elif peso <= 100.0:
        costos = (90986, 64990, 75090)
    elif peso <= 120.0:
        costos = (99246, 70890, 81990)
    elif peso <= 140.0:
        costos = (111706, 79790, 92290)
    elif peso <= 160.0:
        costos = (124166, 88690, 102690)
    elif peso <= 180.0:
        costos = (136486, 97490, 112990)
    else:
        costos = (148946, 106390, 123290)

    return float(costos[col_idx])


def parsear_valor_cm(val_str: str, default_cm: float = 0.0) -> float:
    if not val_str:
        return default_cm
    s = str(val_str).lower().strip()
    m = re.search(r"(\d+(?:[.,]\d+)?)", s)
    if not m:
        return default_cm
    num = float(m.group(1).replace(",", "."))
    if "mm" in s:
        return num / 10.0
    if re.search(r" m ", s) and "cm" not in s and "mm" not in s:
        return num * 100.0
    return num


def parsear_valor_kg(val_str: str, default_kg: float = 0.0) -> float:
    if not val_str:
        return default_kg
    s = str(val_str).lower().strip()
    m = re.search(r"(\d+(?:[.,]\d+)?)", s)
    if not m:
        return default_kg
    num = float(m.group(1).replace(",", "."))
    if "g" in s and "kg" not in s:
        return num / 1000.0
    return num


def calcular_flete_desde_embalaje(
    alto_str: str, ancho_str: str, prof_str: str, peso_str: str, pvp: float
) -> Tuple[float, float, float, bool]:
    alto_cm = parsear_valor_cm(alto_str, 0.0)
    ancho_cm = parsear_valor_cm(ancho_str, 0.0)
    prof_cm = parsear_valor_cm(prof_str, 0.0)
    peso_real_kg = parsear_valor_kg(peso_str, 0.0)

    peso_vol_kg = round((alto_cm * ancho_cm * prof_cm) / 4000.0, 2) if (alto_cm > 0 and ancho_cm > 0 and prof_cm > 0) else 0.0
    peso_facturable = max(peso_real_kg, peso_vol_kg)

    if peso_facturable <= 0:
        return 0.0, 0.0, 0.0, False

    costo_env = calcular_costo_envio_por_peso_facturable(peso_facturable, pvp)
    return costo_env, peso_facturable, peso_vol_kg, True


def _col_num(df: pd.DataFrame, nombre: str) -> pd.Series:
    if nombre in df.columns:
        return pd.to_numeric(df[nombre], errors="coerce").fillna(0)
    return pd.Series(0.0, index=df.index)


def procesar_matriz_articulos_df(df: pd.DataFrame, pvp_referencia: float = 208000.0) -> pd.DataFrame:
    try:
        df = df.copy()
        df["Ancho_cm"] = _col_num(df, "Ancho caja (mm)") / 10
        df["Alto_cm"] = _col_num(df, "Alto caja (mm)") / 10
        df["Prof_cm"] = _col_num(df, "Prof caja (mm)") / 10
        df["Volumen_cm3"] = df["Ancho_cm"] * df["Alto_cm"] * df["Prof_cm"]
        df["Peso_Volumetrico_Kg"] = (df["Volumen_cm3"] / 4000).round(2)
        peso_emb = _col_num(df, "Peso embalado (Kg)")
        df["Peso_Facturable_Kg"] = np.maximum(peso_emb, df["Peso_Volumetrico_Kg"])
        tabla = {p: calcular_costo_envio_por_peso_facturable(p, pvp_referencia) for p in df["Peso_Facturable_Kg"].unique()}
        df["Costo_Logistico_Estimado"] = df["Peso_Facturable_Kg"].map(tabla)
        return df
    except Exception:
        return df


@st.cache_data(show_spinner=False)
def _procesar_matriz_cached(df: pd.DataFrame) -> pd.DataFrame:
    return procesar_matriz_articulos_df(df, 208000.0)


@st.cache_data(show_spinner=False)
def _leer_excel_local(path: str, mtime: float) -> pd.DataFrame:
    return pd.read_excel(path)


def cargar_matriz_articulos_oficial(pvp_referencia: float = 208000.0) -> Optional[pd.DataFrame]:
    if st.session_state["matriz_custom_df"] is not None:
        return _procesar_matriz_cached(st.session_state["matriz_custom_df"])
    for file_path in ["Matriz Articulos Gemini - COTIZADOR PVP.xlsx", "Matriz Articulos Gemini.xlsx"]:
        if os.path.exists(file_path):
            try:
                df = _leer_excel_local(file_path, os.path.getmtime(file_path))
                return _procesar_matriz_cached(df)
            except Exception:
                pass
    return None


def buscar_datos_en_matriz(
    clave_busqueda: str, pvp_referencia: float = 208000.0
) -> Tuple[bool, float, float, float, float, int, str]:
    matriz_df = cargar_matriz_articulos_oficial(pvp_referencia)
    if matriz_df is None:
        return False, 39090.0, 10.0, 10.0, 39090.0, 1, ""

    q_clean = re.sub(r"\D", "", str(clave_busqueda).strip())
    q_raw = str(clave_busqueda).strip().lower()
    if not q_clean and len(q_raw) < 3:
        return False, 39090.0, 10.0, 10.0, 39090.0, 1, ""

    for col in ["ean", "Articulo"]:
        if col in matriz_df.columns:
            series_clean = (
                matriz_df[col].fillna("").astype(str).str.split(".").str[0].str.replace(r"\D", "", regex=True)
            )
            matches = matriz_df[series_clean == q_clean] if q_clean else pd.DataFrame()
            if matches.empty and q_raw:
                matches = matriz_df[matriz_df[col].astype(str).str.lower().str.contains(q_raw, na=False, regex=False)]

            if not matches.empty:
                row = matches.iloc[0]
                peso_fact_total = float(row.get("Peso_Facturable_Kg", row.get("Peso embalado (Kg)", 10.0)))
                cajas_raw = pd.to_numeric(row.get("Cajas por unidades", row.get("Cantidad Cajas", 1)), errors="coerce")
                cant_cajas = int(cajas_raw) if pd.notna(cajas_raw) and int(cajas_raw) > 0 else 1

                peso_unitario = peso_fact_total / cant_cajas if cant_cajas > 0 else peso_fact_total
                tarifa_unit = calcular_costo_envio_por_peso_facturable(peso_unitario, pvp_referencia)
                costo_env_total = tarifa_unit * cant_cajas

                desc = str(row.get("Descripcion", ""))
                return True, costo_env_total, peso_unitario, peso_fact_total, tarifa_unit, cant_cajas, desc

    return False, 39090.0, 10.0, 10.0, 39090.0, 1, ""


def buscar_datos_en_matriz_completa(clave_busqueda: str) -> Tuple[str, str, str, str]:
    matriz_df = cargar_matriz_articulos_oficial()
    if matriz_df is None:
        return "120 cm", "60 cm", "30 cm", "10.0 kg"

    q_clean = re.sub(r"\D", "", str(clave_busqueda).strip())
    q_raw = str(clave_busqueda).strip().lower()

    for col in ["ean", "Articulo"]:
        if col in matriz_df.columns:
            series_clean = (
                matriz_df[col].fillna("").astype(str).str.split(".").str[0].str.replace(r"\D", "", regex=True)
            )
            matches = matriz_df[series_clean == q_clean] if q_clean else pd.DataFrame()
            if matches.empty and q_raw:
                matches = matriz_df[matriz_df[col].astype(str).str.lower().str.contains(q_raw, na=False, regex=False)]

            if not matches.empty:
                row = matches.iloc[0]
                ancho = f"{row.get('Ancho_cm', 120)} cm"
                alto = f"{row.get('Alto_cm', 60)} cm"
                prof = f"{row.get('Prof_cm', 30)} cm"
                peso = f"{row.get('Peso_Facturable_Kg', 10.0)} kg"
                return ancho, alto, prof, peso

    return "120 cm", "60 cm", "30 cm", "10.0 kg"


def extraer_opciones_ean_lista_gold() -> List[Tuple[str, str]]:
    if st.session_state["lista_gold_df"] is None:
        return []
    df = st.session_state["lista_gold_df"]
    opciones: List[Tuple[str, str]] = []
    ean_col = next((c for c in df.columns if any(k in str(c).lower() for k in ["ean", "gtin", "codigo", "código"])), None)
    desc_col = next((c for c in df.columns if any(k in str(c).lower() for k in ["descrip", "nombre", "titulo", "producto"])), None)
    art_col = next((c for c in df.columns if any(k in str(c).lower() for k in ["articul", "modelo"])), None)

    if not ean_col:
        return []

    for _, row in df.iterrows():
        val_ean = re.sub(r"\D", "", str(row[ean_col]).split(".")[0])
        if len(val_ean) >= 6:
            desc = str(row[desc_col]) if desc_col and pd.notna(row[desc_col]) else ""
            art = str(row[art_col]) if art_col and pd.notna(row[art_col]) else ""
            label = f"{val_ean} — {art} {desc}".strip()
            opciones.append((label, val_ean))
    return opciones


def limpiar_precio_moneda(valor_raw: Any) -> float:
    if pd.isna(valor_raw):
        return 0.0
    val_str = str(valor_raw).strip().replace("$", "").strip()
    if "," in val_str and "." in val_str:
        val_str = val_str.replace(".", "").replace(",", ".")
    elif "." in val_str and "," not in val_str:
        partes = val_str.split(".")
        if len(partes[-1]) == 3:
            val_str = val_str.replace(".", "")
    elif "," in val_str:
        val_str = val_str.replace(",", ".")
    try:
        return float(val_str)
    except Exception:
        return 0.0


def buscar_costo_y_titulo_en_lista_gold(clave_busqueda: str) -> Tuple[bool, float, str, str]:
    if st.session_state["lista_gold_df"] is None or not str(clave_busqueda or "").strip():
        return False, 0.0, "", ""

    df = st.session_state["lista_gold_df"]
    q_clean = re.sub(r"\D", "", str(clave_busqueda).strip())
    q_raw = str(clave_busqueda).strip().lower()

    for col in df.columns:
        col_str = str(col).lower()
        if any(term in col_str for term in ["ean", "sku", "codigo", "código", "articulo", "artículo", "gtin"]):
            series_clean = df[col].fillna("").astype(str).str.split(".").str[0].str.replace(r"\D", "", regex=True)
            matches = df[series_clean == q_clean] if (q_clean and len(q_clean) >= 6) else pd.DataFrame()
            if matches.empty and len(q_raw) >= 3:
                matches = df[df[col].astype(str).str.lower().str.contains(q_raw, na=False, regex=False)]

            if not matches.empty:
                cost_cols = [c for c in df.columns if any(k in str(c).lower() for k in ["costo", "precio", "lista", "valor"])]
                val_col = cost_cols[0] if cost_cols else df.columns[-1]

                desc_cols = [c for c in df.columns if any(k in str(c).lower() for k in ["descrip", "nombre", "titulo", "producto"])]
                desc_val = str(matches.iloc[0][desc_cols[0]]) if desc_cols and pd.notna(matches.iloc[0][desc_cols[0]]) else ""

                art_cols = [c for c in df.columns if any(k in str(c).lower() for k in ["articul", "modelo", "codigo"])]
                art_val = str(matches.iloc[0][art_cols[0]]) if art_cols and pd.notna(matches.iloc[0][art_cols[0]]) else ""

                costo_parsed = limpiar_precio_moneda(matches.iloc[0][val_col])
                return True, costo_parsed, desc_val, art_val

    return False, 0.0, "", ""


def extraer_ids_meli_avanzado(input_raw: str) -> Dict[str, str]:
    raw = unquote(input_raw.strip())
    res = {
        "tipo": "TEXT",
        "catalog_id": "",
        "item_id": "",
        "alt_item_id": "",
        "ean": "",
        "url_original": raw if raw.startswith("http") else "",
        "raw": raw,
        "texto": "",
    }

    if raw.startswith("http"):
        try:
            ruta = re.sub(r"^https?://[^/]+/", "", raw.split("?")[0].split("#")[0])
            slug = ruta.split("/p/")[0].split("/up/")[0]
            slug = re.sub(r"MLA-?[A-Z]?\d+", " ", slug, flags=re.IGNORECASE)
            slug = re.sub(r"[-_/]+", " ", slug).strip()
            res["texto"] = slug if len(slug) >= 4 else ""
        except Exception:
            res["texto"] = ""

    cat_match = re.search(r"/p/(MLA[A-Z]?\d+)", raw, re.IGNORECASE)
    if cat_match:
        res["catalog_id"] = cat_match.group(1).upper()
        res["tipo"] = "MELI_URL_OR_ID"

    item_match = re.search(r"(?:item_id(?:=|:)|wid=|/up/)(MLA-?[A-Z]?\d+)", raw, re.IGNORECASE)
    if not item_match:
        item_match = re.search(r"articulo\.mercadolibre\.com\.ar/(MLA-?\d+)", raw, re.IGNORECASE)
    if not item_match and not res["catalog_id"]:
        item_match = re.search(r"/(MLA-?[A-Z]?\d+)", raw, re.IGNORECASE)
    if item_match:
        clean_it = item_match.group(1).upper().replace("-", "")
        res["item_id"] = clean_it
        res["tipo"] = "MELI_URL_OR_ID"

    if not res["catalog_id"] and not res["item_id"]:
        direct_mla = re.match(r"^(MLA-?[A-Z]?\d+)$", raw, re.IGNORECASE)
        if direct_mla:
            clean_mla = direct_mla.group(1).upper().replace("-", "")
            res["tipo"] = "MELI_URL_OR_ID"
            res["item_id"] = clean_mla
            if clean_mla.startswith("MLAU"):
                res["catalog_id"] = clean_mla

    for key_id in ["item_id", "catalog_id"]:
        val_id = res[key_id]
        if val_id and re.match(r"^MLA[A-Z]\d+$", val_id):
            num_only = re.sub(r"^MLA[A-Z]", "MLA", val_id)
            if not res["alt_item_id"]:
                res["alt_item_id"] = num_only

    if res["tipo"] == "MELI_URL_OR_ID":
        return res

    if re.fullmatch(r"[\d\s\-\.]+", raw):
        clean_digits = re.sub(r"\D", "", raw)
        if len(clean_digits) >= 8:
            res["tipo"] = "EAN"
            res["ean"] = clean_digits
            return res

    return res


def extraer_id_catalogo_o_ean_input(input_raw: str) -> Tuple[str, str]:
    parsed = extraer_ids_meli_avanzado(input_raw)
    if parsed["tipo"] == "MELI_URL_OR_ID":
        if parsed["catalog_id"]:
            return "CATALOG_ID", parsed["catalog_id"]
        return "ITEM_ID", parsed["item_id"]
    if parsed["tipo"] == "EAN":
        return "EAN", parsed["ean"]
    return "TEXT", (parsed.get("texto") or parsed["raw"])


def construir_url_canonica_meli(raw_id: str, permalink_api: str = "", catalog_id: str = "") -> str:
    if permalink_api and str(permalink_api).strip().startswith("http"):
        return str(permalink_api).strip()
    clean_id = str(raw_id or "").strip().upper()
    if clean_id.startswith("MLAU"):
        return f"https://www.mercadolibre.com.ar/p/{clean_id}"
    if clean_id.startswith("MLA"):
        num_part = re.sub(r"\D", "", clean_id)
        if num_part:
            return f"https://articulo.mercadolibre.com.ar/MLA-{num_part}"
    clean_cat = str(catalog_id or "").strip().upper()
    if clean_cat.startswith("MLA"):
        return f"https://www.mercadolibre.com.ar/p/{clean_cat}"
    return ""


@ttl_cache(3600, is_ok=lambda r: isinstance(r, str) and not r.startswith("Vendedor #") and r != "Vendedor Mercado Libre")
def resolver_vendedor_nickname_oficial(seller_id: Any, access_token: str = "") -> str:
    if not seller_id or str(seller_id) in ["N/A", "None", "", "0"]:
        return "Vendedor Mercado Libre"
    res = http_get_con_reintentos(f"https://api.mercadolibre.com/users/{seller_id}", headers=get_meli_headers(access_token), timeout=4)
    if res is not None and res.status_code == 200:
        data = res.json()
        eshop = data.get("eshop", {})
        if isinstance(eshop, dict) and eshop.get("eshop_name"):
            return eshop.get("eshop_name").strip()
        nick = data.get("nickname")
        if nick:
            return nick.strip().replace("_", " ").title()
    return f"Vendedor #{seller_id}"


def construir_tabla_datos_disponibles(
    query_str: str,
    catalog_id: str = "",
    titulo: str = "",
    fuente: str = "",
    diag: Optional[List[str]] = None,
    item_foco: Optional[Dict[str, Any]] = None,
    items: Optional[List[Dict[str, Any]]] = None,
) -> pd.DataFrame:
    filas: List[Dict[str, Any]] = []

    if item_foco and isinstance(item_foco, dict):
        filas.append({
            "Origen": "API /items (foco)",
            "ID / Código": item_foco.get("id") or "-",
            "Título / Dato": item_foco.get("title") or titulo or "-",
            "Precio ($)": item_foco.get("price") if item_foco.get("price") else None,
            "Stock / Extra": f"Stock: {item_foco.get('stock', 0)} | Vendidos: {item_foco.get('sold_quantity', 0)}",
            "Enlace": item_foco.get("permalink") or "",
        })

    for it in (items or []):
        filas.append({
            "Origen": fuente or "API / Web MeLi",
            "ID / Código": it.get("id") or catalog_id or "-",
            "Título / Dato": it.get("title") or titulo or "-",
            "Precio ($)": it.get("price") if it.get("price") else None,
            "Stock / Extra": f"Vendedor: {it.get('vendedor_name', 's/d')} | Stock: {it.get('stock', 0)}",
            "Enlace": it.get("permalink") or "",
        })

    if not filas and (catalog_id or titulo or query_str.strip()):
        url_ref = (
            f"https://www.mercadolibre.com.ar/p/{catalog_id}"
            if catalog_id
            else f"https://listado.mercadolibre.com.ar/{re.sub(r'[^a-zA-Z0-9]+', '-', (titulo or query_str).strip().lower()).strip('-')}"
        )
        filas.append({
            "Origen": fuente or "Metadatos detectados",
            "ID / Código": catalog_id or query_str.strip(),
            "Título / Dato": titulo or f"Consulta: {query_str.strip()}",
            "Precio ($)": None,
            "Stock / Extra": "Sin precio estructurado devuelto",
            "Enlace": url_ref,
        })

    for d in (diag or []):
        filas.append({
            "Origen": "Diagnóstico consulta",
            "ID / Código": catalog_id or "-",
            "Título / Dato": d,
            "Precio ($)": None,
            "Stock / Extra": "Respuesta parcial o bloqueada",
            "Enlace": "",
        })

    if not filas:
        filas.append({
            "Origen": "Sin respuesta",
            "ID / Código": query_str.strip() or "-",
            "Título / Dato": "No se recibieron datos de API ni web",
            "Precio ($)": None,
            "Stock / Extra": "Revisar token o consulta",
            "Enlace": "",
        })

    return pd.DataFrame(filas)
# ------------------------------------------------------------------------------
# COTIZADOR MASIVO DE MATRIZ (.XLSX) & COMPARADOR POR IMAGEN SIMILAR
# ------------------------------------------------------------------------------
def normalizar_ean_matriz(valor_ean: Any) -> str:
    if pd.isna(valor_ean):
        return ""
    s = str(valor_ean).strip()
    if s.endswith(".0"):
        s = s[:-2]
    digits = re.sub(r"\D", "", s)
    return digits if len(digits) >= 8 else ""


def mapear_tipo_envio_meli(logistic_type: Any, free_shipping: Any) -> str:
    lt = str(logistic_type or "").strip().lower()
    if lt == "fulfillment":
        return "FULL"
    if lt == "xd_drop_off":
        return "AGENCIA"
    if lt == "cross_docking":
        return "COLECTA"
    if lt in ("drop_off", "self_service", "custom"):
        return "ME2"
    if lt:
        return lt.upper()
    return "ME2" if bool(free_shipping) else ""


def calcular_peso_facturable_fila_matriz(row: pd.Series) -> float:
    for col_p in ["Peso_Facturable_Kg", "Peso embalado (Kg)", "Peso_Volumetrico_Kg"]:
        if col_p in row.index and pd.notna(row[col_p]):
            val_p = limpiar_precio_moneda(row[col_p])
            if val_p > 0:
                return val_p
    ancho_mm = limpiar_precio_moneda(row.get("Ancho caja (mm)", 0))
    alto_mm = limpiar_precio_moneda(row.get("Alto caja (mm)", 0))
    prof_mm = limpiar_precio_moneda(row.get("Prof caja (mm)", 0))
    if ancho_mm > 0 and alto_mm > 0 and prof_mm > 0:
        vol_kg = ((ancho_mm / 10.0) * (alto_mm / 10.0) * (prof_mm / 10.0)) / 4000.0
        if vol_kg > 0:
            return round(vol_kg, 2)
    return 10.0


def _normalizar_oferta_dict(
    item_id: str,
    price_raw: Any,
    seller_id: Any = "",
    permalink: str = "",
    logistic_type: str = "",
    free_shipping: bool = False,
    installments_qty: Any = None,
    catalog_id: str = "",
    title: str = "",
    stock: int = 0,
    sold_quantity: int = 0,
    category_id: str = "MLA4765",
    thumbnail: str = "",
    seller_name: str = "",
) -> Optional[Dict[str, Any]]:
    try:
        price_val = float(price_raw)
    except Exception:
        return None
    if price_val <= 0:
        return None
    qty_num: Optional[int] = None
    if installments_qty is not None and installments_qty != "":
        try:
            qty_num = int(float(installments_qty))
        except Exception:
            qty_num = None
    return {
        "item_id": str(item_id or ""),
        "id": str(item_id or ""),
        "title": str(title or ""),
        "price": price_val,
        "seller_id": str(seller_id or ""),
        "vendedor_name": str(seller_name or ""),
        "permalink": construir_url_canonica_meli(str(item_id or ""), str(permalink or ""), str(catalog_id or "")),
        "logistic_type": str(logistic_type or ""),
        "free_shipping": bool(free_shipping),
        "installments_qty": qty_num,
        "catalog_id": str(catalog_id or ""),
        "stock": int(stock or 0),
        "sold_quantity": int(sold_quantity or 0),
        "category_id": str(category_id or "MLA4765"),
        "thumbnail": str(thumbnail or ""),
    }


def _consultar_items_batch_para_ofertas(item_ids: List[str], headers: Dict[str, str], catalog_id: str = "") -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    limpios = [str(x).strip() for x in item_ids if str(x).strip()]
    for i in range(0, min(len(limpios), 40), 20):
        chunk = limpios[i : i + 20]
        res = http_get_con_reintentos(
            "https://api.mercadolibre.com/items", headers=headers, params={"ids": ",".join(chunk)}, timeout=8
        )
        if res is None or res.status_code != 200:
            continue
        for entry in res.json():
            if not isinstance(entry, dict) or entry.get("code") != 200:
                continue
            b = entry.get("body") or {}
            ship = b.get("shipping") or {}
            stk = int(b.get("available_quantity", 0) or 0)
            vars_l = b.get("variations") or []
            if isinstance(vars_l, list) and vars_l:
                stk_v = sum(int(v.get("available_quantity", 0) or 0) for v in vars_l if isinstance(v, dict))
                if stk_v > 0:
                    stk = stk_v
            pics = b.get("pictures") or []
            thumb = ""
            if isinstance(pics, list) and pics and isinstance(pics[0], dict):
                thumb = pics[0].get("secure_url") or pics[0].get("url") or ""
            norm = _normalizar_oferta_dict(
                item_id=b.get("id", ""),
                price_raw=b.get("price"),
                seller_id=b.get("seller_id"),
                permalink=b.get("permalink", ""),
                logistic_type=ship.get("logistic_type", ""),
                free_shipping=bool(ship.get("free_shipping", False)),
                installments_qty=None,
                catalog_id=catalog_id or b.get("catalog_product_id", ""),
                title=b.get("title", ""),
                stock=stk,
                sold_quantity=int(b.get("sold_quantity", 0) or 0),
                category_id=b.get("category_id", "MLA4765"),
                thumbnail=thumb,
            )
            if norm:
                out.append(norm)
    return out


def _consultar_ofertas_catalogo_id(cat_id: str, headers: Dict[str, str]) -> Tuple[List[Dict[str, Any]], str, Optional[Dict[str, Any]]]:
    ofertas: List[Dict[str, Any]] = []
    buybox_norm: Optional[Dict[str, Any]] = None
    estado = "SIN_OFERTAS"
    ids_batch: List[str] = []
    meta_cat: Dict[str, Dict[str, Any]] = {}

    res_p = http_get_con_reintentos(f"https://api.mercadolibre.com/products/{cat_id}", headers=headers, timeout=8)
    if res_p is not None and res_p.status_code == 200:
        pdata = res_p.json() or {}
        bb = pdata.get("buy_box_winner")
        if isinstance(bb, dict) and bb.get("price"):
            bb_ship = bb.get("shipping") or {}
            bb_inst = bb.get("installments") or {}
            buybox_norm = _normalizar_oferta_dict(
                item_id=bb.get("item_id") or cat_id,
                price_raw=bb.get("price"),
                seller_id=bb.get("seller_id"),
                permalink=bb.get("permalink", ""),
                logistic_type=bb_ship.get("logistic_type", ""),
                free_shipping=bool(bb_ship.get("free_shipping", False)),
                installments_qty=bb_inst.get("quantity") if isinstance(bb_inst, dict) else None,
                catalog_id=cat_id,
                title=pdata.get("name", ""),
                category_id=pdata.get("category_id", "MLA4765"),
            )
            if buybox_norm:
                ofertas.append(buybox_norm)
                if bb.get("item_id"):
                    ids_batch.append(str(bb.get("item_id")))

    if not esta_bloqueado("products_items"):
        res_pi = http_get_con_reintentos(
            f"https://api.mercadolibre.com/products/{cat_id}/items", headers=headers, params={"limit": 20}, timeout=8
        )
        marcar_bloqueo("products_items", res_pi)
        if res_pi is not None and res_pi.status_code == 200:
            for it in (res_pi.json() or {}).get("results", []) or []:
                iid = it.get("item_id") or it.get("id")
                if not iid:
                    continue
                iid_s = str(iid)
                if iid_s not in ids_batch:
                    ids_batch.append(iid_s)
                iship = it.get("shipping") or {}
                iinst = it.get("installments") or {}
                meta_cat[iid_s] = {
                    "price": it.get("price"),
                    "seller_id": it.get("seller_id"),
                    "permalink": it.get("permalink", ""),
                    "logistic_type": iship.get("logistic_type", ""),
                    "free_shipping": bool(iship.get("free_shipping", False)),
                    "installments_qty": iinst.get("quantity") if isinstance(iinst, dict) else None,
                }
        elif res_pi is not None and res_pi.status_code in (401, 403):
            estado = f"BLOQUEO_{res_pi.status_code}_CAT_ITEMS"

    if ids_batch:
        detalles = _consultar_items_batch_para_ofertas(ids_batch, headers, catalog_id=cat_id)
        por_id = {d["item_id"]: d for d in detalles}
        for iid_s in ids_batch:
            m = meta_cat.get(iid_s, {})
            d = por_id.get(iid_s, {})
            norm = _normalizar_oferta_dict(
                item_id=iid_s,
                price_raw=d.get("price") or m.get("price"),
                seller_id=d.get("seller_id") or m.get("seller_id"),
                permalink=d.get("permalink") or m.get("permalink", ""),
                logistic_type=d.get("logistic_type") or m.get("logistic_type", ""),
                free_shipping=bool(d.get("free_shipping") or m.get("free_shipping", False)),
                installments_qty=m.get("installments_qty"),
                catalog_id=cat_id,
                title=d.get("title") or (buybox_norm.get("title") if buybox_norm else ""),
                stock=d.get("stock", 0),
                sold_quantity=d.get("sold_quantity", 0),
                category_id=d.get("category_id", "MLA4765"),
                thumbnail=d.get("thumbnail", ""),
            )
            if norm and all(x["item_id"] != iid_s for x in ofertas):
                ofertas.append(norm)

    if ofertas:
        ofertas.sort(key=lambda x: x["price"])
        if buybox_norm and buybox_norm.get("item_id"):
            for o in ofertas:
                if o["item_id"] == buybox_norm["item_id"]:
                    buybox_norm = o
                    break
        return ofertas, "OK_CATALOGO", buybox_norm
    return [], estado, buybox_norm


@ttl_cache(900, is_ok=lambda r: bool(r[0]) or bool(r[2]))
def consultar_ofertas_ean_para_matriz(
    ean: str, descripcion: str, headers: Dict[str, str]
) -> Tuple[List[Dict[str, Any]], str, Optional[Dict[str, Any]]]:
    ean_limpio = normalizar_ean_matriz(ean)
    desc_limpia = str(descripcion or "").strip()
    ultimo_bloqueo = ""

    if ean_limpio:
        res_ean = http_get_con_reintentos(
            "https://api.mercadolibre.com/products/search",
            headers=headers,
            params={"status": "active", "site_id": "MLA", "product_identifier": ean_limpio},
            timeout=8,
        )
        if res_ean is not None and res_ean.status_code == 200:
            for prod in (res_ean.json() or {}).get("results", []) or []:
                cid = prod.get("id")
                if cid:
                    ofs, est, bb = _consultar_ofertas_catalogo_id(str(cid), headers)
                    if ofs or bb:
                        return ofs, est, bb
        elif res_ean is not None and res_ean.status_code in (401, 403):
            ultimo_bloqueo = f"BLOQUEO_{res_ean.status_code}_PROD_EAN"

    if desc_limpia:
        res_pq = http_get_con_reintentos(
            "https://api.mercadolibre.com/products/search",
            headers=headers,
            params={"status": "active", "site_id": "MLA", "q": desc_limpia[:80], "limit": 3},
            timeout=8,
        )
        if res_pq is not None and res_pq.status_code == 200:
            for prod in (res_pq.json() or {}).get("results", []) or []:
                cid = prod.get("id")
                if cid:
                    ofs, est, bb = _consultar_ofertas_catalogo_id(str(cid), headers)
                    if ofs or bb:
                        return ofs, est, bb
        elif res_pq is not None and res_pq.status_code in (401, 403):
            ultimo_bloqueo = f"BLOQUEO_{res_pq.status_code}_PROD_Q"

    termino_search = ean_limpio or desc_limpia
    if termino_search and not esta_bloqueado("sites_search"):
        res_s = http_get_con_reintentos(
            "https://api.mercadolibre.com/sites/MLA/search",
            headers=headers,
            params={"q": termino_search[:100], "limit": 15},
            timeout=8,
        )
        marcar_bloqueo("sites_search", res_s)
        if res_s is not None and res_s.status_code == 200:
            ofertas_s: List[Dict[str, Any]] = []
            for r in (res_s.json() or {}).get("results", []) or []:
                ship = r.get("shipping") or {}
                inst = r.get("installments") or {}
                seller_o = r.get("seller") or {}
                norm = _normalizar_oferta_dict(
                    item_id=r.get("id", ""),
                    price_raw=r.get("price"),
                    seller_id=seller_o.get("id") if isinstance(seller_o, dict) else r.get("seller_id", ""),
                    permalink=r.get("permalink", ""),
                    logistic_type=ship.get("logistic_type", ""),
                    free_shipping=bool(ship.get("free_shipping", False)),
                    installments_qty=inst.get("quantity") if isinstance(inst, dict) else None,
                    catalog_id=r.get("catalog_product_id", ""),
                    title=r.get("title", ""),
                    stock=int(r.get("available_quantity", 0) or 0),
                    sold_quantity=int(r.get("sold_quantity", 0) or 0),
                    category_id=r.get("category_id", "MLA4765"),
                    thumbnail=r.get("thumbnail", ""),
                )
                if norm:
                    ofertas_s.append(norm)
            if ofertas_s:
                ofertas_s.sort(key=lambda x: x["price"])
                return ofertas_s, "OK_SEARCH", None
        elif res_s is not None and res_s.status_code in (401, 403):
            ultimo_bloqueo = f"BLOQUEO_{res_s.status_code}_SEARCH"

    return [], (ultimo_bloqueo or "SIN_OFERTAS"), None


def calcular_pvp_en_cuotas(pvp_base: float, cuotas: int, ofertas: Optional[List[Dict[str, Any]]] = None) -> float:
    base = float(pvp_base)
    if base <= 0:
        return 0.0
    if ofertas:
        for o in ofertas:
            if o.get("installments_qty") == cuotas and float(o.get("price") or 0) > 0:
                return round(float(o["price"]), 2)
    mapa_key = {
        3: "3 Cuotas Sin Interés",
        6: "6 Cuotas Sin Interés",
        9: "9 Cuotas Sin Interés",
        12: "12 Cuotas Sin Interés",
    }
    tasas = st.session_state.get("tasas_cuotas", {})
    info = tasas.get(mapa_key.get(cuotas, ""), {})
    tasa_f = float(info.get("tasa_finan") or 0.0)
    if tasa_f > 0:
        info_1p = tasas.get("1 Pago / Clásica", {})
        com_1p = float(info_1p.get("comision_base") or 0.145)
        com_c = float(info.get("comision_base") or com_1p) + tasa_f
        denom = 1.0 - com_c
        if denom > 0.1:
            return round(base * ((1.0 - com_1p) / denom), 2)
    recargos_def = {3: 1.09, 6: 1.15, 9: 1.21, 12: 1.27}
    return round(base * recargos_def.get(cuotas, 1.0), 2)


def dataframe_a_excel_bytes(df: pd.DataFrame, sheet_name: str = "Matriz_Completada") -> bytes:
    buf = io.BytesIO()
    hoja_segura = re.sub(r"[\[\]:*?/\\]", "_", str(sheet_name or "Hoja1"))[:31] or "Hoja1"
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name=hoja_segura)
    buf.seek(0)
    return buf.getvalue()


def _histograma_color_hsv(img_bytes: bytes) -> Optional[np.ndarray]:
    try:
        with Image.open(io.BytesIO(img_bytes)) as im:
            rgb = ImageOps.exif_transpose(im).convert("RGB").resize((96, 96))
            hsv = np.asarray(rgb.convert("HSV"), dtype=np.float32)
        h_bins = np.histogram(hsv[:, :, 0], bins=16, range=(0, 256))[0]
        s_bins = np.histogram(hsv[:, :, 1], bins=8, range=(0, 256))[0]
        v_bins = np.histogram(hsv[:, :, 2], bins=8, range=(0, 256))[0]
        vec = np.concatenate([h_bins, s_bins, v_bins]).astype(np.float32)
        norm = float(np.linalg.norm(vec))
        return vec / norm if norm > 0 else None
    except Exception:
        return None


def _similitud_hist_color(vec_a: Optional[np.ndarray], vec_b: Optional[np.ndarray]) -> Optional[float]:
    if vec_a is None or vec_b is None or vec_a.shape != vec_b.shape:
        return None
    sim = float(np.minimum(vec_a, vec_b).sum())
    return round(max(0.0, min(100.0, sim * 100.0)), 1)


def _similitud_titulo(consulta: str, titulo: str) -> float:
    a = re.sub(r"[^a-z0-9áéíóúñü ]+", " ", (consulta or "").lower()).split()
    b = re.sub(r"[^a-z0-9áéíóúñü ]+", " ", (titulo or "").lower()).split()
    if not a or not b:
        return 0.0
    set_a, set_b = set(a), set(b)
    jaccard = len(set_a & set_b) / max(len(set_a | set_b), 1)
    seq = difflib.SequenceMatcher(None, " ".join(a), " ".join(b)).ratio()
    return round(((0.6 * jaccard) + (0.4 * seq)) * 100.0, 1)


@ttl_cache(600, is_ok=lambda r: bool(r[0]))
def _buscar_candidatos_meli_para_imagen(
    consulta: str, access_token: str
) -> Tuple[List[Dict[str, Any]], str, int, str]:
    headers = get_meli_headers(access_token)
    q = (consulta or "").strip()
    if not q:
        return [], "", 0, "Consulta vacía"

    if not esta_bloqueado("sites_search"):
        res_s = http_get_con_reintentos(
            "https://api.mercadolibre.com/sites/MLA/search",
            headers=headers,
            params={"q": q[:100], "limit": 20},
            timeout=8,
        )
        marcar_bloqueo("sites_search", res_s)
        if res_s is not None and res_s.status_code == 200:
            items: List[Dict[str, Any]] = []
            for r in (res_s.json() or {}).get("results", []) or []:
                seller_o = r.get("seller") or {}
                items.append(
                    {
                        "id": r.get("id", ""),
                        "title": r.get("title", ""),
                        "price": float(r.get("price") or 0.0),
                        "available_quantity": int(r.get("available_quantity") or 0),
                        "sold_quantity": int(r.get("sold_quantity") or 0),
                        "permalink": construir_url_canonica_meli(r.get("id", ""), r.get("permalink", ""), r.get("catalog_product_id", "")),
                        "thumbnail": r.get("thumbnail", ""),
                        "seller_name": seller_o.get("nickname") if isinstance(seller_o, dict) else "",
                        "seller_id": seller_o.get("id") if isinstance(seller_o, dict) else r.get("seller_id", ""),
                    }
                )
            return items, "/sites/MLA/search", 200, ""
        code_s = res_s.status_code if res_s is not None else 0
        err_s = (res_s.text or "")[:200] if res_s is not None else "Sin respuesta de red"
    else:
        code_s, err_s = 403, "Endpoint marcado como bloqueado (403) en esta sesión"

    res_p = http_get_con_reintentos(
        "https://api.mercadolibre.com/products/search",
        headers=headers,
        params={"status": "active", "site_id": "MLA", "q": q[:80], "limit": 10},
        timeout=8,
    )
    if res_p is not None and res_p.status_code == 200:
        items_p: List[Dict[str, Any]] = []
        for prod in (res_p.json() or {}).get("results", []) or []:
            cid = prod.get("id", "")
            bb = prod.get("buy_box_winner") or {}
            pics = prod.get("pictures") or []
            thumb = pics[0].get("secure_url") or pics[0].get("url") if pics and isinstance(pics[0], dict) else ""
            item_id = bb.get("item_id") or cid
            items_p.append(
                {
                    "id": item_id,
                    "title": prod.get("name", ""),
                    "price": float(bb.get("price") or 0.0),
                    "available_quantity": 0,
                    "sold_quantity": 0,
                    "permalink": construir_url_canonica_meli(item_id, "", cid),
                    "thumbnail": thumb,
                    "seller_name": "",
                    "seller_id": bb.get("seller_id", ""),
                }
            )
        if items_p:
            return items_p, "/products/search", 200, ""

    return [], "/sites/MLA/search", code_s, err_s


def buscar_publicaciones_similares_por_imagen(
    consulta_base: str,
    img_bytes: Optional[bytes],
    access_token: str = "",
    candidatos_externos: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    diag: Dict[str, Any] = {"endpoint_usado": "", "status_code": 0, "error": ""}
    if candidatos_externos is not None:
        candidatos = candidatos_externos
        diag["endpoint_usado"] = "Planilla cargada por el usuario"
        diag["status_code"] = 200
    else:
        candidatos, ep, code, err = _buscar_candidatos_meli_para_imagen(consulta_base, access_token)
        diag["endpoint_usado"] = ep
        diag["status_code"] = code
        diag["error"] = err

    vec_ref = _histograma_color_hsv(img_bytes) if img_bytes else None
    filas: List[Dict[str, Any]] = []

    for c in candidatos[:20]:
        titulo = str(c.get("title") or "")
        sim_txt = _similitud_titulo(consulta_base, titulo)
        thumb_url = str(c.get("thumbnail") or "")
        sim_img: Optional[float] = None

        if vec_ref is not None and thumb_url.startswith("http"):
            r_img = http_get_con_reintentos(thumb_url, headers=get_web_headers(), timeout=5, max_reintentos=1)
            if r_img is not None and r_img.status_code == 200 and r_img.content:
                sim_img = _similitud_hist_color(vec_ref, _histograma_color_hsv(r_img.content))

        if sim_img is not None:
            puntaje = round((0.65 * sim_img) + (0.35 * sim_txt), 1)
        else:
            puntaje = sim_txt

        vendedor = str(c.get("seller_name") or "").strip()
        if not vendedor and c.get("seller_id"):
            vendedor = resolver_vendedor_nickname_oficial(c.get("seller_id"), access_token)

        item_id = str(c.get("id") or "")
        link = str(c.get("permalink") or "").strip() or construir_url_canonica_meli(item_id, "")

        filas.append(
            {
                "Puntaje (%)": puntaje,
                "Similitud Imagen (%)": sim_img if sim_img is not None else np.nan,
                "Similitud Título (%)": sim_txt,
                "Miniatura": thumb_url if thumb_url.startswith("http") else None,
                "ID": item_id,
                "Título": titulo,
                "Precio ($)": float(c.get("price") or 0.0),
                "Stock Disp.": int(c.get("available_quantity") or 0),
                "Ventas Acum.": int(c.get("sold_quantity") or 0),
                "Vendedor": vendedor or "s/d",
                "Link": link,
            }
        )

    filas.sort(key=lambda x: x["Puntaje (%)"], reverse=True)
    return filas, diag


@ttl_cache(900, is_ok=lambda r: bool(r[2]))
def buscar_competencia_web_fallback(
    catalog_id: str = "", texto_busqueda: str = "", url_original: str = ""
) -> Tuple[List[Dict[str, Any]], str, List[str]]:
    logs: List[str] = []
    candidatos_urls: List[str] = []
    if url_original and url_original.startswith("http"):
        candidatos_urls.append(url_original)
    if catalog_id:
        candidatos_urls.append(f"https://www.mercadolibre.com.ar/p/{catalog_id}")
    if texto_busqueda and len(texto_busqueda.strip()) >= 3:
        slug = re.sub(r"[^a-zA-Z0-9]+", "-", texto_busqueda.strip().lower()).strip("-")
        if slug:
            candidatos_urls.append(f"https://listado.mercadolibre.com.ar/{slug}")

    for u in candidatos_urls[:2]:
        resp = http_get_con_reintentos(u, headers=get_web_headers(), timeout=7, max_reintentos=1)
        code = resp.status_code if resp is not None else 0
        logs.append(f"Web {u[:65]} -> HTTP {code}")
        if resp is None or resp.status_code != 200 or not resp.text:
            continue
        html = resp.text
        matches = re.findall(r'https?://(?:articulo|www)\.mercadolibre\.com\.ar/(?:MLA-?\d+|p/MLA[A-Z]?\d+)[^\s"\'<>]*', html)
        urls_limpias: List[str] = []
        for m_url in matches:
            u_clean = m_url.split("#")[0].split("?")[0]
            if u_clean not in urls_limpias:
                urls_limpias.append(u_clean)
            if len(urls_limpias) >= 8:
                break

        precios_raw = re.findall(r'"price"\s*:\s*(\d+(?:\.\d+)?)', html)
        precios_validos: List[float] = []
        for p_str in precios_raw:
            try:
                p_val = float(p_str)
                if 1000.0 <= p_val <= 50000000.0:
                    precios_validos.append(p_val)
            except Exception:
                pass

        items_web: List[Dict[str, Any]] = []
        for idx_w, link_w in enumerate(urls_limpias):
            precio_w = precios_validos[idx_w] if idx_w < len(precios_validos) else (precios_validos[0] if precios_validos else 0.0)
            if precio_w > 0:
                m_id = re.search(r"(MLA[A-Z]?\d+)", link_w.replace("-", ""), re.IGNORECASE)
                id_w = m_id.group(1).upper() if m_id else f"WEB-{idx_w+1}"
                items_web.append(
                    {
                        "vendedor_name": "Web Mercado Libre",
                        "id": id_w,
                        "title": texto_busqueda or f"Publicación Web {id_w}",
                        "price": precio_w,
                        "installments_qty": None,
                        "listing_type_id": "web",
                        "stock": 0,
                        "sold_quantity": 0,
                        "permalink": link_w,
                        "category_id": "MLA4765",
                    }
                )
        if items_web:
            return items_web, "Respaldo Web MeLi", logs

    return [], "Sin datos web", logs


@ttl_cache(900, is_ok=lambda r: bool(r[2]))
def buscar_competencia_integral_ean(
    query_input: str,
    access_token: str = "",
    titulo_gold: str = "",
    articulo_gold: str = "",
) -> Tuple[str, str, List[Dict[str, Any]], str, List[str]]:
    headers = get_meli_headers(access_token)
    parsed = extraer_ids_meli_avanzado(query_input)
    diag: List[str] = []

    catalog_id = parsed["catalog_id"]
    item_foco_id = parsed["item_id"]
    alt_item_id = parsed["alt_item_id"]
    ean_code = parsed["ean"]
    texto_busqueda = parsed.get("texto") or (titulo_gold.strip() if titulo_gold.strip() else parsed["raw"])
    titulo_detectado = titulo_gold.strip()
    items_competencia: List[Dict[str, Any]] = []
    fuente = "API Mercado Libre"
    api_restringida_403 = False

    if item_foco_id or alt_item_id:
        for cand_id in [x for x in [item_foco_id, alt_item_id] if x]:
            res_it = http_get_con_reintentos(f"https://api.mercadolibre.com/items/{cand_id}", headers=headers, timeout=8)
            if res_it is not None and res_it.status_code == 200:
                b_it = res_it.json()
                if not catalog_id and b_it.get("catalog_product_id"):
                    catalog_id = b_it["catalog_product_id"]
                if not titulo_detectado and b_it.get("title"):
                    titulo_detectado = b_it["title"]
                if not texto_busqueda and b_it.get("title"):
                    texto_busqueda = b_it["title"]
                break

    if ean_code:
        url_ean = f"https://api.mercadolibre.com/products/search?status=active&site_id=MLA&product_identifier={ean_code}"
        res_ean = http_get_con_reintentos(url_ean, headers=headers, timeout=8)
        if res_ean is not None and res_ean.status_code == 200:
            results_ean = res_ean.json().get("results", []) or []
            if results_ean:
                prod_0 = results_ean[0]
                if not catalog_id:
                    catalog_id = prod_0.get("id", "")
                if not titulo_detectado:
                    titulo_detectado = prod_0.get("name", "")
                if not texto_busqueda:
                    texto_busqueda = prod_0.get("name", "")
        elif res_ean is not None:
            diag.append(f"/products/search(EAN) -> HTTP {res_ean.status_code}")

    if not catalog_id and texto_busqueda:
        url_pq = f"https://api.mercadolibre.com/products/search?status=active&site_id=MLA&q={requests.utils.quote(texto_busqueda[:80])}&limit=5"
        res_pq = http_get_con_reintentos(url_pq, headers=headers, timeout=8)
        if res_pq is not None and res_pq.status_code == 200:
            pq_list = res_pq.json().get("results", []) or []
            if pq_list:
                catalog_id = pq_list[0].get("id", "")
                if not titulo_detectado:
                    titulo_detectado = pq_list[0].get("name", "")
        elif res_pq is not None:
            diag.append(f"/products/search(q) -> HTTP {res_pq.status_code}")

    ids_a_consultar: List[str] = []
    meta_por_id: Dict[str, Dict[str, Any]] = {}
    bb_winner_data: Optional[Dict[str, Any]] = None

    if catalog_id:
        res_p = http_get_con_reintentos(f"https://api.mercadolibre.com/products/{catalog_id}", headers=headers, timeout=8)
        if res_p is not None and res_p.status_code == 200:
            p_data = res_p.json()
            if not titulo_detectado:
                titulo_detectado = p_data.get("name", "")
            bb = p_data.get("buy_box_winner")
            if isinstance(bb, dict) and bb.get("item_id"):
                bb_winner_data = bb
                w_id = bb["item_id"]
                ids_a_consultar.append(w_id)
                meta_por_id[w_id] = {
                    "price": bb.get("price"),
                    "seller_id": bb.get("seller_id"),
                    "permalink": construir_url_canonica_meli(w_id, "", catalog_id),
                }
        elif res_p is not None:
            diag.append(f"/products/{catalog_id} -> HTTP {res_p.status_code}")

        if not esta_bloqueado("products_items"):
            res_pi = http_get_con_reintentos(f"https://api.mercadolibre.com/products/{catalog_id}/items", headers=headers, timeout=8)
            marcar_bloqueo("products_items", res_pi)
            if res_pi is not None and res_pi.status_code == 200:
                for it in (res_pi.json().get("results", []) or [])[:25]:
                    iid = it.get("item_id") or it.get("id")
                    if iid and iid not in ids_a_consultar:
                        ids_a_consultar.append(iid)
                        meta_por_id[iid] = {
                            "price": it.get("price"),
                            "seller_id": it.get("seller_id"),
                            "permalink": construir_url_canonica_meli(iid, it.get("permalink", ""), catalog_id),
                        }
            elif res_pi is not None:
                diag.append(f"/products/{catalog_id}/items -> HTTP {res_pi.status_code}")
                if res_pi.status_code == 403:
                    api_restringida_403 = True

    if not ids_a_consultar and texto_busqueda and not esta_bloqueado("sites_search"):
        q_s = texto_busqueda.strip()
        if articulo_gold and articulo_gold.strip().lower() not in q_s.lower():
            q_s = f"{q_s} {articulo_gold.strip()}"
        url_search = f"https://api.mercadolibre.com/sites/MLA/search?q={requests.utils.quote(q_s[:100])}&limit=25"
        res_s = http_get_con_reintentos(url_search, headers=headers, timeout=8)
        marcar_bloqueo("sites_search", res_s)
        if res_s is not None and res_s.status_code == 200:
            for r in (res_s.json().get("results", []) or [])[:25]:
                iid = r.get("id")
                if iid and iid not in ids_a_consultar:
                    ids_a_consultar.append(iid)
                    inst = r.get("installments") or {}
                    seller_obj = r.get("seller") or {}
                    meta_por_id[iid] = {
                        "price": r.get("price"),
                        "seller_id": seller_obj.get("id") if isinstance(seller_obj, dict) else r.get("seller_id"),
                        "permalink": r.get("permalink", ""),
                        "installments_qty": inst.get("quantity") if isinstance(inst, dict) else None,
                        "listing_type_id": r.get("listing_type_id", ""),
                        "title": r.get("title", ""),
                        "category_id": r.get("category_id", "MLA4765"),
                    }
        elif res_s is not None:
            diag.append(f"/sites/MLA/search -> HTTP {res_s.status_code}")
            if res_s.status_code == 403:
                api_restringida_403 = True

    if item_foco_id and item_foco_id not in ids_a_consultar:
        ids_a_consultar.insert(0, item_foco_id)

    for i in range(0, len(ids_a_consultar), 20):
        chunk = ids_a_consultar[i : i + 20]
        res_m = http_get_con_reintentos(f"https://api.mercadolibre.com/items?ids={','.join(chunk)}", headers=headers, timeout=8)
        if res_m is not None and res_m.status_code == 200:
            for entry in res_m.json():
                if entry.get("code") == 200:
                    b = entry.get("body", {})
                    iid = b.get("id", "")
                    meta = meta_por_id.get(iid, {})
                    stk = int(b.get("available_quantity", 0))
                    vars_list = b.get("variations", [])
                    if isinstance(vars_list, list) and vars_list:
                        stk_v = sum(int(v.get("available_quantity", 0)) for v in vars_list if isinstance(v, dict))
                        if stk_v > 0:
                            stk = stk_v
                    price_final = float(b.get("price") or meta.get("price") or 0.0)
                    if price_final <= 0:
                        continue
                    seller_id = b.get("seller_id") or meta.get("seller_id")
                    vendedor_nom = resolver_vendedor_nickname_oficial(seller_id, access_token)
                    items_competencia.append(
                        {
                            "vendedor_name": vendedor_nom,
                            "id": iid,
                            "title": b.get("title") or meta.get("title") or titulo_detectado or f"Publicación {iid}",
                            "price": price_final,
                            "installments_qty": meta.get("installments_qty"),
                            "listing_type_id": b.get("listing_type_id") or meta.get("listing_type_id", ""),
                            "stock": stk,
                            "sold_quantity": int(b.get("sold_quantity", 0)),
                            "permalink": construir_url_canonica_meli(iid, b.get("permalink") or meta.get("permalink", ""), catalog_id),
                            "category_id": b.get("category_id") or meta.get("category_id", "MLA4765"),
                        }
                    )

    if not items_competencia and bb_winner_data and bb_winner_data.get("price"):
        w_id = bb_winner_data.get("item_id", catalog_id)
        items_competencia.append(
            {
                "vendedor_name": resolver_vendedor_nickname_oficial(bb_winner_data.get("seller_id"), access_token),
                "id": w_id,
                "title": titulo_detectado or f"Ganador BuyBox ({catalog_id})",
                "price": float(bb_winner_data["price"]),
                "installments_qty": None,
                "listing_type_id": "gold_pro",
                "stock": 0,
                "sold_quantity": 0,
                "permalink": construir_url_canonica_meli(w_id, "", catalog_id),
                "category_id": "MLA4765",
            }
        )

    if not items_competencia:
        items_web, fuente_web, logs_web = buscar_competencia_web_fallback(
            catalog_id=catalog_id,
            texto_busqueda=texto_busqueda,
            url_original=parsed.get("url_original", ""),
        )
        diag.extend(logs_web)
        if items_web:
            items_competencia = items_web
            fuente = fuente_web
        elif api_restringida_403:
            fuente = "API limitada (403)"

    items_competencia.sort(key=lambda x: x["price"])
    return catalog_id, titulo_detectado, items_competencia, fuente, diag


@ttl_cache(900, is_ok=lambda r: bool(r[0]) or bool(r[1]))
def analizar_mla_y_mercado(query_mla: str, access_token: str = "") -> Tuple[Optional[Dict[str, Any]], List[Dict[str, Any]]]:
    headers = get_meli_headers(access_token)
    parsed = extraer_ids_meli_avanzado(query_mla)
    item_foco: Optional[Dict[str, Any]] = None
    catalog_id = parsed.get("catalog_id", "")

    for cand_id in [x for x in [parsed.get("item_id"), parsed.get("alt_item_id")] if x]:
        res_it = http_get_con_reintentos(f"https://api.mercadolibre.com/items/{cand_id}", headers=headers, timeout=8)
        if res_it is not None and res_it.status_code == 200:
            b = res_it.json()
            stk = int(b.get("available_quantity", 0))
            vars_list = b.get("variations", [])
            if isinstance(vars_list, list) and vars_list:
                stk_v = sum(int(v.get("available_quantity", 0)) for v in vars_list if isinstance(v, dict))
                if stk_v > 0:
                    stk = stk_v
            if not catalog_id and b.get("catalog_product_id"):
                catalog_id = b["catalog_product_id"]
            item_foco = {
                "id": b.get("id", cand_id),
                "title": b.get("title", ""),
                "price": float(b.get("price") or 0.0),
                "stock": stk,
                "sold_quantity": int(b.get("sold_quantity", 0)),
                "category_id": b.get("category_id", "MLA4765"),
                "catalog_product_id": b.get("catalog_product_id", ""),
                "vendedor_name": resolver_vendedor_nickname_oficial(b.get("seller_id"), access_token),
                "permalink": construir_url_canonica_meli(b.get("id", cand_id), b.get("permalink", ""), catalog_id),
            }
            break

    q_busq = catalog_id or (item_foco["title"] if item_foco else (parsed.get("texto") or parsed["raw"]))
    _, _, items_mercado, _, _ = buscar_competencia_integral_ean(
        q_busq,
        access_token=access_token,
        titulo_gold=item_foco["title"] if item_foco else "",
    )
    return item_foco, items_mercado


def extraer_ficha_completa_meli(query_builder: str, access_token: str = "") -> Dict[str, Any]:
    headers_ext = get_meli_headers(access_token)
    found_gold_b, costo_gold_b, desc_gold_b, art_gold_b = buscar_costo_y_titulo_en_lista_gold(query_builder)

    res_data: Dict[str, Any] = {
        "exito_externo": False,
        "error_api": "",
        "found_gold": found_gold_b,
        "costo_gold": costo_gold_b,
        "desc_gold": desc_gold_b,
        "pvp_sugerido": round(costo_gold_b * 2.1, 2) if found_gold_b else 0.0,
        "etiqueta_precio": "PVP Sugerido (Lista Gold)" if found_gold_b else "PVP Clonado",
        "cat_product_id": "",
        "cat_meli_id": "MLA4765",
        "marca": "",
        "modelo": art_gold_b if art_gold_b else "",
        "family_name": desc_gold_b[:60].strip() if desc_gold_b else "",
        "descripcion": "",
        "fotos": [],
        "video_id": "",
        "ancho": "",
        "alto": "",
        "prof": "",
        "peso": "",
        "tiene_datos_embalaje": False,
        "origen_embalaje": "",
        "found_matriz": False,
        "cant_cajas_matriz": 1,
    }

    found_mat_b, _, _, _, _, cant_cajas_m, _ = buscar_datos_en_matriz(query_builder, res_data["pvp_sugerido"] or 100000.0)
    if found_mat_b:
        res_data["ancho"], res_data["alto"], res_data["prof"], res_data["peso"] = buscar_datos_en_matriz_completa(query_builder)
        res_data["found_matriz"] = True
        res_data["cant_cajas_matriz"] = cant_cajas_m
        res_data["tiene_datos_embalaje"] = True
        res_data["origen_embalaje"] = f"Matriz Logística ({cant_cajas_m} bulto/s)"

    parsed_meli = extraer_ids_meli_avanzado(query_builder)

    if parsed_meli["tipo"] == "EAN":
        url_ean = f"https://api.mercadolibre.com/products/search?status=active&site_id=MLA&product_identifier={parsed_meli['ean']}"
        r_ean = http_get_con_reintentos(url_ean, headers=headers_ext, timeout=8)
        if r_ean is not None and r_ean.status_code == 200:
            results = r_ean.json().get("results", []) or []
            if results:
                parsed_meli["tipo"] = "MELI_URL_OR_ID"
                parsed_meli["catalog_id"] = results[0].get("id", "")
        elif r_ean is not None:
            res_data["error_api"] = f"/products/search -> HTTP {r_ean.status_code}"

    if parsed_meli["tipo"] == "MELI_URL_OR_ID":
        c_candidates = [x for x in [parsed_meli["catalog_id"], parsed_meli["alt_item_id"]] if x]
        i_candidates = [x for x in [parsed_meli["item_id"], parsed_meli["alt_item_id"]] if x]
        pvp_buybox = None
        errores_http: List[str] = []
        resolved_item_id = ""

        for c_id in c_candidates:
            if res_data["exito_externo"]:
                break
            res_prod = http_get_con_reintentos(f"https://api.mercadolibre.com/products/{c_id}", headers=headers_ext, timeout=8)
            if res_prod is not None and res_prod.status_code == 200:
                prod_data = res_prod.json()
                res_data["exito_externo"] = True
                res_data["cat_product_id"] = c_id
                if prod_data.get("name"):
                    res_data["family_name"] = prod_data["name"][:60]
                if prod_data.get("category_id"):
                    res_data["cat_meli_id"] = prod_data["category_id"]
                if prod_data.get("short_description", {}).get("content"):
                    res_data["descripcion"] = prod_data["short_description"]["content"]

                bb_winner = prod_data.get("buy_box_winner")
                if isinstance(bb_winner, dict):
                    if bb_winner.get("price"):
                        pvp_buybox = float(bb_winner["price"])
                        res_data["pvp_sugerido"] = pvp_buybox
                        res_data["etiqueta_precio"] = "🏆 PVP Ganador de Catálogo (BuyBox)"
                    if bb_winner.get("item_id"):
                        resolved_item_id = bb_winner["item_id"]

                for pic in (prod_data.get("pictures", []) or [])[:10]:
                    pic_url = pic.get("secure_url") or pic.get("url")
                    if pic_url and pic_url not in res_data["fotos"]:
                        res_data["fotos"].append(pic_url)

                for attr in prod_data.get("attributes", []) or []:
                    aid = attr.get("id")
                    vname = attr.get("value_name")
                    if aid == "BRAND" and vname:
                        res_data["marca"] = vname
                    elif aid == "MODEL" and vname:
                        res_data["modelo"] = vname
                    elif not found_mat_b:
                        if aid in ["PACKAGE_HEIGHT", "HEIGHT"] and vname:
                            res_data["alto"] = vname
                        elif aid in ["PACKAGE_WIDTH", "WIDTH"] and vname:
                            res_data["ancho"] = vname
                        elif aid in ["PACKAGE_LENGTH", "PACKAGE_DEPTH", "DEPTH", "LENGTH"] and vname:
                            res_data["prof"] = vname
                        elif aid in ["PACKAGE_WEIGHT", "WEIGHT"] and vname:
                            res_data["peso"] = vname
            elif res_prod is not None:
                errores_http.append(f"/products/{c_id} -> HTTP {res_prod.status_code}")

        if resolved_item_id and resolved_item_id not in i_candidates:
            i_candidates.insert(0, resolved_item_id)

        for i_id in i_candidates:
            res_item = http_get_con_reintentos(f"https://api.mercadolibre.com/items/{i_id}", headers=headers_ext, timeout=8)
            if res_item is not None and res_item.status_code == 200:
                item_data = res_item.json()
                res_data["exito_externo"] = True
                if not res_data["family_name"]:
                    res_data["family_name"] = item_data.get("title", "")[:60]
                if item_data.get("category_id"):
                    res_data["cat_meli_id"] = item_data["category_id"]
                if not pvp_buybox and item_data.get("price"):
                    res_data["pvp_sugerido"] = float(item_data["price"])
                    res_data["etiqueta_precio"] = "💲 PVP Publicación Referencia"
                if item_data.get("catalog_product_id"):
                    res_data["cat_product_id"] = item_data["catalog_product_id"]
                elif parsed_meli["catalog_id"]:
                    res_data["cat_product_id"] = parsed_meli["catalog_id"]
                if item_data.get("video_id"):
                    res_data["video_id"] = str(item_data["video_id"]).strip()

                if not found_mat_b:
                    shipping_info = item_data.get("shipping", {}) or {}
                    dimensions_str = shipping_info.get("dimensions")
                    if dimensions_str and isinstance(dimensions_str, str):
                        parts = dimensions_str.split(",")
                        if len(parts) >= 1:
                            box_dims = parts[0].split("x")
                            if len(box_dims) == 3:
                                res_data["alto"] = f"{box_dims[0]} cm"
                                res_data["ancho"] = f"{box_dims[1]} cm"
                                res_data["prof"] = f"{box_dims[2]} cm"
                        if len(parts) >= 2:
                            try:
                                g_weight = float(parts[1]) / 1000.0
                                res_data["peso"] = f"{g_weight:.1f} kg"
                            except Exception:
                                pass

                for pic in (item_data.get("pictures", []) or [])[:10]:
                    if len(res_data["fotos"]) >= 10:
                        break
                    pic_url = pic.get("secure_url") or pic.get("url")
                    if pic_url and pic_url not in res_data["fotos"]:
                        res_data["fotos"].append(pic_url)

                for attr in item_data.get("attributes", []) or []:
                    aid = attr.get("id")
                    vname = attr.get("value_name")
                    if aid == "BRAND" and vname:
                        res_data["marca"] = vname
                    elif aid == "MODEL" and vname:
                        res_data["modelo"] = vname
                    elif not found_mat_b:
                        if aid in ["PACKAGE_HEIGHT", "HEIGHT"] and vname:
                            res_data["alto"] = vname
                        elif aid in ["PACKAGE_WIDTH", "WIDTH"] and vname:
                            res_data["ancho"] = vname
                        elif aid in ["PACKAGE_LENGTH", "PACKAGE_DEPTH", "DEPTH", "LENGTH"] and vname:
                            res_data["prof"] = vname
                        elif aid in ["PACKAGE_WEIGHT", "WEIGHT"] and vname:
                            res_data["peso"] = vname

                res_desc = http_get_con_reintentos(f"https://api.mercadolibre.com/items/{i_id}/description", headers=headers_ext, timeout=8)
                if res_desc is not None and res_desc.status_code == 200:
                    txt_desc = res_desc.json().get("plain_text", "")
                    if txt_desc:
                        res_data["descripcion"] = txt_desc
                break
            elif res_item is not None:
                errores_http.append(f"/items/{i_id} -> HTTP {res_item.status_code}")

        if not res_data["exito_externo"] and errores_http:
            res_data["error_api"] = " | ".join(errores_http)

    if not res_data["exito_externo"] and parsed_meli["tipo"] == "TEXT" and len(query_builder.strip()) > 3:
        _, _, items_busq, _, _ = buscar_competencia_integral_ean(query_builder.strip(), access_token)
        if items_busq:
            top_hit = items_busq[0]
            res_data["exito_externo"] = True
            res_data["family_name"] = top_hit.get("title", "")[:60]
            res_data["pvp_sugerido"] = float(top_hit.get("price", 0.0))
            res_data["cat_meli_id"] = top_hit.get("category_id", "MLA4765")
            res_data["etiqueta_precio"] = "🔍 PVP Referencia Búsqueda"

    if not found_mat_b:
        _, p_fact_chk, _, ok_emb = calcular_flete_desde_embalaje(
            res_data["alto"], res_data["ancho"], res_data["prof"], res_data["peso"], res_data["pvp_sugerido"]
        )
        if ok_emb:
            res_data["tiene_datos_embalaje"] = True
            res_data["origen_embalaje"] = f"Publicación MeLi ({p_fact_chk:.1f} kg facturables)"
        else:
            res_data["tiene_datos_embalaje"] = False
            res_data["origen_embalaje"] = "Sin datos de embalaje en publicación"

    return res_data


# ------------------------------------------------------------------------------
# SIDEBAR UNIFICADO: CENTRO DE CARGA DE ARCHIVOS Y CONEXIÓN OAUTH
# ------------------------------------------------------------------------------
with st.sidebar:
    st.title("⚡ Control Panel")
    st.caption(f"Versión activa: **{APP_VERSION}**")

    if st.button("🧹 Limpiar Caché de Consultas", key="btn_clear_cache", **S_BTN):
        limpiar_todas_las_cachés()
        st.success("✅ Caché limpiada.")
        st.rerun()

    st.markdown("---")
    st.subheader("🔗 Conexión Mercado Libre")

    if st.session_state["login_error"]:
        st.error(st.session_state["login_error"])

    manual_token = st.text_input("Access Token Directo (Opcional)", value=st.session_state["access_token"], type="password")
    if manual_token != st.session_state["access_token"]:
        st.session_state["access_token"] = manual_token.strip()
        st.session_state.pop("token_check", None)
        st.session_state.pop("api_bloqueos", None)
        st.session_state["user_info"] = obtener_perfil_meli(st.session_state["access_token"])
        st.session_state["tarifas_consultadas"] = False
        st.rerun()

    if st.session_state["refresh_token"] and CLIENT_SECRET:
        if st.button("♻️ Renovar Token con Refresh Token", key="btn_refresh_tok", **S_BTN):
            ok_ref, msg_ref = refrescar_access_token_meli(st.session_state["refresh_token"])
            if ok_ref:
                st.session_state["user_info"] = obtener_perfil_meli(st.session_state["access_token"])
                st.success("✅ Access Token renovado.")
                st.rerun()
            else:
                st.error(f"No se pudo renovar el token: {msg_ref}")

    estado_token = validar_estado_token()
    if estado_token == "ok":
        nickname = st.session_state["user_info"].get("nickname", "Conectado")
        st.success(f"🟢 Vendedor: **{nickname}**")
    elif estado_token == "vencido":
        st.error("🔴 Token vencido o inválido. Reconectá la cuenta o renová el token.")
    elif estado_token == "error":
        st.warning("🟡 No se pudo verificar el token (error de red o de la API).")

    if st.session_state["access_token"]:
        if st.button("🔄 Revalidar token", key="btn_revalidar"):
            st.session_state.pop("api_bloqueos", None)
            validar_estado_token(forzar=True)
            st.rerun()
        if st.button("Desconectar MeLi", key="btn_desconectar"):
            st.session_state["access_token"] = ""
            st.session_state["refresh_token"] = ""
            st.session_state["user_info"] = {}
            st.session_state["tarifas_consultadas"] = False
            st.session_state.pop("token_check", None)
            st.rerun()
    else:
        st.warning("⚠️ Sin conexión activa")
        st.link_button("🔗 CONECTAR CON MERCADO LIBRE", obtener_url_login_meli(), type="primary", **S_LINK)

    st.markdown("---")
    st.subheader("💰 Parámetros fiscales y comisiones")
    st.checkbox(
        "El PVP ya incluye IVA (débito = PVP × 21/121)",
        key="pvp_incluye_iva",
        help="Si lo desmarcás, el simulador resta 21% del PVP como antes.",
    )
    with st.expander("⚙️ Tasas de comisión de referencia"):
        st.caption("Son valores de referencia editables. Para la comisión real por categoría usá la consulta en 'Costos & Margen'.")
        df_tasas = pd.DataFrame(
            [
                {"Modalidad": k, "Comisión base": v["comision_base"], "Tasa finan.": v["tasa_finan"]}
                for k, v in st.session_state["tasas_cuotas"].items()
            ]
        )
        ed_tasas = st.data_editor(df_tasas, hide_index=True, disabled=["Modalidad"], key="editor_tasas")
        st.session_state["tasas_cuotas"] = {
            str(r["Modalidad"]): {"comision_base": float(r["Comisión base"]), "tasa_finan": float(r["Tasa finan."])}
            for _, r in ed_tasas.iterrows()
        }

    st.markdown("---")
    st.subheader("📁 Centro Unificado de Cargas")

    with st.expander("📄 1. Lista Gold (Costos)", expanded=True):
        uploaded_gold = st.file_uploader("Subir Lista Gold (Excel/CSV)", type=["xlsx", "csv"], key="uploader_gold_side")
        if uploaded_gold is not None:
            sig_gold = (uploaded_gold.name, uploaded_gold.size)
            if st.session_state["gold_sig"] != sig_gold:
                st.session_state["lista_gold_df"] = procesar_archivo_lista_gold(uploaded_gold)
                st.session_state["gold_sig"] = sig_gold
            if st.session_state["lista_gold_df"] is not None:
                st.success("✅ Lista Gold vinculada.")

    with st.expander("📦 2. Matriz Logística (Bultos)", expanded=True):
        uploaded_matriz = st.file_uploader("Subir Matriz de Artículos (Excel)", type=["xlsx"], key="uploader_matriz_side")
        if uploaded_matriz is not None:
            sig_mat = (uploaded_matriz.name, uploaded_matriz.size)
            if st.session_state["matriz_sig"] != sig_mat:
                try:
                    st.session_state["matriz_custom_df"] = pd.read_excel(uploaded_matriz)
                    st.session_state["matriz_sig"] = sig_mat
                except Exception as e:
                    st.error(f"Error al leer matriz: {e}")
            if st.session_state["matriz_custom_df"] is not None:
                st.success("✅ Matriz Logística cargada.")

# ------------------------------------------------------------------------------
# HEADER PRINCIPAL COMPACTO (SLATE & ESMERALDA)
# ------------------------------------------------------------------------------
matriz_banner_df = cargar_matriz_articulos_oficial()
gold_banner_df = st.session_state["lista_gold_df"]

if estado_token == "ok":
    estado_meli_html = f'<span style="color:#34d399;">●</span> {st.session_state["user_info"].get("nickname", "Cuenta Activa")}'
elif estado_token in ("vencido", "error"):
    estado_meli_html = '<span style="color:#ef4444;">●</span> Token inválido'
else:
    estado_meli_html = '<span style="color:#f59e0b;">●</span> Sin vincular'

skus_gold_txt = f"{len(gold_banner_df):,} artículos".replace(",", ".") if gold_banner_df is not None else "Sin cargar"
skus_matriz_txt = f"{len(matriz_banner_df):,} artículos".replace(",", ".") if matriz_banner_df is not None else "Sin cargar"

st.markdown(
    f"""
    <div class="exec-hero-banner">
        <div class="exec-hero-left">
            <div class="exec-logo-badge">NQ</div>
            <div>
                <div class="exec-hero-title">NQ Argentina <span>|</span> MeLi Intelligence <span class="exec-version-tag">{APP_VERSION}</span></div>
                <div class="exec-hero-subtitle">Auditoría de Rentabilidad, Monitoreo Competitivo y Publicador a Catálogo</div>
            </div>
        </div>
        <div class="exec-status-group">
            <div class="exec-status-pill">
                <div class="exec-pill-lbl">API Mercado Libre</div>
                <div class="exec-pill-val">{estado_meli_html}</div>
            </div>
            <div class="exec-status-pill">
                <div class="exec-pill-lbl">Lista Gold</div>
                <div class="exec-pill-val">{skus_gold_txt}</div>
            </div>
            <div class="exec-status-pill">
                <div class="exec-pill-lbl">Matriz Logística</div>
                <div class="exec-pill-val">{skus_matriz_txt}</div>
            </div>
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)

# ------------------------------------------------------------------------------
# NAVEGACIÓN VISUAL POR BOTONES (10 SOLAPAS)
# ------------------------------------------------------------------------------
MENU_ITEMS = [
    ("🧮", "Costos & Margen"),
    ("⚡", "Control Precios"),
    ("📊", "Radiografía MLA"),
    ("📦", "Matriz Logística"),
    ("🤖", "Asistente IA"),
    ("🚀", "Publicador"),
    ("🛡️", "Modo Defensivo"),
    ("📥", "Cotizador Matriz"),
    ("🔍", "Comparador Imagen"),
    ("🧪", "Diagnóstico API"),
]

tab_activa = int(st.session_state["active_tab"])

st.markdown(
    f"""
    <style>
    .st-key-nav_btn_{tab_activa} button {{
        background: linear-gradient(135deg, #0f172a 0%, #1e293b 100%) !important;
        color: #ffffff !important;
        border: 1px solid #0f172a !important;
        border-bottom: 3px solid #10b981 !important;
        box-shadow: 0 4px 12px rgba(15, 23, 42, 0.22) !important;
    }}
    .st-key-nav_btn_{tab_activa} button p {{ color: #ffffff !important; }}
    </style>
    """,
    unsafe_allow_html=True,
)

nav_cols = st.columns(len(MENU_ITEMS), gap="small")
for idx, (icono, titulo_corto) in enumerate(MENU_ITEMS):
    with nav_cols[idx]:
        if st.button(f"{icono} {titulo_corto}", key=f"nav_btn_{idx}", **S_BTN):
            st.session_state["active_tab"] = idx
            st.rerun()

st.markdown("<hr style='margin: 8px 0 16px 0; border-color: #e2e8f0;'>", unsafe_allow_html=True)

# ------------------------------------------------------------------------------
# SECCIÓN 0: SIMULACIÓN DE COSTOS & AUDITORÍA NETA
# ------------------------------------------------------------------------------
if tab_activa == 0:
    st.header("🧮 Simulación de Costos & Auditoría Neta Real")
    st.caption("Cálculo de rentabilidad libre a bolsillo descontando comisión, IIBB, IVA y flete por bulto.")

    opciones_ean_gold_s1 = extraer_opciones_ean_lista_gold()

    def actualizar_desde_selectbox_s1() -> None:
        sel = st.session_state.get("select_gold_dropdown_s1", "")
        if sel:
            for lbl, ean_v in opciones_ean_gold_s1:
                if lbl == sel:
                    st.session_state["q_costos"] = ean_v
                    break

    if opciones_ean_gold_s1:
        labels_gold_s1 = [op[0] for op in opciones_ean_gold_s1]
        st.selectbox(
            "📋 Seleccionar Producto desde la Lista Gold",
            labels_gold_s1,
            key="select_gold_dropdown_s1",
            on_change=actualizar_desde_selectbox_s1,
        )
        st.markdown("<div style='margin-bottom: 8px;'></div>", unsafe_allow_html=True)

    c_s1, c_s2 = st.columns([3, 1])
    with c_s1:
        query_costos = st.text_input("Código SKU / EAN / MLA / URL", key="q_costos")
    with c_s2:
        st.write("")
        btn_calc_costos = st.button("🧮 CALCULAR COSTOS", type="primary", key="btn_calc_costos", **S_BTN)

    if btn_calc_costos or query_costos.strip():
        found_gold, costo_gold_val, desc_g, art_g = buscar_costo_y_titulo_en_lista_gold(query_costos)
        pvp_default_sugerido = round(costo_gold_val * 2.0, 2) if found_gold else 208000.0

        found_mat, costo_env_tot, peso_unit, peso_real_tot, tarifa_unit, cant_cajas_mat, desc_mat = buscar_datos_en_matriz(
            query_costos, pvp_default_sugerido
        )

        st.markdown("<hr style='margin: 10px 0;'>", unsafe_allow_html=True)
        col_st1, col_st2 = st.columns(2)
        with col_st1:
            if not found_gold:
                st.markdown('<div class="badge-missing">❌ SKU no hallado en Lista Gold. Usando base manual.</div>', unsafe_allow_html=True)
            else:
                st.success(f"✅ Costo base Lista Gold: **{fm(costo_gold_val)}** ({desc_g})")
        with col_st2:
            if not found_mat:
                st.warning("⚠️ SKU no hallado en Matriz Logística. Usando costo de envío estándar.")
                costo_env_tot_default = 39090.0
                cant_cajas_mat = 1
                peso_unit = 10.0
            else:
                st.success(f"📦 Flete MeLi (ME2): **{fm(costo_env_tot)}** total ({cant_cajas_mat} bulto/s de {peso_unit:.1f} kg c/u)")
                costo_env_tot_default = costo_env_tot

        c_p1, c_p2, c_p3 = st.columns(3)
        with c_p1:
            pvp_sim = st.number_input("Precio de Venta Simulado ($ ARS)", min_value=100.0, value=float(pvp_default_sugerido), step=500.0)
            tipo_pub_sim = st.selectbox("Modalidad de Publicación / Cuotas", list(st.session_state["tasas_cuotas"].keys()), index=0)
            info_cuota = st.session_state["tasas_cuotas"][tipo_pub_sim]
            pct_com_sim = (info_cuota["comision_base"] + info_cuota["tasa_finan"]) * 100
        with c_p2:
            costo_envio_sim = st.number_input("Costo Logística Total ($)", min_value=0.0, value=float(costo_env_tot_default), step=500.0)
            pct_descuento_proveedor = st.number_input("Descuento Proveedor al Costo (%)", min_value=0.0, max_value=100.0, value=20.0, step=0.5)
        with c_p3:
            pct_iibb_sim = st.number_input("Ingresos Brutos IIBB (%)", min_value=0.0, max_value=10.0, value=ALICUOTA_IIBB * 100)
            pct_iva_sim = st.number_input(
                "IVA sobre PVP (%)",
                min_value=0.0,
                max_value=30.0,
                value=round(tasa_iva_sobre_pvp() * 100, 2),
                help="Con 'PVP incluye IVA' activo: 21/121 = 17,36%. Cambialo en el panel lateral.",
            )

        costo_base_calc = costo_gold_val if found_gold else 104000.0
        costo_con_descuento = costo_base_calc * (1.0 - (pct_descuento_proveedor / 100.0))
        costo_prod_input = st.number_input("Costo Efectivo del Producto (con desc.)", min_value=0.0, value=float(costo_con_descuento), step=500.0)

        with st.expander("🔎 Consultar comisión real de MeLi (listing_prices)"):
            cat_q = st.text_input("ID de categoría (ej: MLA4765)", value="MLA4765", key="cat_comision_real")
            if st.button("Consultar comisión real", key="btn_comision_real"):
                filas_com = obtener_comisiones_listing_prices(pvp_sim, cat_q.strip(), st.session_state["access_token"])
                if filas_com:
                    st.dataframe(pd.DataFrame(filas_com), hide_index=True, **S_DF)
                else:
                    st.warning("No se obtuvo respuesta de listing_prices. Verificá la categoría y el token.")

        m_com = pvp_sim * (pct_com_sim / 100.0)
        m_iibb = pvp_sim * (pct_iibb_sim / 100.0)
        m_iva = pvp_sim * (pct_iva_sim / 100.0)
        total_deducciones = m_com + m_iibb + m_iva + costo_envio_sim
        ganancia_neta = pvp_sim - total_deducciones - costo_prod_input
        margen_pct = (ganancia_neta / pvp_sim) * 100.0 if pvp_sim > 0 else 0.0

        st.markdown("<hr style='margin: 10px 0;'>", unsafe_allow_html=True)
        st.subheader("💡 Métricas Financieras Clave (Auditoría Neta)")

        r1, r2, r3 = st.columns(3)
        with r1:
            st.markdown(
                f"""
                <div class="kpi-card">
                    <div class="kpi-label">Precio de Venta (PVP)</div>
                    <div class="kpi-value" style="color: #0284c7;">{fm(pvp_sim)}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        with r2:
            st.markdown(
                f"""
                <div class="kpi-card">
                    <div class="kpi-label">Deducciones (Comisión + Taxes + Flete)</div>
                    <div class="kpi-value" style="color: #e11d48;">{fm(total_deducciones)}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        with r3:
            st.markdown(
                f"""
                <div class="kpi-card">
                    <div class="kpi-label">Neto Libre a Bolsillo</div>
                    <div class="kpi-value" style="color: {'#059669' if ganancia_neta > 0 else '#dc2626'};">{fm(ganancia_neta)} ({margen_pct:.1f}%)</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

        st.markdown("<div style='margin-top: 10px;'></div>", unsafe_allow_html=True)
        if ganancia_neta > 0:
            st.markdown(
                f'<div class="card-viable">🟢 <b>OPERACIÓN RENTABLE:</b> Margen neto positivo de <b>{fm(ganancia_neta)} ({margen_pct:.1f}%)</b> libre a bolsillo.</div>',
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                f'<div class="card-noviable">🔴 <b>ALERTA ROJA (PÉRDIDA):</b> Esta publicación genera una pérdida neta de <b>{fm(ganancia_neta)} ({margen_pct:.1f}%)</b>.</div>',
                unsafe_allow_html=True,
            )

        st.markdown("<hr style='margin: 12px 0;'>", unsafe_allow_html=True)
        st.subheader("📋 Resumen Desglosado de Costos, Impuestos y Logística")
        pct_env = (costo_envio_sim / pvp_sim * 100.0) if pvp_sim > 0 else 0.0
        pct_prod = (costo_prod_input / pvp_sim * 100.0) if pvp_sim > 0 else 0.0
        pct_ded = (total_deducciones / pvp_sim * 100.0) if pvp_sim > 0 else 0.0
        descuento_ahorro = max(0.0, costo_base_calc - costo_prod_input)

        df_desglose = pd.DataFrame(
            [
                {"Concepto": "Precio de Venta Simulado (PVP)", "Monto ($)": pvp_sim, "% sobre PVP": 100.0, "Detalle / Base de Cálculo": f"Modalidad: {tipo_pub_sim}"},
                {
                    "Concepto": "Comisión Mercado Libre",
                    "Monto ($)": -m_com,
                    "% sobre PVP": -pct_com_sim,
                    "Detalle / Base de Cálculo": f"{pct_com_sim:.1f}% sobre PVP (Base {info_cuota['comision_base']*100:.1f}% + Finan {info_cuota['tasa_finan']*100:.1f}%)",
                },
                {"Concepto": "Ingresos Brutos (IIBB)", "Monto ($)": -m_iibb, "% sobre PVP": -pct_iibb_sim, "Detalle / Base de Cálculo": f"{pct_iibb_sim:.2f}% sobre PVP"},
                {"Concepto": "IVA (débito fiscal)", "Monto ($)": -m_iva, "% sobre PVP": -pct_iva_sim, "Detalle / Base de Cálculo": f"{pct_iva_sim:.2f}% sobre PVP"},
                {
                    "Concepto": "Logística / Envío Total",
                    "Monto ($)": -costo_envio_sim,
                    "% sobre PVP": -pct_env,
                    "Detalle / Base de Cálculo": f"{cant_cajas_mat} bulto/s · {peso_unit:.1f} kg unit. ({'Matriz' if found_mat else 'Estándar'})",
                },
                {
                    "Concepto": "Subtotal Deducciones (Comis. + Impuestos + Flete)",
                    "Monto ($)": -total_deducciones,
                    "% sobre PVP": -pct_ded,
                    "Detalle / Base de Cálculo": "Total descontado del PVP antes del costo del producto",
                },
                {
                    "Concepto": "Costo Efectivo del Producto",
                    "Monto ($)": -costo_prod_input,
                    "% sobre PVP": -pct_prod,
                    "Detalle / Base de Cálculo": f"Base ${costo_base_calc:,.2f} con {pct_descuento_proveedor:.1f}% desc. (Ahorro: ${descuento_ahorro:,.2f})",
                },
                {"Concepto": "Resultado Neto Libre a Bolsillo", "Monto ($)": ganancia_neta, "% sobre PVP": margen_pct, "Detalle / Base de Cálculo": "PVP - Deducciones - Costo Efectivo del Producto"},
            ]
        )

        st.dataframe(
            df_desglose,
            column_config={
                "Monto ($)": st.column_config.NumberColumn(format=FMT_ARS2),
                "% sobre PVP": st.column_config.NumberColumn(format="%.1f%%"),
            },
            hide_index=True,
            **S_DF,
        )

        st.download_button(
            "⬇️ Exportar Auditoría de Costos (.xlsx)",
            data=dataframe_a_excel_bytes(df_desglose, sheet_name="Auditoria_Costos"),
            file_name=f"auditoria_costos_{re.sub(r'[^A-Za-z0-9_-]+', '_', query_costos.strip() or 'sku')}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

# ------------------------------------------------------------------------------
# SECCIÓN 1: MONITOR & CONTROL DE PRECIOS (ANTI-PÉRDIDA)
# ------------------------------------------------------------------------------
elif tab_activa == 1:
    st.header("⚡ Monitor de Precios & Control Anti-Pérdida")
    st.caption("Monitoreo de la competencia con alerta de piso rentable para evitar vender por debajo del costo.")

    opciones_ean_gold = extraer_opciones_ean_lista_gold()

    def actualizar_desde_selectbox_mon() -> None:
        sel = st.session_state.get("select_gold_dropdown_mon", "")
        if sel:
            for lbl, ean_v in opciones_ean_gold:
                if lbl == sel:
                    st.session_state["search_query_mon"] = ean_v
                    break

    if opciones_ean_gold:
        labels_gold_s2 = [op[0] for op in opciones_ean_gold]
        st.selectbox(
            "📋 Seleccionar Producto desde la Lista Gold",
            labels_gold_s2,
            key="select_gold_dropdown_mon",
            on_change=actualizar_desde_selectbox_mon,
        )
        st.markdown("<hr style='margin: 10px 0;'>", unsafe_allow_html=True)

    col_m1, col_m2 = st.columns([3, 1])
    with col_m1:
        query_mon = st.text_input("Buscador EAN / SKU / URL", key="search_query_mon")
    with col_m2:
        st.write("")
        btn_run_monitor = st.button("⚡ ANALIZAR COMPETENCIA", type="primary", key="btn_run_monitor", **S_BTN)

    if btn_run_monitor or query_mon.strip():
        found_gold_m, costo_gold_m, desc_m, art_m = buscar_costo_y_titulo_en_lista_gold(query_mon)
        pvp_ref_mon = costo_gold_m * 2.0 if found_gold_m else 208000.0
        found_mat_m, costo_env_m, _, _, _, _, _ = buscar_datos_en_matriz(query_mon, pvp_ref_mon)

        with st.spinner("Analizando competencia y controlando precios..."):
            cat_id_m, title_m, items_m, fuente_m, diag_m = buscar_competencia_integral_ean(
                query_mon,
                st.session_state["access_token"],
                titulo_gold=desc_m,
                articulo_gold=art_m,
            )

        if not found_gold_m:
            st.markdown(f'<div class="badge-missing">❌ El código "{query_mon.strip()}" no está en la Lista Gold.</div><br>', unsafe_allow_html=True)
        else:
            st.success(f"✅ **Costo Lista Gold Oficial:** **{fm(costo_gold_m)}** ({desc_m} - {art_m})")

        if cat_id_m or title_m:
            st.caption(f"Catálogo detectado: `{cat_id_m or 'S/D'}` — {title_m or desc_m} | Fuente: `{fuente_m}`")
        if "API limitada" in str(fuente_m):
            st.warning(
                "⚠️ Mercado Libre está bloqueando (403) la lista completa de competidores para tu aplicación y el respaldo web no pudo extraer más ítems. "
                "Solo se muestran el ganador de BuyBox y la publicación indicada. Revisá el estado de tu app en el panel de desarrolladores "
                "y corré la solapa 🧪 Diagnóstico API."
            )

        if items_m:
            df_comp_m = pd.DataFrame(items_m).sort_values(by="price", ascending=True).reset_index(drop=True)

            min_comp_price = float(df_comp_m.iloc[0]["price"]) if not df_comp_m.empty else 0.0
            com_base = st.session_state["tasas_cuotas"]["1 Pago / Clásica"]["comision_base"]
            factor_neto = 1.0 - com_base - ALICUOTA_IIBB - tasa_iva_sobre_pvp()
            piso_rentable = (costo_gold_m + costo_env_m) / factor_neto if (found_gold_m and factor_neto > 0) else 0.0

            if found_gold_m and min_comp_price > 0 and min_comp_price < piso_rentable:
                st.markdown(
                    f'<div class="card-noviable">⚠️ <b>ADVERTENCIA ANTI-PÉRDIDA:</b> El competidor más bajo vende a <b>{fm(min_comp_price)}</b>, '
                    f'por debajo de tu piso rentable estimado de <b>{fm(piso_rentable)}</b> (costo + flete + comisión + impuestos). No igualés ese precio.</div><br>',
                    unsafe_allow_html=True,
                )
            elif found_gold_m and piso_rentable > 0:
                st.caption(f"Piso rentable estimado: {fm(piso_rentable)} (costo Gold + flete + comisión + impuestos).")

            st.subheader("📊 Competencia Activa Detectada")
            df_comp_m["Cuotas"] = df_comp_m["installments_qty"].apply(
                lambda x: "s/d" if pd.isna(x) else (f"{int(x)} cuotas sin interés" if int(x) > 1 else "1 pago / Sin cuotas")
            )
            st.dataframe(
                df_comp_m[["vendedor_name", "id", "title", "price", "stock", "Cuotas", "permalink"]],
                column_config={
                    "price": st.column_config.NumberColumn("Precio ($)", format=FMT_ARS2),
                    "stock": st.column_config.NumberColumn("Stock Disp.", format="%d"),
                    "permalink": st.column_config.LinkColumn("Enlace MeLi", display_text="Ver 🔗"),
                },
                hide_index=True,
                **S_DF,
            )
        else:
            st.info(f"ℹ️ No se encontraron ofertas completas para **{desc_m or query_mon.strip()}**. Mostrando datos parciales recuperados:")
            df_parcial = construir_tabla_datos_disponibles(
                query_str=query_mon,
                catalog_id=cat_id_m,
                titulo=title_m or desc_m,
                fuente=fuente_m,
                diag=diag_m,
                items=items_m,
            )
            st.dataframe(
                df_parcial,
                column_config={
                    "Precio ($)": st.column_config.NumberColumn("Precio ($)", format=FMT_ARS2),
                    "Enlace": st.column_config.LinkColumn("Enlace", display_text="Abrir 🔗"),
                },
                hide_index=True,
                **S_DF,
            )
            url_directa_meli = (
                f"https://www.mercadolibre.com.ar/p/{cat_id_m}"
                if cat_id_m
                else f"https://listado.mercadolibre.com.ar/{re.sub(r'[^a-zA-Z0-9]+', '-', (desc_m or query_mon).strip().lower()).strip('-')}"
            )
            st.link_button("🌐 Abrir listado directamente en Mercado Libre", url_directa_meli)
            if diag_m:
                with st.expander("🔍 Diagnóstico de consulta (API / Web)", expanded=True):
                    for linea_d in diag_m:
                        st.write(f"- {linea_d}")

# ------------------------------------------------------------------------------
# SECCIÓN 2: RADIOGRAFÍA DE CUALQUIER MLA / ANÁLISIS DE MERCADO & STOCK REAL
# ------------------------------------------------------------------------------
elif tab_activa == 2:
    st.header("📊 Radiografía de Cualquier MLA & Inteligencia de Mercado")
    st.caption("Pegá un código MLA, URL de publicación, catálogo o palabra clave para auditar ventas, stock real y competidores directos.")

    col_mkt1, col_mkt2 = st.columns([3, 1])
    with col_mkt1:
        query_mla_mkt = st.text_input(
            "Código MLA / URL de Publicación / Palabra Clave",
            key="q_mercado_mla",
            placeholder="Ej: MLA1456789012 o https://articulo.mercadolibre.com.ar/MLA-...",
        )
    with col_mkt2:
        st.write("")
        btn_auditar_mla = st.button("🔍 AUDITAR MLA / MERCADO", type="primary", key="btn_auditar_mla", **S_BTN)

    if query_mla_mkt and query_mla_mkt.strip():
        with st.spinner("Consultando API de Mercado Libre y analizando métricas..."):
            item_foco, items_mercado = analizar_mla_y_mercado(query_mla_mkt.strip(), st.session_state["access_token"])

        if len(items_mercado) <= 1:
            st.info(
                "ℹ️ Se encontraron pocos competidores. Si en 🧪 Diagnóstico API la búsqueda abierta o las ofertas de catálogo dan 403 "
                "y el respaldo web tampoco devolvió ítems, Mercado Libre está limitando el acceso desde este entorno."
            )

        if item_foco:
            cat_nombre_foco = obtener_nombre_categoria_meli(item_foco["category_id"])
            fact_item_foco = item_foco["price"] * item_foco["sold_quantity"]

            st.markdown(
                f"""
                <div class="mla-focus-box">
                    <div style="font-size: 11px; font-weight: 700; color: #0284c7; text-transform: uppercase;">🎯 Publicación Auditada Directamente ({item_foco['id']})</div>
                    <div style="font-size: 16px; font-weight: 800; color: #0f172a; margin: 3px 0;">{item_foco['title']}</div>
                    <div style="font-size: 12px; color: #475569;">
                        <b>Vendedor:</b> {item_foco['vendedor_name']} &nbsp;|&nbsp;
                        <b>Categoría:</b> {cat_nombre_foco} ({item_foco['category_id']}) &nbsp;|&nbsp;
                        <b>Catálogo:</b> {item_foco['catalog_product_id'] or 'Publicación Tradicional'}
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            k1, k2, k3, k4 = st.columns(4)
            with k1:
                st.markdown(
                    f"""<div class="kpi-card"><div class="kpi-label">Precio Actual (PVP)</div>
                    <div class="kpi-value" style="color: #0284c7;">{fm(item_foco['price'], 0)}</div></div>""",
                    unsafe_allow_html=True,
                )
            with k2:
                st.markdown(
                    f"""<div class="kpi-card"><div class="kpi-label">Stock Real Disponible</div>
                    <div class="kpi-value" style="color: {'#dc2626' if item_foco['stock'] <= 2 else '#059669'};">{item_foco['stock']:,} un.</div></div>""",
                    unsafe_allow_html=True,
                )
            with k3:
                st.markdown(
                    f"""<div class="kpi-card"><div class="kpi-label">Ventas Acumuladas</div>
                    <div class="kpi-value" style="color: #0f172a;">{item_foco['sold_quantity']:,} un.</div></div>""",
                    unsafe_allow_html=True,
                )
            with k4:
                st.markdown(
                    f"""<div class="kpi-card"><div class="kpi-label">Facturación Histórica Est.</div>
                    <div class="kpi-value" style="color: #059669;">{fm(fact_item_foco, 0)}</div></div>""",
                    unsafe_allow_html=True,
                )

            st.markdown("<div style='margin-top: 8px;'></div>", unsafe_allow_html=True)
            if item_foco.get("permalink"):
                st.link_button("🔗 Abrir esta publicación en Mercado Libre", item_foco["permalink"])
            st.markdown("<hr style='margin: 12px 0;'>", unsafe_allow_html=True)

        if items_mercado:
            df_mkt = pd.DataFrame(items_mercado)
            df_mkt["facturacion_estimada"] = df_mkt["price"] * df_mkt["sold_quantity"]

            quiebres = df_mkt[(df_mkt["stock"] > 0) & (df_mkt["stock"] <= 2)]
            if not quiebres.empty:
                st.markdown(
                    f"""
                    <div class="warning-stock">
                        🚨 <b>OPORTUNIDAD POR QUIEBRE DE STOCK:</b> Hay <b>{len(quiebres)} competidores directos</b> en este segmento con stock crítico (2 unidades o menos).
                    </div><br>
                    """,
                    unsafe_allow_html=True,
                )

            s1, s2, s3 = st.columns(3)
            with s1:
                st.metric("Precio Promedio del Segmento", f"${df_mkt['price'].mean():,.0f}")
            with s2:
                st.metric("Stock Total en Competencia", f"{int(df_mkt['stock'].sum()):,} un.")
            with s3:
                st.metric("Ventas Acumuladas del Nicho", f"{int(df_mkt['sold_quantity'].sum()):,} un.")

            st.subheader("🏆 Ranking de Competidores en el Mismo Nicho / Catálogo")
            df_ranking = df_mkt.sort_values(by=["sold_quantity", "price"], ascending=[False, True]).reset_index(drop=True)
            df_ranking.index += 1

            st.dataframe(
                df_ranking[["id", "vendedor_name", "title", "price", "stock", "sold_quantity", "facturacion_estimada", "permalink"]],
                column_config={
                    "id": "ID MLA",
                    "vendedor_name": "Vendedor",
                    "title": "Publicación",
                    "price": st.column_config.NumberColumn("Precio ($)", format=FMT_ARS0),
                    "stock": st.column_config.NumberColumn("Stock Real", format="%d"),
                    "sold_quantity": st.column_config.NumberColumn("Ventas Acum.", format="%d"),
                    "facturacion_estimada": st.column_config.NumberColumn("Facturación Est. ($)", format=FMT_ARS0),
                    "permalink": st.column_config.LinkColumn("Enlace", display_text="Ver 🔗"),
                },
                **S_DF,
            )
        elif not item_foco:
            df_parcial_mla = construir_tabla_datos_disponibles(
                query_str=query_mla_mkt,
                fuente="Radiografía MLA",
                item_foco=item_foco,
                items=items_mercado,
            )
            st.warning("⚠️ No se pudo leer el ítem completo; se muestra lo disponible:")
            st.dataframe(
                df_parcial_mla,
                column_config={
                    "Precio ($)": st.column_config.NumberColumn("Precio ($)", format=FMT_ARS2),
                    "Enlace": st.column_config.LinkColumn("Enlace", display_text="Abrir 🔗"),
                },
                hide_index=True,
                **S_DF,
            )

# ------------------------------------------------------------------------------
# SECCIÓN 3: MATRIZ DE ARTÍCULOS & COSTOS LOGÍSTICOS
# ------------------------------------------------------------------------------
elif tab_activa == 3:
    st.header("📦 Matriz de Artículos & Costos Logísticos Oficiales")
    st.caption("Visualización y auditoría de dimensiones, bultos y fletes por peso volumétrico.")

    matriz_actual = cargar_matriz_articulos_oficial()
    if matriz_actual is not None:
        st.success(f"✅ Matriz Logística cargada activamente ({len(matriz_actual)} artículos registrados).")
        st.caption("La columna 'Costo_Logistico_Estimado' usa un PVP de referencia de $208.000; el flete exacto se calcula con el PVP de cada simulación.")
        st.dataframe(matriz_actual, **S_DF)
    else:
        st.info("ℹ️ No hay matriz cargada. Podés cargar tu archivo Excel desde el 'Centro Unificado de Cargas' en el panel lateral.")

# ------------------------------------------------------------------------------
# SECCIÓN 4: ASISTENTE IA (PREGUNTAS & RECLAMOS)
# ------------------------------------------------------------------------------
elif tab_activa == 4:
    st.header("🤖 Asistente IA para Gestión de Preguntas & Reclamos")
    st.caption("Respuestas modelo para posventa y atención al cliente (plantilla fija, no usa un modelo de IA).")

    pregunta_user = st.text_input("Simular consulta de cliente (Ej: '¿Hacen envíos a Córdoba y cuánto pesa la caja?')")
    if pregunta_user:
        st.markdown(
            """
            <div class="ai-bubble">
                <b>💡 Respuesta Sugerida:</b><br><br>
                ¡Hola! Gracias por tu interés en nuestros productos. Hacemos envíos a todo el país mediante Mercado Envíos.<br>
                Te recordamos que los productos de múltiples bultos se embalan y despachan con protección reforzada para garantizar que lleguen en perfecto estado.<br>
                ¿Te podemos ayudar con las medidas o el armado de algún modelo en particular?
            </div>
            """,
            unsafe_allow_html=True,
        )

# ------------------------------------------------------------------------------
# SECCIÓN 5: PUBLICADOR A CATÁLOGO DEFINITIVO + EXTRACTOR UNIVERSAL
# ------------------------------------------------------------------------------
elif tab_activa == 5:
    st.header("🚀 Publicador a Catálogo Definitivo (Extractor Total + Auditor de Margen)")
    st.caption("Cloná una publicación por MLA / MLAU / URL / EAN (esté o no en Lista Gold) y verificá tu margen real antes de publicar.")

    for _k, _v in {
        "pub_family_name_dyn": "",
        "pub_cat_id_dyn": "MLA4765",
        "pub_catalog_id_dyn": "",
        "pub_brand_dyn": "",
        "pub_model_dyn": "",
        "pub_pvp_dyn": 0.0,
        "pub_altura_dyn": "",
        "pub_ancho_dyn": "",
        "pub_prof_dyn": "",
        "pub_peso_dyn": "",
        "pub_desc_dyn": "",
        "pub_video_dyn": "",
        "pub_costo_base_input": 0.0,
    }.items():
        st.session_state.setdefault(_k, _v)

    opciones_ean_gold_pub = extraer_opciones_ean_lista_gold()

    def actualizar_desde_selectbox_pub() -> None:
        sel = st.session_state.get("select_gold_dropdown_pub", "")
        if sel:
            for lbl, ean_v in opciones_ean_gold_pub:
                if lbl == sel:
                    st.session_state["q_builder"] = ean_v
                    break

    if opciones_ean_gold_pub:
        labels_gold_pub = [op[0] for op in opciones_ean_gold_pub]
        st.selectbox(
            "📋 Seleccionar Producto de la Lista Gold (Opcional)",
            labels_gold_pub,
            key="select_gold_dropdown_pub",
            on_change=actualizar_desde_selectbox_pub,
        )
        st.markdown("<hr style='margin: 10px 0;'>", unsafe_allow_html=True)

    c_b1, c_b2 = st.columns([3, 1])
    with c_b1:
        query_builder = st.text_input("Código MLA / MLAU / URL de Publicación / EAN o SKU para Extraer Datos", key="q_builder")
    with c_b2:
        st.write("")
        btn_armar_ficha = st.button("⚡ EXTRAER Y CARGAR", type="primary", key="btn_armar_ficha", **S_BTN)

    if btn_armar_ficha:
        if not query_builder.strip():
            st.warning("Ingresá un código, URL, EAN o SKU para extraer.")
        else:
            with st.spinner("Clonando datos, fotos y especificaciones de la publicación..."):
                datos_extraidos = extraer_ficha_completa_meli(query_builder, st.session_state["access_token"])
                st.session_state["datos_ficha_cache"] = datos_extraidos
                st.session_state["pub_family_name_dyn"] = datos_extraidos.get("family_name", "")
                st.session_state["pub_cat_id_dyn"] = datos_extraidos.get("cat_meli_id", "MLA4765")
                st.session_state["pub_catalog_id_dyn"] = datos_extraidos.get("cat_product_id", "")
                st.session_state["pub_brand_dyn"] = datos_extraidos.get("marca", "")
                st.session_state["pub_model_dyn"] = datos_extraidos.get("modelo", "")
                st.session_state["pub_pvp_dyn"] = float(datos_extraidos.get("pvp_sugerido", 0.0))
                st.session_state["pub_altura_dyn"] = datos_extraidos.get("alto", "")
                st.session_state["pub_ancho_dyn"] = datos_extraidos.get("ancho", "")
                st.session_state["pub_prof_dyn"] = datos_extraidos.get("prof", "")
                st.session_state["pub_peso_dyn"] = datos_extraidos.get("peso", "")
                st.session_state["pub_desc_dyn"] = datos_extraidos.get("descripcion", "")
                st.session_state["pub_video_dyn"] = datos_extraidos.get("video_id", "")
                st.session_state["pub_costo_base_input"] = float(datos_extraidos["costo_gold"]) if datos_extraidos.get("found_gold") else 0.0

    datos = st.session_state.get("datos_ficha_cache", {})
    urls_fotos_extraidas = datos.get("fotos", [])
    video_id_extraido = datos.get("video_id", "")
    etiqueta_precio_origen = datos.get("etiqueta_precio", "PVP Base")

    st.markdown("<hr style='margin: 10px 0;'>", unsafe_allow_html=True)
    if datos.get("exito_externo"):
        st.success(
            f"🌐 **Extracción Exitosa:** `{datos.get('family_name')}` | Catálogo: **`{datos.get('cat_product_id') or 'Sin ID Catálogo'}`** | "
            f"Fotos: **{len(urls_fotos_extraidas)}** | **{etiqueta_precio_origen}: {fm(datos.get('pvp_sugerido', 0))}**"
        )
    elif datos.get("found_gold"):
        st.success(f"🎯 **Datos Sincronizados (Lista Gold):** `{datos.get('desc_gold')}` | Costo: **{fm(datos.get('costo_gold', 0))}**")
    elif datos:
        msg_err = f" ({datos.get('error_api')})" if datos.get("error_api") else ""
        st.warning(f"⚠️ No se obtuvo respuesta directa para `{query_builder}`{msg_err}. Verificá el link/código y el token, o completá los campos manualmente.")
    else:
        st.info("ℹ️ Ingresá un código y apretá **EXTRAER Y CARGAR**, o completá los campos manualmente.")

    st.subheader("📦 Datos de Logística & Embalaje de la Caja")
    p_col1, p_col2, p_col3, p_col4 = st.columns(4)
    for col_obj, etiqueta, clave, color in [
        (p_col1, "Ancho de Caja", "pub_ancho_dyn", "#0284c7"),
        (p_col2, "Alto de Caja", "pub_altura_dyn", "#0284c7"),
        (p_col3, "Profundidad Caja", "pub_prof_dyn", "#0284c7"),
        (p_col4, "Peso Embalado", "pub_peso_dyn", "#059669"),
    ]:
        with col_obj:
            st.markdown(
                f"""<div class="kpi-card"><div class="kpi-label">{etiqueta}</div>
                <div class="kpi-value" style="font-size: 18px; color: {color};">{st.session_state.get(clave) or 'Sin dato'}</div></div>""",
                unsafe_allow_html=True,
            )

    if urls_fotos_extraidas or video_id_extraido:
        st.markdown("<hr style='margin: 10px 0;'>", unsafe_allow_html=True)
        st.subheader("🖼️ Multimedia Clonada de la Publicación")
        if urls_fotos_extraidas:
            st.caption(f"Se extrajeron {len(urls_fotos_extraidas)} imágenes.")
            cols_imgs = st.columns(min(len(urls_fotos_extraidas), 5))
            for idx_img, img_u in enumerate(urls_fotos_extraidas[:5]):
                with cols_imgs[idx_img]:
                    st.image(img_u, caption=f"Foto {idx_img+1}", **S_IMG)
            if len(urls_fotos_extraidas) > 5:
                cols_imgs2 = st.columns(min(len(urls_fotos_extraidas) - 5, 5))
                for idx_img, img_u in enumerate(urls_fotos_extraidas[5:10]):
                    with cols_imgs2[idx_img]:
                        st.image(img_u, caption=f"Foto {idx_img+6}", **S_IMG)
        if video_id_extraido:
            st.info(f"🎬 **Video de YouTube detectado y vinculado:** `https://www.youtube.com/watch?v={video_id_extraido}`")

    st.markdown("<hr style='margin: 10px 0;'>", unsafe_allow_html=True)

    f_col1, f_col2 = st.columns(2)
    with f_col1:
        pub_family_name = st.text_input("🏷️ Nombre de Familia / Título (máx 60 car.)", max_chars=60, key="pub_family_name_dyn")

        cat_actual_code = str(st.session_state.get("pub_cat_id_dyn", "MLA4765")).strip()
        nombre_cat_actual = obtener_nombre_categoria_meli(cat_actual_code)
        st.markdown(f"📂 **Categoría Actual:** <span style='color: #0284c7; font-weight: 700;'>{nombre_cat_actual}</span>", unsafe_allow_html=True)

        sugerencias_cat = predecir_categorias_meli(pub_family_name)
        if sugerencias_cat:
            opciones_sug = ["(Mantener categoría actual)"] + [f"{ruta} ({cid})" for cid, ruta in sugerencias_cat]
            sel_sug = st.selectbox("🔄 Cambiar categoría por sugerencia oficial de MeLi (Opcional):", opciones_sug, key="sel_sug_cat_opt")
            if sel_sug != "(Mantener categoría actual)":
                nuevo_cid = sel_sug.split("(")[-1].replace(")", "").strip()
                if nuevo_cid != cat_actual_code:
                    st.session_state["pub_cat_id_dyn"] = nuevo_cid
                    st.rerun()

        pub_cat_id = st.text_input("ID Categoría MeLi (category_id - Editable)", key="pub_cat_id_dyn")
        pub_catalog_id = st.text_input("🎯 Catalog Product ID (Dejar vacío si es publicación tradicional)", key="pub_catalog_id_dyn")
        pub_brand = st.text_input("🏢 Marca (BRAND)", key="pub_brand_dyn")

        archivos_imagenes_subidos = st.file_uploader(
            "🖼️ Reemplazar/Subir Fotos Propias (Opcional, hasta 10 JPG/PNG)",
            type=["jpg", "jpeg", "png"],
            accept_multiple_files=True,
            key="uploader_imgs_pub_multi",
        )
        if archivos_imagenes_subidos:
            st.info(f"📁 Usando tus {min(len(archivos_imagenes_subidos), 10)} imágenes subidas manualmente.")
        elif urls_fotos_extraidas:
            st.success(f"✅ Se enviarán las {len(urls_fotos_extraidas)} fotos clonadas de la publicación.")

        pub_video_id = st.text_input("🎬 ID de YouTube (Clonado o Editable)", key="pub_video_dyn")

    with f_col2:
        pub_model = st.text_input("📌 Modelo (MODEL)", key="pub_model_dyn")
        pub_pvp = st.number_input(f"💲 Precio de Venta ($ ARS) — [{etiqueta_precio_origen}]", min_value=0.0, step=500.0, key="pub_pvp_dyn")
        pub_stock_qty = st.number_input("📊 Stock Disponible", min_value=0, value=10, step=1, key="pub_stock_dyn")
        pub_type = st.selectbox("💳 Tipo de Publicación", list(st.session_state["tasas_cuotas"].keys()), index=0, key="pub_type_dyn")

        c_dim1, c_dim2 = st.columns(2)
        with c_dim1:
            pub_altura = st.text_input("Altura Paquete / Caja", key="pub_altura_dyn")
            pub_ancho = st.text_input("Ancho Paquete / Caja", key="pub_ancho_dyn")
        with c_dim2:
            pub_prof = st.text_input("Profundidad Paquete / Caja", key="pub_prof_dyn")
            pub_peso_embalado = st.text_input("Peso Paquete / Caja", key="pub_peso_dyn")

        pub_ensamblado = st.selectbox("Requiere ensamblado", ["Sí", "No"], index=0, key="pub_ensamblado_dyn")
        pub_usa_family = st.checkbox(
            "Usar family_name en lugar de title (categorías con 'User Products')",
            value=False,
            key="pub_usa_family_dyn",
            help="Si MeLi rechaza el título al publicar, activá esta opción. Con Catalog Product ID se usa family_name siempre.",
        )

    st.markdown("<hr style='margin: 10px 0;'>", unsafe_allow_html=True)
    st.subheader("💡 Auditoría de Margen en Vivo (Decisión de Publicación)")

    if datos.get("found_matriz"):
        _, costo_envio_auto, _, peso_tot_m, _, cant_cajas_m, _ = buscar_datos_en_matriz(query_builder, pub_pvp)
        detalle_flete_txt = f"Calculado desde Matriz Logística ({cant_cajas_m} bulto/s · {peso_tot_m:.1f} kg facturables)"
    else:
        costo_envio_auto, peso_fact_calc, peso_vol_calc, tiene_embalaje = calcular_flete_desde_embalaje(
            pub_altura, pub_ancho, pub_prof, pub_peso_embalado, pub_pvp
        )
        if tiene_embalaje:
            detalle_flete_txt = f"Calculado desde embalaje ({peso_fact_calc:.1f} kg facturables · Vol: {peso_vol_calc:.1f} kg)"
        else:
            detalle_flete_txt = "Sin datos de embalaje en publicación/Matriz (Flete = $0)"

    costo_producto_manual = st.number_input(
        "🏷️ Costo del Producto ($ ARS) — [Único dato manual para evaluar rentabilidad]",
        min_value=0.0,
        step=500.0,
        key="pub_costo_base_input",
        help="Ingresá tu costo neto del artículo. El envío, comisiones e impuestos se calculan automáticamente.",
    )

    info_tasa = st.session_state["tasas_cuotas"][pub_type]
    comision_pct = info_tasa["comision_base"] + info_tasa["tasa_finan"]
    iva_pct_efectivo = tasa_iva_sobre_pvp()

    m_comision = pub_pvp * comision_pct
    m_iibb = pub_pvp * ALICUOTA_IIBB
    m_iva = pub_pvp * iva_pct_efectivo
    total_impuestos_deducciones = m_comision + m_iibb + m_iva + costo_envio_auto

    ganancia_neta_pub = pub_pvp - total_impuestos_deducciones - costo_producto_manual
    margen_neto_pct = (ganancia_neta_pub / pub_pvp) * 100.0 if pub_pvp > 0 else 0.0

    col_m1, col_m2, col_m3 = st.columns(3)
    with col_m1:
        st.markdown(
            f"""
            <div class="kpi-card">
                <div class="kpi-label">Envío Calculado (Embalaje)</div>
                <div class="kpi-value" style="color: #0284c7; font-size: 18px;">{fm(costo_envio_auto)}</div>
                <div style="font-size: 10px; color: #64748b; margin-top: 1px;">{detalle_flete_txt}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with col_m2:
        st.markdown(
            f"""
            <div class="kpi-card">
                <div class="kpi-label">Deducciones Totales (Comis. + Taxes + Flete)</div>
                <div class="kpi-value" style="color: #e11d48; font-size: 18px;">{fm(total_impuestos_deducciones)}</div>
                <div style="font-size: 10px; color: #64748b; margin-top: 1px;">Comis. {comision_pct*100:.1f}% + IIBB {ALICUOTA_IIBB*100:.1f}% + IVA {iva_pct_efectivo*100:.1f}% + Envío</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with col_m3:
        st.markdown(
            f"""
            <div class="kpi-card">
                <div class="kpi-label">Neto Libre a Bolsillo</div>
                <div class="kpi-value" style="color: {'#059669' if ganancia_neta_pub > 0 else '#dc2626'}; font-size: 18px;">{fm(ganancia_neta_pub)} ({margen_neto_pct:.1f}%)</div>
                <div style="font-size: 10px; color: #64748b; margin-top: 1px;">PVP {fm(pub_pvp, 0)} - Deducciones - Costo</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.markdown("<div style='margin-top: 8px;'></div>", unsafe_allow_html=True)
    if costo_producto_manual <= 0:
        st.info("ℹ️ **Ingresá el Costo del Producto ($ ARS)** arriba para verificar al instante si la publicación da positiva o negativa en margen.")
    elif ganancia_neta_pub > 0:
        st.markdown(
            f"""<div class="card-viable">🟢 <b>PUBLICACIÓN POSITIVA EN MARGEN (RENTABLE):</b><br>
            Deja una ganancia neta de <b>{fm(ganancia_neta_pub)} ({margen_neto_pct:.1f}%)</b> libre a bolsillo.</div>""",
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            f"""<div class="card-noviable">🔴 <b>PUBLICACIÓN NEGATIVA EN MARGEN (PÉRDIDA):</b><br>
            Genera una pérdida neta de <b>{fm(ganancia_neta_pub)} ({margen_neto_pct:.1f}%)</b>. No conviene publicarla a este precio/costo.</div>""",
            unsafe_allow_html=True,
        )

    st.markdown("<hr style='margin: 10px 0;'>", unsafe_allow_html=True)
    pub_descripcion = st.text_area("📝 Descripción de la Publicación (Clonada o Editable)", height=120, key="pub_desc_dyn")

    st.markdown("<div style='margin-top: 8px;'></div>", unsafe_allow_html=True)
    confirmar_pub = st.checkbox("✅ Revisé los datos y confirmo que quiero publicar en Mercado Libre", key="chk_confirmar_pub")
    if st.button("🚀 PUBLICAR EN MERCADO LIBRE", type="primary", key="btn_publicar", **S_BTN):
        if not confirmar_pub:
            st.error("❌ Marcá la casilla de confirmación antes de publicar.")
        elif not st.session_state["access_token"]:
            st.error("❌ Se requiere un Access Token activo en la barra lateral para publicar.")
        elif not str(pub_cat_id).strip():
            st.error("❌ Se requiere un ID de Categoría válido.")
        elif not str(pub_family_name).strip():
            st.error("❌ Se requiere un título / nombre de familia.")
        elif pub_pvp <= 0:
            st.error("❌ El precio de venta debe ser mayor a cero.")
        else:
            access_token_clean = st.session_state["access_token"].strip()
            pictures_payload: List[Dict[str, str]] = []

            if archivos_imagenes_subidos:
                with st.spinner(f"Subiendo {min(len(archivos_imagenes_subidos), 10)} imágenes propias a Mercado Libre..."):
                    for img_file in archivos_imagenes_subidos[:10]:
                        try:
                            headers_img = {"Authorization": f"Bearer {access_token_clean}"}
                            files_data = {"file": (img_file.name, img_file.getvalue(), img_file.type)}
                            res_img = requests.post("https://api.mercadolibre.com/pictures/items/upload", headers=headers_img, files=files_data, timeout=15)
                            if res_img.status_code in [200, 201]:
                                pic_id = res_img.json().get("id")
                                if pic_id:
                                    pictures_payload.append({"id": pic_id})
                        except Exception:
                            pass

            if not pictures_payload and urls_fotos_extraidas:
                pictures_payload = [{"source": u} for u in urls_fotos_extraidas[:10]]

            if not pictures_payload:
                st.error("❌ No hay fotos para publicar. Subí tus propias imágenes o extraé una publicación con fotos.")
            else:
                tipo_list_clean = "gold_special" if "Clásica" in pub_type else "gold_pro"

                payload_post: Dict[str, Any] = {
                    "category_id": str(pub_cat_id).strip(),
                    "price": float(pub_pvp),
                    "currency_id": "ARS",
                    "available_quantity": int(pub_stock_qty),
                    "buying_mode": "buy_it_now",
                    "listing_type_id": tipo_list_clean,
                    "condition": "new",
                    "channels": ["marketplace"],
                    "pictures": pictures_payload,
                    "sale_terms": [{"id": "WARRANTY_TIME", "value_name": "90 días"}],
                    "shipping": {"mode": "me2", "local_pick_up": False, "free_shipping": False},
                    "attributes": [
                        {"id": "BRAND", "value_name": str(pub_brand).strip() or "Genérica"},
                        {"id": "MODEL", "value_name": str(pub_model).strip() or "Standard"},
                        {"id": "REQUIRES_ASSEMBLY", "value_name": pub_ensamblado.strip()},
                        {"id": "INCLUDES_ASSEMBLY_MANUAL", "value_name": "Sí"},
                    ],
                }

                if str(pub_catalog_id).strip():
                    payload_post["catalog_product_id"] = str(pub_catalog_id).strip()
                    payload_post["catalog_listing"] = True
                    payload_post["family_name"] = str(pub_family_name).strip()
                elif pub_usa_family:
                    payload_post["family_name"] = str(pub_family_name).strip()
                else:
                    payload_post["title"] = str(pub_family_name).strip()

                if str(pub_altura).strip():
                    payload_post["attributes"].append({"id": "HEIGHT", "value_name": str(pub_altura).strip()})
                if str(pub_ancho).strip():
                    payload_post["attributes"].append({"id": "WIDTH", "value_name": str(pub_ancho).strip()})
                if str(pub_prof).strip():
                    payload_post["attributes"].append({"id": "DEPTH", "value_name": str(pub_prof).strip()})
                if str(pub_video_id).strip():
                    payload_post["video_id"] = str(pub_video_id).strip()

                headers_post = {"Authorization": f"Bearer {access_token_clean}", "Content-Type": "application/json"}

                try:
                    with st.spinner("Enviando publicación a Mercado Libre..."):
                        res_api = requests.post("https://api.mercadolibre.com/items", json=payload_post, headers=headers_post, timeout=12)
                        if res_api.status_code in [200, 201]:
                            data_created = res_api.json()
                            item_id = data_created.get("id")
                            permalink = data_created.get("permalink")

                            if item_id and str(pub_descripcion).strip():
                                try:
                                    requests.post(
                                        f"https://api.mercadolibre.com/items/{item_id}/description",
                                        json={"plain_text": str(pub_descripcion).strip()},
                                        headers=headers_post,
                                        timeout=8,
                                    )
                                except Exception:
                                    pass

                            st.success(f"🎉 ¡Publicación exitosa! ID Item: **{item_id}**")
                            if permalink:
                                st.markdown(f"🔗 [Ver Publicación en Mercado Libre]({permalink})")
                        else:
                            err_resp = res_api.json() if res_api.content else {}
                            st.error(f"Error API MeLi ({res_api.status_code}): {err_resp.get('message', res_api.text)}")
                            if "cause" in err_resp:
                                st.write("📋 Detalle técnico retornado por la API:", err_resp.get("cause"))
                except Exception as e:
                    st.error(f"Error de conexión: {e}")

# ------------------------------------------------------------------------------
# SECCIÓN 6: MODO DEFENSIVO & REPRICING DE TUS PUBLICACIONES
# ------------------------------------------------------------------------------
elif tab_activa == 6:
    st.header("🛡️ Modo Defensivo & Repricing de Tus Publicaciones")
    st.caption("Auditoría de tus publicaciones activas contra tu costo real (Lista Gold por SKU/EAN) y cálculo del piso anti-pérdida.")

    token_defensivo = st.session_state["access_token"]
    if not token_defensivo:
        st.warning("⚠️ Para usar el Modo Defensivo conectá tu cuenta de Mercado Libre en la barra lateral con un Access Token válido.")
    else:
        user_id_activo = st.session_state["user_info"].get("id")
        if not user_id_activo:
            me_res = http_get_con_reintentos("https://api.mercadolibre.com/users/me", headers=get_meli_headers(token_defensivo), timeout=5)
            if me_res is not None and me_res.status_code == 200:
                user_id_activo = me_res.json().get("id")

        col_def1, col_def2 = st.columns([3, 1])
        with col_def1:
            st.info(
                "ℹ️ Se cruza cada publicación con tu Lista Gold usando el **SKU del vendedor o el EAN/GTIN** de la publicación. "
                "Si no hay match, el costo es una estimación (45% del precio) y la fila se marca como **sin costo real**."
            )
        with col_def2:
            btn_escanear_mis_pubs = st.button("🛡️ ESCANEAR MIS PUBLICACIONES", type="primary", key="btn_escanear", **S_BTN)

        MAX_PUBS_ESCANEO = 500

        if btn_escanear_mis_pubs:
            with st.spinner("Obteniendo tus publicaciones activas desde la API de Mercado Libre..."):
                my_ids: List[str] = []
                offset = 0
                error_scan = ""
                while offset < MAX_PUBS_ESCANEO:
                    res_my = http_get_con_reintentos(
                        f"https://api.mercadolibre.com/users/{user_id_activo}/items/search?status=active&limit=50&offset={offset}",
                        headers=get_meli_headers(st.session_state["access_token"]),
                        timeout=10,
                    )
                    if res_my is None or res_my.status_code != 200:
                        error_scan = f"HTTP {res_my.status_code}" if res_my is not None else "error de conexión"
                        break
                    j_my = res_my.json()
                    page_ids = j_my.get("results", []) or []
                    my_ids.extend(page_ids)
                    total_my = int((j_my.get("paging") or {}).get("total", 0) or 0)
                    offset += 50
                    if not page_ids or offset >= total_my:
                        break

                if error_scan and not my_ids:
                    st.error(f"Error al obtener tus publicaciones ({error_scan}).")
                else:
                    mis_items_detalles: List[Dict[str, Any]] = []
                    for i in range(0, len(my_ids), 20):
                        chunk_ids = ",".join(my_ids[i : i + 20])
                        multi_res = http_get_con_reintentos(
                            f"https://api.mercadolibre.com/items?ids={chunk_ids}",
                            headers=get_meli_headers(st.session_state["access_token"]),
                            timeout=8,
                        )
                        if multi_res is not None and multi_res.status_code == 200:
                            for entry in multi_res.json():
                                if entry.get("code") == 200:
                                    b = entry.get("body", {})
                                    attrs = {a.get("id"): a.get("value_name") for a in (b.get("attributes") or []) if isinstance(a, dict)}
                                    claves: List[str] = []
                                    for cand in [b.get("seller_custom_field"), attrs.get("SELLER_SKU"), attrs.get("GTIN"), attrs.get("EAN")]:
                                        if cand:
                                            for parte in str(cand).split(","):
                                                if parte.strip():
                                                    claves.append(parte.strip())
                                    mis_items_detalles.append(
                                        {
                                            "id": b.get("id"),
                                            "title": b.get("title"),
                                            "price": float(b.get("price", 0.0)),
                                            "stock": int(b.get("available_quantity", 0)),
                                            "permalink": construir_url_canonica_meli(b.get("id"), b.get("permalink", ""), b.get("catalog_product_id", "")),
                                            "claves": claves,
                                        }
                                    )
                    st.session_state["mis_pubs_cache"] = mis_items_detalles
                    if error_scan:
                        st.warning(f"Se obtuvieron {len(my_ids)} publicaciones; la paginación se cortó por {error_scan}.")
                    if len(my_ids) >= MAX_PUBS_ESCANEO:
                        st.warning(f"Se auditaron las primeras {MAX_PUBS_ESCANEO} publicaciones.")

        mis_pubs = st.session_state.get("mis_pubs_cache", [])
        if mis_pubs:
            st.success(f"✅ Se encontraron **{len(mis_pubs)} publicaciones activas** en tu cuenta.")

            com_base_def = st.session_state["tasas_cuotas"]["1 Pago / Clásica"]["comision_base"]
            factor_neto_def = 1.0 - com_base_def - ALICUOTA_IIBB - tasa_iva_sobre_pvp()

            auditoria_rows: List[Dict[str, Any]] = []
            for pub in mis_pubs:
                p_actual = pub["price"]

                found_g, costo_g = False, 0.0
                for clave in pub.get("claves", []):
                    found_g, costo_g, _, _ = buscar_costo_y_titulo_en_lista_gold(clave)
                    if found_g:
                        break
                costo_real = found_g and costo_g > 0
                if not costo_real:
                    costo_g = p_actual * 0.45

                found_mat, costo_env_p = False, 25000.0
                for clave in pub.get("claves", []):
                    found_mat, costo_env_p, _, _, _, _, _ = buscar_datos_en_matriz(clave, p_actual)
                    if found_mat:
                        break
                if not found_mat:
                    costo_env_p = 25000.0

                piso_minimo_recomendado = round((costo_g + costo_env_p) / factor_neto_def, 2) if factor_neto_def > 0 else 0.0

                if not costo_real:
                    estado_alerta = "⚪ Sin costo real (estimado)"
                elif p_actual < piso_minimo_recomendado:
                    estado_alerta = "🔴 VENDIENDO A PÉRDIDA"
                elif p_actual < (piso_minimo_recomendado * 1.1):
                    estado_alerta = "🟡 Margen Crítico"
                else:
                    estado_alerta = "🟢 Margen Saludable"

                auditoria_rows.append(
                    {
                        "ID": pub["id"],
                        "Título": pub["title"],
                        "Precio Actual ($)": p_actual,
                        "Costo ($)": costo_g,
                        "Origen costo": "Lista Gold" if costo_real else "Estimado 45%",
                        "Flete Est. ($)": costo_env_p,
                        "Piso Mínimo ($)": piso_minimo_recomendado,
                        "Estado": estado_alerta,
                        "Enlace": pub["permalink"],
                    }
                )

            df_audit = pd.DataFrame(auditoria_rows)
            sin_costo = int((df_audit["Origen costo"] != "Lista Gold").sum())
            if sin_costo:
                st.warning(f"{sin_costo} de {len(df_audit)} publicaciones no tienen costo real en la Lista Gold (falta SKU/EAN en la publicación o en la lista). Sus estados no son confiables.")

            st.subheader("📋 Auditoría Defensiva de Tus Publicaciones en Vivo")
            st.dataframe(
                df_audit[["ID", "Título", "Precio Actual ($)", "Costo ($)", "Origen costo", "Piso Mínimo ($)", "Estado", "Enlace"]],
                column_config={
                    "Precio Actual ($)": st.column_config.NumberColumn(format=FMT_ARS2),
                    "Costo ($)": st.column_config.NumberColumn(format=FMT_ARS2),
                    "Piso Mínimo ($)": st.column_config.NumberColumn(format=FMT_ARS2),
                    "Enlace": st.column_config.LinkColumn("Ver en MeLi", display_text="Ir 🔗"),
                },
                hide_index=True,
                **S_DF,
            )

            st.download_button(
                "⬇️ Exportar Auditoría Defensiva (.xlsx)",
                data=dataframe_a_excel_bytes(df_audit, sheet_name="Auditoria_Defensiva"),
                file_name="auditoria_defensiva_meli.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )

            st.markdown("<hr style='margin: 10px 0;'>", unsafe_allow_html=True)
            st.subheader("⚡ Ajuste de precio de una publicación")

            pub_a_editar = st.selectbox(
                "Seleccioná la publicación que querés ajustar de precio:",
                [f"{row['ID']} - {str(row['Título'])[:45]} (Actual: ${row['Precio Actual ($)']:,.0f})" for row in auditoria_rows],
            )

            if pub_a_editar:
                selected_id = pub_a_editar.split(" - ")[0]
                matched_row = next((r for r in auditoria_rows if r["ID"] == selected_id), None)

                if matched_row:
                    c_ed1, c_ed2, c_ed3 = st.columns(3)
                    with c_ed1:
                        st.metric("Precio Actual en MeLi", f"${matched_row['Precio Actual ($)']:,.2f}")
                    with c_ed2:
                        st.metric("Piso Mínimo Seguro (Break-Even)", f"${matched_row['Piso Mínimo ($)']:,.2f}")
                    with c_ed3:
                        nuevo_precio_input = st.number_input(
                            "Nuevo Precio ($)",
                            min_value=0.0,
                            value=float(matched_row["Precio Actual ($)"]),
                            step=500.0,
                            key=f"nuevo_precio_{selected_id}",
                        )

                    if nuevo_precio_input < float(matched_row["Piso Mínimo ($)"]):
                        st.warning("⚠️ El nuevo precio queda por debajo del piso mínimo estimado: venderías a pérdida.")

                    confirmar_precio = st.checkbox("Confirmo el cambio de precio en Mercado Libre", key=f"chk_conf_precio_{selected_id}")
                    if st.button("🛡️ APLICAR CAMBIO DE PRECIO EN MERCADO LIBRE", type="primary", key="btn_aplicar_precio"):
                        if not confirmar_precio:
                            st.error("Marcá la casilla de confirmación para aplicar el cambio.")
                        else:
                            try:
                                headers_put = {"Authorization": f"Bearer {st.session_state['access_token']}", "Content-Type": "application/json"}
                                res_put = requests.put(
                                    f"https://api.mercadolibre.com/items/{selected_id}",
                                    json={"price": float(nuevo_precio_input)},
                                    headers=headers_put,
                                    timeout=10,
                                )
                                if res_put.status_code == 200:
                                    st.success(f"🎉 Precio actualizado en Mercado Libre para el ítem {selected_id}: ${nuevo_precio_input:,.2f}")
                                else:
                                    err_json = res_put.json() if res_put.content else {}
                                    st.error(f"Error al actualizar precio en MeLi: {err_json.get('message', res_put.text)}")
                            except Exception as e:
                                st.error(f"Error de red: {e}")
        elif "mis_pubs_cache" in st.session_state:
            st.info("ℹ️ No se detectaron publicaciones activas en esta cuenta o el token no tiene permisos de lectura de ítems.")

# ------------------------------------------------------------------------------
# SECCIÓN 7: COTIZADOR & COMPLETADOR MASIVO DE MATRIZ (.XLSX)
# ------------------------------------------------------------------------------
elif tab_activa == 7:
    st.header("📥 Cotizador & Completador Masivo de Matriz (.xlsx)")
    st.caption(
        "Completa subcategoria, PVG GANADOR (BuyBox), PVP 2, PVP en 3/6/9/12 pagos, LINK, VENDEDOR GANADOR, TIPO ENVIO y COSTO ENVIO. "
        "Si la API no devuelve ofertas, puede estimar el PVP desde Lista Gold. Se procesa por tandas y el avance se conserva."
    )

    archivo_matriz_cot = st.file_uploader(
        "📁 Subí tu archivo de matriz (.xlsx)",
        type=["xlsx"],
        key="uploader_matriz_cotizador_tab7",
        help="Admite 'Matriz Articulos Gemini - COTIZADOR PVP.xlsx' u otro Excel con las mismas columnas.",
    )

    if archivo_matriz_cot is not None:
        xls_c = pd.ExcelFile(archivo_matriz_cot)
        hoja_c = st.selectbox("📄 Seleccioná la hoja a procesar", xls_c.sheet_names, index=0, key="sel_hoja_cot_tab7")
        df_base_c = xls_c.parse(hoja_c)

        st.markdown(f"**Filas detectadas:** `{len(df_base_c)}` | **Columnas:** `{len(df_base_c.columns)}`")

        c_o1, c_o2, c_o3, c_o4 = st.columns(4)
        with c_o1:
            fila_ini = st.number_input("Fila inicial (0 = primera)", min_value=0, max_value=max(len(df_base_c) - 1, 0), value=0, step=10, key="num_fila_ini_cot_tab7")
        with c_o2:
            max_filas_c = st.number_input("Cantidad de filas (0 = hasta el final)", min_value=0, max_value=len(df_base_c), value=0, step=10, key="num_max_filas_cot_tab7")
        with c_o3:
            pausa_c = st.slider("Pausa entre consultas (seg)", min_value=0.05, max_value=1.5, value=0.25, step=0.05, key="slider_pausa_cot_tab7")
        with c_o4:
            calc_envio_c = st.checkbox("Calcular COSTO ENVIO por peso/PVP", value=True, key="chk_costo_envio_cot_tab7")

        c_r1, c_r2, c_r3, c_r4 = st.columns(4)
        with c_r1:
            usar_fallback_pvp = st.checkbox("Respaldo PVP si MeLi no devuelve ofertas", value=True, key="chk_fallback_pvp_tab7")
        with c_r2:
            mult_respaldo_pvp = st.number_input("Multiplicador sobre Costo Gold (respaldo)", min_value=1.1, max_value=5.0, value=2.0, step=0.1, key="num_mult_respaldo_tab7")
        with c_r3:
            completar_subcat_api = st.checkbox("Completar subcategoria si está vacía", value=True, key="chk_subcat_api_tab7")
        with c_r4:
            continuar_previo = st.checkbox("Continuar sobre resultados anteriores", value=True, key="chk_continuar_tab7")

        firma_actual = (archivo_matriz_cot.name, hoja_c, len(df_base_c))

        if st.button("🚀 COMPLETAR MATRIZ DESDE MELI", type="primary", key="btn_run_cot_tab7", **S_BTN):
            if (
                continuar_previo
                and st.session_state.get("df_matriz_completada_v196") is not None
                and st.session_state.get("firma_matriz_v196") == firma_actual
            ):
                df_out = st.session_state["df_matriz_completada_v196"].copy()
            else:
                df_out = df_base_c.copy()

            cols_salida = [
                "subcategoria", "PVG GANADOR", "PVP 2", "PVP 3 PAGOS", "PVP 6 PAGOS", "PVP 9 PAGOS",
                "PVP 12 PAGOS", "LINK", "VENDEDOR GANADOR", "TIPO ENVIO", "COSTO ENVIO", "ESTADO_COTIZADOR",
            ]
            for col_obj in cols_salida:
                if col_obj not in df_out.columns:
                    df_out[col_obj] = np.nan
                df_out[col_obj] = df_out[col_obj].astype("object")

            headers_c = get_meli_headers(st.session_state["access_token"])
            inicio = int(fila_ini)
            fin = len(df_out) if max_filas_c == 0 else min(inicio + int(max_filas_c), len(df_out))
            total_proc = max(fin - inicio, 0)
            pausa_efectiva_c = max(float(pausa_c), 0.20) if total_proc > 25 else float(pausa_c)

            barra_c = st.progress(0)
            estado_c = st.empty()
            resumen_c = {"api_ok": 0, "respaldo_ok": 0, "sin_datos": 0, "bloqueo_403": 0}

            for n, idx in enumerate(range(inicio, fin)):
                row = df_out.iloc[idx]
                art_val = str(row.get("Articulo", "") or "").strip()
                ean_limpio = normalizar_ean_matriz(row.get("ean", ""))
                desc = str(row.get("Descripcion", "") or "").strip()
                peso_fact = calcular_peso_facturable_fila_matriz(row)

                estado_c.text(f"Procesando fila {n + 1}/{total_proc} (fila {idx}) — Art: {art_val} | EAN: {ean_limpio or 'S/D'}")

                pvg_ganador = np.nan
                pvp_2 = np.nan
                pvp_3 = np.nan
                pvp_6 = np.nan
                pvp_9 = np.nan
                pvp_12 = np.nan
                link_ganador = ""
                vendedor_ganador = ""
                tipo_envio = ""
                estado_fila = "SIN_DATOS"
                estado_api = "SIN_CONSULTA"
                ofertas: List[Dict[str, Any]] = []
                buybox: Optional[Dict[str, Any]] = None

                if ean_limpio or desc:
                    ofertas, estado_api, buybox = consultar_ofertas_ean_para_matriz(ean_limpio, desc, headers_c)
                    if estado_api.startswith("BLOQUEO"):
                        resumen_c["bloqueo_403"] += 1

                    ganador = buybox or (ofertas[0] if ofertas else None)
                    if ganador:
                        pvg_ganador = float(ganador["price"])
                        link_ganador = ganador.get("permalink") or construir_url_canonica_meli(ganador.get("item_id", ""), "", ganador.get("catalog_id", ""))
                        tipo_envio = mapear_tipo_envio_meli(ganador.get("logistic_type", ""), bool(ganador.get("free_shipping", False)))
                        vendedor_ganador = resolver_vendedor_nickname_oficial(ganador.get("seller_id"), st.session_state["access_token"])
                        otros = [o for o in ofertas if o.get("item_id") != ganador.get("item_id")]
                        if otros:
                            pvp_2 = float(otros[0]["price"])

                        ofertas_calc = ofertas if ofertas else [ganador]
                        pvp_3 = calcular_pvp_en_cuotas(pvg_ganador, 3, ofertas_calc)
                        pvp_6 = calcular_pvp_en_cuotas(pvg_ganador, 6, ofertas_calc)
                        pvp_9 = calcular_pvp_en_cuotas(pvg_ganador, 9, ofertas_calc)
                        pvp_12 = calcular_pvp_en_cuotas(pvg_ganador, 12, ofertas_calc)
                        if buybox and not ofertas:
                            estado_fila = "BUYBOX_CATALOGO (sin lista de ofertas)"
                        else:
                            estado_fila = estado_api + (" +BUYBOX" if buybox else "")
                        resumen_c["api_ok"] += 1

                if pd.isna(pvg_ganador):
                    if usar_fallback_pvp:
                        clave_gold = ean_limpio or art_val or desc
                        found_g, costo_g, _, _ = buscar_costo_y_titulo_en_lista_gold(clave_gold)
                        if found_g and costo_g > 0:
                            pvg_ganador = round(costo_g * float(mult_respaldo_pvp), 2)
                            pvp_2 = pvg_ganador
                            pvp_3 = calcular_pvp_en_cuotas(pvg_ganador, 3, [])
                            pvp_6 = calcular_pvp_en_cuotas(pvg_ganador, 6, [])
                            pvp_9 = calcular_pvp_en_cuotas(pvg_ganador, 9, [])
                            pvp_12 = calcular_pvp_en_cuotas(pvg_ganador, 12, [])
                            vendedor_ganador = "Estimado Lista Gold"
                            tipo_envio = "ME2"
                            estado_fila = "RESPALDO_GOLD"
                            resumen_c["respaldo_ok"] += 1
                        else:
                            resumen_c["sin_datos"] += 1
                            estado_fila = estado_api if estado_api.startswith("BLOQUEO") else "SIN_OFERTAS_MELI"
                    else:
                        resumen_c["sin_datos"] += 1
                        estado_fila = estado_api if estado_api.startswith("BLOQUEO") else "SIN_OFERTAS_MELI"

                subcat_prev = row.get("subcategoria", None)
                subcat_vacia = pd.isna(subcat_prev) or str(subcat_prev).strip() in ("", "None", "nan")
                if completar_subcat_api and subcat_vacia:
                    cat_pred = ""
                    if ofertas and ofertas[0].get("catalog_id"):
                        cat_pred = str(ofertas[0].get("catalog_id"))
                    elif desc:
                        preds = predecir_categorias_meli(desc)
                        if preds:
                            cat_pred = f"{preds[0][0]} - {preds[0][1]}"
                    if cat_pred:
                        df_out.at[idx, "subcategoria"] = cat_pred

                if pd.notna(pvg_ganador):
                    df_out.at[idx, "PVG GANADOR"] = pvg_ganador
                if pd.notna(pvp_2):
                    df_out.at[idx, "PVP 2"] = pvp_2
                if pd.notna(pvp_3):
                    df_out.at[idx, "PVP 3 PAGOS"] = pvp_3
                if pd.notna(pvp_6):
                    df_out.at[idx, "PVP 6 PAGOS"] = pvp_6
                if pd.notna(pvp_9):
                    df_out.at[idx, "PVP 9 PAGOS"] = pvp_9
                if pd.notna(pvp_12):
                    df_out.at[idx, "PVP 12 PAGOS"] = pvp_12
                if link_ganador:
                    df_out.at[idx, "LINK"] = link_ganador
                if vendedor_ganador:
                    df_out.at[idx, "VENDEDOR GANADOR"] = vendedor_ganador
                if tipo_envio:
                    df_out.at[idx, "TIPO ENVIO"] = tipo_envio
                df_out.at[idx, "ESTADO_COTIZADOR"] = estado_fila

                if calc_envio_c:
                    pvp_ref = float(pvg_ganador) if pd.notna(pvg_ganador) else 208000.0
                    df_out.at[idx, "COSTO ENVIO"] = calcular_costo_envio_por_peso_facturable(peso_fact, pvp_ref)

                if (n + 1) % 10 == 0:
                    st.session_state["df_matriz_completada_v196"] = df_out
                    st.session_state["firma_matriz_v196"] = firma_actual
                    st.session_state["hoja_matriz_completada_v196"] = hoja_c

                barra_c.progress((n + 1) / max(total_proc, 1))
                if (n + 1) < total_proc and pausa_efectiva_c > 0:
                    time.sleep(pausa_efectiva_c)

            st.session_state["df_matriz_completada_v196"] = df_out
            st.session_state["firma_matriz_v196"] = firma_actual
            st.session_state["hoja_matriz_completada_v196"] = hoja_c
            st.session_state["resumen_matriz_v196"] = resumen_c
            estado_c.success(f"✅ ¡Tanda procesada! ({total_proc} filas: de la {inicio} a la {max(fin - 1, inicio)})")

        if st.session_state.get("df_matriz_completada_v196") is not None:
            df_final_c = st.session_state["df_matriz_completada_v196"]
            hoja_final_c = st.session_state.get("hoja_matriz_completada_v196", "Hoja1")
            res_c = st.session_state.get("resumen_matriz_v196")

            if res_c:
                st.info(
                    f"API MeLi OK: **{res_c['api_ok']}** | Respaldo Lista Gold: **{res_c['respaldo_ok']}** | "
                    f"Sin ofertas/datos: **{res_c['sin_datos']}** | Bloqueos 401/403: **{res_c['bloqueo_403']}**"
                )
                if res_c["bloqueo_403"]:
                    st.warning("Hubo bloqueos 401/403 de la API: revisá el token en la barra lateral y corré la solapa 🧪 Diagnóstico API.")

            st.subheader("📋 Resultados de la Matriz Completada")
            st.dataframe(df_final_c, **S_DF)

            st.download_button(
                label="⬇️ Descargar Matriz Completada (.xlsx)",
                data=dataframe_a_excel_bytes(df_final_c, sheet_name=hoja_final_c),
                file_name="Matriz_Articulos_Completada.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                type="primary",
                key="btn_download_cot_tab7",
                **S_DL,
            )
    else:
        st.info("👆 Subí tu archivo **`Matriz Articulos Gemini - COTIZADOR PVP.xlsx`** para completarlo y descargarlo.")

# ------------------------------------------------------------------------------
# SECCIÓN 8: COMPARADOR POR IMAGEN SIMILAR
# ------------------------------------------------------------------------------
elif tab_activa == 8:
    st.header(f"🔍 Comparador por Imagen Similar ({APP_VERSION})")
    st.caption(
        "La API de Mercado Libre no tiene búsqueda visual abierta. Esta vista busca por texto en el catálogo, calcula similitud de título "
        "y, si cargás una foto, una similitud visual aproximada por color (orientativa: no distingue formas ni modelos). "
        "Si la API bloquea, podés cargar una planilla CSV/XLSX de candidatos."
    )

    col_img, col_txt = st.columns([1, 2])
    with col_img:
        img_subida = st.file_uploader("🖼️ Imagen de referencia", type=["jpg", "jpeg", "png", "webp"], key="cmp_img_ref_v196")
        if img_subida is not None:
            st.image(img_subida, caption="Referencia cargada", **S_IMG)

    with col_txt:
        termino = st.text_input("🏷️ Palabra clave / tipo de producto para consultar", value="placard 2 puertas 2 cajones", key="cmp_txt_query_v196")
        archivo_cand = st.file_uploader(
            "📄 Planilla opcional de candidatos (CSV/XLSX) con columnas: titulo, precio, link, miniatura",
            type=["csv", "xlsx"],
            key="cmp_cand_file_v196",
        )

    if st.button("🔍 BUSCAR PUBLICACIONES SIMILARES", type="primary", key="cmp_btn_run_v196", **S_BTN):
        img_bytes = img_subida.getvalue() if img_subida is not None else None
        candidatos_ext: Optional[List[Dict[str, Any]]] = None

        if archivo_cand is not None:
            try:
                df_c = pd.read_csv(archivo_cand) if archivo_cand.name.endswith(".csv") else pd.read_excel(archivo_cand)
                candidatos_ext = []
                for idx_c, r_c in df_c.iterrows():
                    candidatos_ext.append(
                        {
                            "id": str(r_c.get("id") or f"ITEM-{idx_c+1}"),
                            "title": str(r_c.get("titulo") or r_c.get("title") or ""),
                            "price": limpiar_precio_moneda(r_c.get("precio") or r_c.get("price") or 0),
                            "available_quantity": int(pd.to_numeric(r_c.get("stock") or 0, errors="coerce") or 0),
                            "sold_quantity": int(pd.to_numeric(r_c.get("ventas") or 0, errors="coerce") or 0),
                            "permalink": str(r_c.get("link") or r_c.get("permalink") or ""),
                            "thumbnail": str(r_c.get("miniatura") or r_c.get("thumbnail") or ""),
                            "seller_name": str(r_c.get("vendedor") or "Catálogo / Planilla"),
                        }
                    )
            except Exception as e:
                st.error(f"Error al leer la planilla de candidatos: {e}")

        with st.spinner("Consultando candidatos y calculando similitud..."):
            filas, diag = buscar_publicaciones_similares_por_imagen(
                consulta_base=termino,
                img_bytes=img_bytes,
                access_token=st.session_state["access_token"],
                candidatos_externos=candidatos_ext,
            )
        st.session_state["cmp_sim_filas_v196"] = filas
        st.session_state["cmp_sim_diag_v196"] = diag

    if "cmp_sim_filas_v196" in st.session_state:
        filas = st.session_state["cmp_sim_filas_v196"]
        diag = st.session_state.get("cmp_sim_diag_v196", {})
        st.markdown("<hr style='margin: 10px 0;'>", unsafe_allow_html=True)

        if diag.get("endpoint_usado"):
            st.caption(f"Endpoint / fuente usada: `{diag.get('endpoint_usado')}` · HTTP {diag.get('status_code')}")

        if diag.get("error"):
            st.warning(f"API devolvió HTTP {diag.get('status_code')} en `{diag.get('endpoint_usado')}`: {diag.get('error')}")

        if filas:
            st.success(f"Se encontraron **{len(filas)}** publicaciones con su enlace directo.")
            df_res = pd.DataFrame(filas)
            st.dataframe(
                df_res,
                column_config={
                    "Puntaje (%)": st.column_config.NumberColumn(format="%.1f"),
                    "Similitud Imagen (%)": st.column_config.NumberColumn(format="%.1f"),
                    "Similitud Título (%)": st.column_config.NumberColumn(format="%.1f"),
                    "Miniatura": st.column_config.ImageColumn("Imagen", width="small"),
                    "Precio ($)": st.column_config.NumberColumn(format=FMT_ARS0),
                    "Stock Disp.": st.column_config.NumberColumn(format="%d"),
                    "Ventas Acum.": st.column_config.NumberColumn(format="%d"),
                    "Link": st.column_config.LinkColumn("Link MeLi", display_text="Abrir 🔗"),
                },
                hide_index=True,
                **S_DF,
            )

            st.download_button(
                "⬇️ Exportar Comparación (.xlsx)",
                data=dataframe_a_excel_bytes(df_res.drop(columns=["Miniatura"], errors="ignore"), sheet_name="Comparador_Imagen"),
                file_name="comparador_imagen_meli.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        else:
            st.info("No se encontraron publicaciones similares con los criterios actuales.")

# ------------------------------------------------------------------------------
# SECCIÓN 9: DIAGNÓSTICO CRUDO DE API MERCADO LIBRE
# ------------------------------------------------------------------------------
elif tab_activa == 9:
    st.header("🧪 Diagnóstico Crudo de Endpoints API Mercado Libre")
    st.caption("Verifica el estado HTTP y la respuesta de cada endpoint con tu token actual.")
    st.info(
        "Cómo leer el resultado: `/users/me` 200 = token válido; 401 = token vencido o inválido; "
        "`/sites/MLA/search` 403 con `/products/search` 200 = la búsqueda abierta está restringida para tu app."
    )

    with st.expander("🔐 Chequeo de permisos y estado de la app (recomendado ante un 403)", expanded=False):
        st.caption(
            "Verifica el token, los permisos (scopes) que otorgó el usuario, el estado de la aplicación en Mercado Libre y la IP de salida "
            "de este servidor (útil si tu app tiene lista blanca de IPs)."
        )
        if st.button("🔐 CHEQUEAR APP Y PERMISOS", key="btn_diag_app", **S_BTN):
            tok_app = st.session_state["access_token"].strip()
            if not tok_app:
                st.warning("Conectá primero tu cuenta (Access Token) en la barra lateral.")
            else:
                hdrs_app = get_meli_headers(tok_app)
                pruebas_app: List[Tuple[str, str]] = [("Perfil (/users/me)", "https://api.mercadolibre.com/users/me")]
                uid_app = ""
                r_me = http_get_con_reintentos("https://api.mercadolibre.com/users/me", headers=hdrs_app, timeout=8, max_reintentos=0)
                if r_me is not None and r_me.status_code == 200:
                    j_me = r_me.json()
                    uid_app = str(j_me.get("id", ""))
                    st_user = j_me.get("status") if isinstance(j_me.get("status"), dict) else {}
                    st.write(
                        f"**Usuario:** {j_me.get('nickname', '?')} (ID {uid_app}) · tipo: `{j_me.get('user_type', 's/d')}` · "
                        f"estado en el sitio: `{st_user.get('site_status', 's/d')}`"
                    )
                    st.caption("El token debe ser del usuario administrador de la cuenta (no de un colaborador/operador).")
                if uid_app:
                    pruebas_app.append((f"Permisos otorgados (/users/{uid_app}/applications)", f"https://api.mercadolibre.com/users/{uid_app}/applications"))
                pruebas_app.append((f"Estado de la aplicación (/applications/{CLIENT_ID})", f"https://api.mercadolibre.com/applications/{CLIENT_ID}"))
                if uid_app:
                    pruebas_app.append((f"Mis publicaciones (/users/{uid_app}/items/search)", f"https://api.mercadolibre.com/users/{uid_app}/items/search?limit=1"))

                filas_app: List[Dict[str, Any]] = []
                crudos_app: List[Tuple[str, int, str]] = []
                for nom_a, url_a in pruebas_app:
                    r_a = http_get_con_reintentos(url_a, headers=hdrs_app, timeout=8, max_reintentos=0)
                    cod_a = r_a.status_code if r_a is not None else 0
                    filas_app.append({"Prueba": nom_a, "HTTP": cod_a, "Lectura": "✅ OK" if cod_a == 200 else ("🔴 Bloqueado / sin permiso" if cod_a in (401, 403) else "⚠️ Revisar")})
                    crudos_app.append((nom_a, cod_a, (r_a.text if r_a is not None else "sin respuesta")[:2500]))
                st.dataframe(pd.DataFrame(filas_app), hide_index=True, **S_DF)
                for nom_a, cod_a, body_a in crudos_app:
                    with st.expander(f"{nom_a} -> HTTP {cod_a}"):
                        st.code(body_a, language="json")

                try:
                    ip_salida = requests.get("https://api.ipify.org", timeout=5).text.strip()
                    st.info(
                        f"🌐 IP de salida de este servidor: `{ip_salida}`. Si tu app en Mercado Libre usa lista blanca de IPs, esta debe estar permitida. "
                        "En Streamlit Cloud la IP puede cambiar entre reinicios."
                    )
                except Exception:
                    st.caption("No se pudo obtener la IP de salida del servidor.")

                st.markdown(
                    "**Cómo leerlo:** si `/users/me` da 200 pero `/applications/...` o `/users/.../applications` dan 403, falta permiso o la app está limitada. "
                    "Si todo da 200 y la búsqueda abierta sigue en 403, la restricción la aplica Mercado Libre a ese recurso: consultá a soporte de API con el texto del error."
                )

    c_d1, c_d2 = st.columns([3, 1])
    with c_d1:
        q_diag = st.text_input("EAN / Código MLA / Palabra clave a testear", key="q_diag_api")
    with c_d2:
        st.write("")
        btn_diag = st.button("🧪 EJECUTAR CHEQUEO API", type="primary", key="btn_diag", **S_BTN)

    if btn_diag and q_diag.strip():
        tok_diag = st.session_state["access_token"].strip()
        hdrs_diag = get_meli_headers(tok_diag)
        parsed_d = extraer_ids_meli_avanzado(q_diag.strip())
        texto_d = parsed_d.get("texto") or parsed_d["raw"]

        pruebas: List[Tuple[str, str]] = [("Perfil Usuario (/users/me)", "https://api.mercadolibre.com/users/me")]
        if parsed_d["tipo"] == "EAN":
            pruebas.append(
                (
                    "Catálogo por EAN (/products/search)",
                    f"https://api.mercadolibre.com/products/search?status=active&site_id=MLA&product_identifier={parsed_d['ean']}",
                )
            )
        pruebas.append(
            (
                "Catálogo por texto (/products/search?q=)",
                f"https://api.mercadolibre.com/products/search?status=active&site_id=MLA&q={requests.utils.quote(texto_d)}",
            )
        )
        pruebas.append(
            (
                "Búsqueda abierta (/sites/MLA/search)",
                f"https://api.mercadolibre.com/sites/MLA/search?q={requests.utils.quote(texto_d)}&limit=5",
            )
        )
        if parsed_d["item_id"]:
            pruebas.append((f"Ítem directo (/items/{parsed_d['item_id']})", f"https://api.mercadolibre.com/items/{parsed_d['item_id']}"))
            pruebas.append((f"Ítems múltiples (/items?ids={parsed_d['item_id']})", f"https://api.mercadolibre.com/items?ids={parsed_d['item_id']}"))

        resumen_diag: List[Dict[str, Any]] = []
        respuestas_crudas: List[Tuple[str, str, int, str]] = []

        with st.spinner("Consultando endpoints de Mercado Libre..."):
            catalog_detectado = parsed_d.get("catalog_id", "")
            bb_item_diag = ""
            for nombre_p, url_p in pruebas:
                t0 = time.time()
                r_p = http_get_con_reintentos(url_p, headers=hdrs_diag, timeout=8, max_reintentos=1)
                ms = int((time.time() - t0) * 1000)
                if r_p is not None:
                    txt_raw = r_p.text or ""
                    cant_res = "-"
                    if r_p.status_code == 200:
                        try:
                            j = r_p.json()
                            if isinstance(j, dict) and "results" in j:
                                cant_res = str(len(j.get("results") or []))
                                if not catalog_detectado and "/products/search" in url_p and j.get("results"):
                                    catalog_detectado = j["results"][0].get("id", "")
                        except Exception:
                            pass
                    resumen_diag.append({"Prueba": nombre_p, "HTTP": r_p.status_code, "Tiempo (ms)": ms, "Resultados": cant_res, "URL": url_p})
                    respuestas_crudas.append((nombre_p, url_p, r_p.status_code, txt_raw[:4000]))
                else:
                    resumen_diag.append({"Prueba": nombre_p, "HTTP": 0, "Tiempo (ms)": ms, "Resultados": "Error red", "URL": url_p})

            if catalog_detectado:
                for sub_nombre, sub_url in [
                    (f"Ficha Catálogo (/products/{catalog_detectado})", f"https://api.mercadolibre.com/products/{catalog_detectado}"),
                    (f"Ítems Catálogo (/products/{catalog_detectado}/items)", f"https://api.mercadolibre.com/products/{catalog_detectado}/items"),
                ]:
                    t0 = time.time()
                    r_sub = http_get_con_reintentos(sub_url, headers=hdrs_diag, timeout=8, max_reintentos=1)
                    ms = int((time.time() - t0) * 1000)
                    if r_sub is not None:
                        resumen_diag.append({"Prueba": sub_nombre, "HTTP": r_sub.status_code, "Tiempo (ms)": ms, "Resultados": "-", "URL": sub_url})
                        respuestas_crudas.append((sub_nombre, sub_url, r_sub.status_code, (r_sub.text or "")[:4000]))
                        if "Ficha Catálogo" in sub_nombre and r_sub.status_code == 200:
                            try:
                                bb_item_diag = str(((r_sub.json() or {}).get("buy_box_winner") or {}).get("item_id") or "")
                            except Exception:
                                bb_item_diag = ""

            if bb_item_diag:
                t0 = time.time()
                url_bb = f"https://api.mercadolibre.com/items/{bb_item_diag}"
                r_bb = http_get_con_reintentos(url_bb, headers=hdrs_diag, timeout=8, max_reintentos=1)
                ms = int((time.time() - t0) * 1000)
                if r_bb is not None:
                    nom_bb = f"Ítem ganador BuyBox (/items/{bb_item_diag})"
                    resumen_diag.append({"Prueba": nom_bb, "HTTP": r_bb.status_code, "Tiempo (ms)": ms, "Resultados": "-", "URL": url_bb})
                    respuestas_crudas.append((nom_bb, url_bb, r_bb.status_code, (r_bb.text or "")[:4000]))

        st.dataframe(pd.DataFrame(resumen_diag), hide_index=True, **S_DF)

        def _estado_endpoint(fragmento: str) -> str:
            filas_f = [r for r in resumen_diag if fragmento in r["Prueba"]]
            if not filas_f:
                return "➖ No probado"
            if any(r["HTTP"] == 200 for r in filas_f):
                return "✅ Funciona"
            codigos = ", ".join(sorted({str(r["HTTP"]) for r in filas_f}))
            return f"❌ HTTP {codigos}"

        df_caps = pd.DataFrame(
            [
                {"Capacidad": "Token / perfil", "Endpoint": "/users/me", "Estado": _estado_endpoint("/users/me"), "Solapas afectadas": "Todas"},
                {"Capacidad": "Ficha de catálogo + ganador BuyBox", "Endpoint": "/products/{id}", "Estado": _estado_endpoint("Ficha Catálogo"), "Solapas afectadas": "1, 2, 5, 7, 8"},
                {"Capacidad": "Búsqueda de catálogo (EAN / texto)", "Endpoint": "/products/search", "Estado": _estado_endpoint("/products/search"), "Solapas afectadas": "1, 2, 5, 7, 8"},
                {"Capacidad": "Ítem de un competidor (ventas, stock)", "Endpoint": "/items/{id}", "Estado": _estado_endpoint("Ítem ganador BuyBox") if any("Ítem ganador" in r["Prueba"] for r in resumen_diag) else _estado_endpoint("Ítem directo"), "Solapas afectadas": "1, 2"},
                {"Capacidad": "Lista de ofertas del catálogo", "Endpoint": "/products/{id}/items", "Estado": _estado_endpoint("Ítems Catálogo"), "Solapas afectadas": "1, 2, 7"},
                {"Capacidad": "Búsqueda abierta de competidores", "Endpoint": "/sites/MLA/search", "Estado": _estado_endpoint("Búsqueda abierta"), "Solapas afectadas": "1, 2, 7, 8"},
            ]
        )
        st.subheader("🧭 Qué funciona y qué no con tu app")
        st.dataframe(df_caps, hide_index=True, **S_DF)
        if any("❌" in e for e in df_caps["Estado"]):
            st.warning(
                "Los endpoints en ❌ responden 403/404 para tu app. Con un 403 `forbidden` sin detalle, el bloqueo lo aplica Mercado Libre: "
                "revisá el estado y los permisos de la aplicación en el panel de desarrolladores o consultá a su soporte de API. "
                "Mientras tanto la app usa el ganador de BuyBox y los datos que sí responden."
            )

        for nom_c, url_c, code_c, body_c in respuestas_crudas:
            with st.expander(f"{nom_c} -> HTTP {code_c}"):
                st.caption(url_c)
                st.code(body_c, language="json")


