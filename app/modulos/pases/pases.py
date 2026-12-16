import json
import os
import io
import re
import pandas as pd

from flask import Blueprint, render_template, request, redirect, send_file, jsonify
from datetime import datetime
from openpyxl.styles import Border, Side

# -------------------------
# BLUEPRINT
# -------------------------
pases_bp = Blueprint('pases', __name__)

# -------------------------
# DATA
# -------------------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, 'data')
EXCELS_DIR = os.path.join(DATA_DIR, 'excels')
DATA_FILE = os.path.join(DATA_DIR, 'pases_data.json')
DESPLIEGUE_EXCEL = os.path.join(EXCELS_DIR, 'despliegue_datos_pases.xlsx')
PROCESOS_EXCEL = os.path.join(EXCELS_DIR, 'procesos_pap.xlsx')

os.makedirs(EXCELS_DIR, exist_ok=True)
os.makedirs(EXCELS_DIR, exist_ok=True)

COLUMNAS_ORDENADAS = [
    'id', 'fecha_sistema', 'fechasolicitado', 'fechaejecucion',
    'entorno', 'tipo', 'estado_tickets',
    'proceso', 'descripcion',
    'CTI', 'TICERT', 'REQI', 'INCIDENCIA', 'PROI',
    'documentacion', 'link_sharepoint', 'estado',
    'desarrolladorbi', 'liderintegratel', 'responsablepap',
    'verificado'
]

# -------------------------
# UTILIDADES
# -------------------------
def generar_nuevo_id(lista_pases):
    max_id = 0
    for p in lista_pases:
        if 'id' in p and str(p['id']).startswith('PaseReg-'):
            try:
                num = int(str(p['id']).split('-')[1])
                max_id = max(max_id, num)
            except:
                pass
    return f"PaseReg-{max_id + 1:06d}"


def _leer_payload_json():
    if not os.path.exists(DATA_FILE):
        return {"pases": [], "maestros_excel": {}}
    try:
        with open(DATA_FILE, 'r', encoding='utf-8') as f:
            raw = json.load(f)
        if isinstance(raw, list):
            return {"pases": raw, "maestros_excel": {}}
        if isinstance(raw, dict):
            pases = raw.get("pases")
            if not isinstance(pases, list):
                pases = []
            maestros = raw.get("maestros_excel")
            if not isinstance(maestros, dict):
                maestros = {}
            return {"pases": pases, "maestros_excel": maestros}
    except Exception as e:
        print("Error leyendo pases_data.json:", e)
    return {"pases": [], "maestros_excel": {}}


def cargar_datos():
    return _leer_payload_json()["pases"]


def cargar_maestros_json():
    return _leer_payload_json()["maestros_excel"]


def guardar_maestros_json(maestros_actualizados):
    payload = _leer_payload_json()
    maestros = dict(payload.get("maestros_excel") or {})
    maestros.update(maestros_actualizados or {})
    payload["maestros_excel"] = maestros
    os.makedirs(EXCELS_DIR, exist_ok=True)
    with open(DATA_FILE, 'w', encoding='utf-8') as f:
        json.dump(payload, f, indent=4, ensure_ascii=False)


def guardar_datos(datos):
    payload = _leer_payload_json()
    payload["pases"] = datos
    os.makedirs(EXCELS_DIR, exist_ok=True)
    with open(DATA_FILE, 'w', encoding='utf-8') as f:
        json.dump(payload, f, indent=4, ensure_ascii=False)


def formatear_fecha_hora(valor):
    """
    Normaliza fechas/fechas-hora (ej. '2026-12-09T11:45', '2026-11-10', '10/11/2026 16:08')
    a 'DD/MM/YYYY HH:MM' (igual que la plantilla, hasta hora y minuto, sin segundos).
    """
    s = _clean_val(valor)
    if not s:
        return ""

    m_ymd = re.match(r'^(\d{4})-(\d{1,2})-(\d{1,2})(?:[T\s]+(\d{1,2}):(\d{2})(?::(\d{2}))?)?$', s)
    if m_ymd:
        y, m, d = int(m_ymd.group(1)), int(m_ymd.group(2)), int(m_ymd.group(3))
        hh = int(m_ymd.group(4)) if m_ymd.group(4) is not None else 0
        mm = int(m_ymd.group(5)) if m_ymd.group(5) is not None else 0
        return f"{d:02d}/{m:02d}/{y:04d} {hh:02d}:{mm:02d}"

    m_dmy = re.match(r'^(\d{1,2})/(\d{1,2})/(\d{4})(?:[T\s]+(\d{1,2}):(\d{2})(?::(\d{2}))?)?$', s)
    if m_dmy:
        d, m, y = int(m_dmy.group(1)), int(m_dmy.group(2)), int(m_dmy.group(3))
        hh = int(m_dmy.group(4)) if m_dmy.group(4) is not None else 0
        mm = int(m_dmy.group(5)) if m_dmy.group(5) is not None else 0
        return f"{d:02d}/{m:02d}/{y:04d} {hh:02d}:{mm:02d}"

    return s


def validar_tickets_segun_reglas(tipo, estado_tickets, tickets_dict, estado_tickets_previo=""):
    """
    - Si estado_tickets == 'Incompleto': no se exige llenar CTI, TICERT, REQI, INCIDENCIA, PROI.
    - Si tipo == 'Regular' y estado_tickets == 'Regularizado' (o pasa de 'Incompleto' a 'Regularizado'):
      exige CTI y TICERT (REQI y PROI son opcionales).
    - Si tipo == 'Incidencia' y estado_tickets == 'Regularizado' (o pasa de 'Incompleto' a 'Regularizado'):
      exige CTI, TICERT e INCIDENCIA.
    - Si tipo == 'Regular' y estado_tickets == '': exige CTI, TICERT y REQI (PROI opcional).
    - Si tipo == 'Incidencia' y estado_tickets == '': exige CTI, TICERT e INCIDENCIA.
    """
    t = _clean_val(tipo).lower()
    est = _clean_val(estado_tickets).lower()
    est_prev = _clean_val(estado_tickets_previo).lower()

    if est == "incompleto":
        return []

    requeridos = []
    if t == "regular" and (est == "regularizado" or (est_prev == "incompleto" and est == "regularizado")):
        requeridos = ["CTI", "TICERT"]
    elif t == "incidencia" and (est == "regularizado" or (est_prev == "incompleto" and est == "regularizado")):
        requeridos = ["CTI", "TICERT", "INCIDENCIA"]
    elif t == "regular" and est == "":
        requeridos = ["CTI", "TICERT", "REQI"]
    elif t == "incidencia" and est == "":
        requeridos = ["CTI", "TICERT", "INCIDENCIA"]

    return [campo for campo in requeridos if not _clean_val(tickets_dict.get(campo))]


def generar_url_jira(codigo):
    if codigo and str(codigo).strip().upper() != 'DEFAULT':
        primer_codigo = str(codigo).split(",")[0].strip()
        if primer_codigo:
            return f"https://integratelperu.atlassian.net/browse/{primer_codigo}"
    return "#"


def _clean_val(v):
    return str(v).strip() if pd.notna(v) else ""


def cargar_mapas_despliegue(ruta_excel=DESPLIEGUE_EXCEL):
    mapas = {
        "solicitadores_bi": {},
        "lider_itg": {},
        "responsable_pap": {}
    }
    if not os.path.exists(ruta_excel):
        print("No se encontró despliegue_datos_pases.xlsx en:", ruta_excel)
        return mapas

    try:
        xls = pd.ExcelFile(ruta_excel, engine='openpyxl')
        config_pestanas = [
            ("solicitadores_bi", ["solicitadores_bi_regulatorio", "codigo", "usuario"]),
            ("lider_itg", ["lider_bi_regulatorio", "codigo", "usuario"]),
            ("responsable_pap", ["responsable_pap_bi_regulatorio", "codigo", "usuario"]),
        ]
        for hoja, candidatos_clave in config_pestanas:
            if hoja in xls.sheet_names:
                df_h = pd.read_excel(xls, sheet_name=hoja)
                df_h.columns = [str(c).strip() for c in df_h.columns]
                if len(df_h.columns) == 0:
                    continue
                # Tomar siempre la primera columna de la pestaña
                primera_col = df_h.columns[0]
                cols_lower = {c.lower(): c for c in df_h.columns}
                col_clave = None
                for cand in candidatos_clave:
                    if cand.lower() in cols_lower:
                        col_clave = cols_lower[cand.lower()]
                        break
                for _, r in df_h.iterrows():
                    v = _clean_val(r.get(primera_col))
                    if v:
                        mapas[hoja][v.lower()] = v
                        if col_clave:
                            k = _clean_val(r.get(col_clave)).lower()
                            if k:
                                mapas[hoja][k] = v
    except Exception as e:
        print("Error cargando despliegue_datos_pases.xlsx:", e)

    return mapas


def _extraer_procesos_desde_archivo(ruta_excel):
    procesos = []
    if not ruta_excel or not os.path.exists(ruta_excel):
        return procesos

    try:
        xls = pd.ExcelFile(ruta_excel, engine='openpyxl')
        hoja_proc = None
        for h in xls.sheet_names:
            if h.strip().lower() in ["procesos", "proceso", "maestro_procesos"]:
                hoja_proc = h
                break
        if not hoja_proc and xls.sheet_names:
            hoja_proc = xls.sheet_names[0]

        if hoja_proc:
            df_p = pd.read_excel(xls, sheet_name=hoja_proc)
            df_p.columns = [str(c).strip() for c in df_p.columns]
            if len(df_p.columns) == 0:
                return procesos
            cols_lower = {c.lower(): c for c in df_p.columns}
            col_nombre = (
                cols_lower.get("proceso")
                or cols_lower.get("procesos")
                or cols_lower.get("nombre_proceso")
                or cols_lower.get("nombre")
                or df_p.columns[0]
            )
            col_activo = cols_lower.get("activo")
            vistos = set()
            for _, r in df_p.iterrows():
                if col_activo:
                    val_act = _clean_val(r.get(col_activo)).lower()
                    if val_act and val_act not in ["sí", "si", "true", "1"]:
                        continue
                val = " ".join(_clean_val(r.get(col_nombre)).split())
                if val and val.lower() not in vistos:
                    vistos.add(val.lower())
                    procesos.append(val)
    except Exception as e:
        print("Error cargando procesos desde Excel:", ruta_excel, e)

    return procesos


def _extraer_primera_columna_hoja(ruta_excel, nombre_pestana):
    valores = []
    if not ruta_excel or not os.path.exists(ruta_excel):
        return valores
    try:
        xls = pd.ExcelFile(ruta_excel, engine='openpyxl')
        hoja_match = None
        for s in xls.sheet_names:
            if s.strip().lower() == str(nombre_pestana).strip().lower():
                hoja_match = s
                break
        if not hoja_match:
            return valores
        df_h = pd.read_excel(xls, sheet_name=hoja_match)
        df_h.columns = [str(c).strip() for c in df_h.columns]
        if len(df_h.columns) == 0:
            return valores
        primera_col = df_h.columns[0]
        vistos = set()
        for _, r in df_h.iterrows():
            val = " ".join(_clean_val(r.get(primera_col)).split())
            if val and val.lower() not in vistos:
                vistos.add(val.lower())
                valores.append(val)
    except Exception as e:
        print(f"Error leyendo pestaña {nombre_pestana} en {ruta_excel}:", e)
    return valores


def cargar_procesos_despliegue(ruta_excel=None):
    if ruta_excel:
        procs = _extraer_procesos_desde_archivo(ruta_excel)
        if procs:
            return procs
    if os.path.exists(PROCESOS_EXCEL):
        procs = _extraer_procesos_desde_archivo(PROCESOS_EXCEL)
        if procs:
            return procs
    return _extraer_procesos_desde_archivo(DESPLIEGUE_EXCEL)


def traducir_por_nombre(valor, mapa):
    s = _clean_val(valor)
    if not s:
        return ""
    return mapa.get(s.lower(), s)


def separar_tickets(tickets_val):
    resultado = {
        "CTI": [],
        "TICERT": [],
        "REQI": [],
        "INCIDENCIA": [],
        "PROI": []
    }
    s = _clean_val(tickets_val)
    if not s:
        return {k: "" for k in resultado}

    for parte in s.split(","):
        token = parte.strip()
        if not token:
            continue
        upper = token.upper()
        if upper.startswith("CTI-"):
            resultado["CTI"].append(token)
        elif upper.startswith("TICERT-"):
            resultado["TICERT"].append(token)
        elif upper.startswith("REQI"):
            resultado["REQI"].append(token)
        elif upper.startswith("INC-"):
            resultado["INCIDENCIA"].append(token)
        elif upper.startswith("PROI"):
            resultado["PROI"].append(token)

    return {k: ", ".join(v) for k, v in resultado.items()}


def calcular_metricas_dashboard(datos):
    total_registros = len(datos)
    total_ingenieria = 0
    total_regulatorio = 0
    total_otros_entornos = 0
    conteo_procesos = {}

    for p in datos:
        entorno_norm = _clean_val(p.get("entorno")).lower().replace("í", "i")
        if entorno_norm == "ingenieria":
            total_ingenieria += 1
        elif entorno_norm == "regulatorio":
            total_regulatorio += 1
        else:
            total_otros_entornos += 1

        proc_val = _clean_val(p.get("proceso")) or "Sin proceso"
        conteo_procesos[proc_val] = conteo_procesos.get(proc_val, 0) + 1

    pases_por_proceso = [
        {
            "proceso": proc,
            "cantidad": cant,
            "porcentaje": round((cant / total_registros) * 100, 1) if total_registros > 0 else 0.0
        }
        for proc, cant in sorted(conteo_procesos.items(), key=lambda x: (-x[1], x[0].lower()))
    ]

    return {
        "total_registros": total_registros,
        "total_ingenieria": total_ingenieria,
        "total_regulatorio": total_regulatorio,
        "total_otros_entornos": total_otros_entornos,
        "pases_por_proceso": pases_por_proceso
    }

# -------------------------
# RUTAS
# -------------------------
@pases_bp.route('/pases')
def listar_pases():
    datos = cargar_datos()
    mapas = cargar_mapas_despliegue()
    for p in datos:
        p["desarrolladorbi"] = traducir_por_nombre(p.get("desarrolladorbi"), mapas["solicitadores_bi"])
        p["liderintegratel"] = traducir_por_nombre(p.get("liderintegratel"), mapas["lider_itg"])
        p["responsablepap"] = traducir_por_nombre(p.get("responsablepap"), mapas["responsable_pap"])
        if not p.get("verificado"):
            p["verificado"] = "Pendiente por verificar"
    return render_template(
        "pases.html",
        lista_pases=datos,
        generar_url=generar_url_jira,
        enumerate=enumerate
    )


@pases_bp.route('/pases/dashboard')
def ver_dashboard_pases():
    datos = cargar_datos()
    mapas = cargar_mapas_despliegue()
    registros_homologados = []
    desarrolladores_set = set()

    for p in datos:
        item = dict(p)
        dev_limpio = traducir_por_nombre(item.get("desarrolladorbi"), mapas["solicitadores_bi"]) or "Sin asignar"
        item["desarrolladorbi"] = dev_limpio
        registros_homologados.append(item)
        if dev_limpio != "Sin asignar":
            desarrolladores_set.add(dev_limpio)

    metricas = calcular_metricas_dashboard(registros_homologados)
    lista_desarrolladores = sorted(desarrolladores_set, key=lambda s: s.lower())

    return render_template(
        "pases_dashboard.html",
        registros_json=registros_homologados,
        lista_desarrolladores=lista_desarrolladores,
        **metricas
    )


@pases_bp.route('/pases/form', defaults={'index': -1})
@pases_bp.route('/pases/form/<int:index>')
def abrir_formulario(index):
    lista_pases = cargar_datos()
    pase = lista_pases[index] if 0 <= index < len(lista_pases) else None
    maestros = cargar_maestros_json()
    proc_json = maestros.get("procesos_pap") or {}
    desp_json = maestros.get("despliegue_datos_pases") or {}

    lista_procesos = cargar_procesos_despliegue() or list(proc_json.get("procesos") or [])
    sol_bi = _extraer_primera_columna_hoja(DESPLIEGUE_EXCEL, "solicitadores_bi") or list(desp_json.get("solicitadores_bi") or [])
    lid_itg = _extraer_primera_columna_hoja(DESPLIEGUE_EXCEL, "lider_itg") or list(desp_json.get("lider_itg") or [])
    resp_pap = _extraer_primera_columna_hoja(DESPLIEGUE_EXCEL, "responsable_pap") or list(desp_json.get("responsable_pap") or [])

    despliegue_inicial = {
        "solicitadores_bi": sol_bi,
        "lider_itg": lid_itg,
        "responsable_pap": resp_pap,
        "tiene_archivo": os.path.exists(DESPLIEGUE_EXCEL) or bool(sol_bi or lid_itg or resp_pap)
    }
    return render_template(
        "pases_form.html",
        pase=pase,
        index=index,
        lista_procesos=lista_procesos,
        despliegue_inicial=despliegue_inicial,
        tiene_procesos_archivo=os.path.exists(PROCESOS_EXCEL) or bool(lista_procesos)
    )

# -------------------------
# GUARDAR (SPA READY)
# -------------------------
@pases_bp.route('/pases/guardar', methods=['POST'])
def guardar():
    print("================================")
    print("ENTRO A GUARDAR")
    print(request.form)
    print("================================")
    try:
        idx = request.form.get("index")
        idx = int(idx) if idx not in [None, ""] else -1

        lista = cargar_datos()
        pase_previo = lista[idx] if (0 <= idx < len(lista)) else {}
        verificado_previo = pase_previo.get("verificado", "Pendiente por verificar")
        estado_tickets_previo = pase_previo.get("estado_tickets", "")

        tipo_val = request.form.get("tipo", "")
        estado_tickets_val = request.form.get("estado_tickets", "")
        tickets_payload = {
            "CTI": request.form.get("CTI", ""),
            "TICERT": request.form.get("TICERT", ""),
            "REQI": request.form.get("REQI", ""),
            "INCIDENCIA": request.form.get("INCIDENCIA", ""),
            "PROI": request.form.get("PROI", "")
        }

        faltantes = validar_tickets_segun_reglas(
            tipo_val,
            estado_tickets_val,
            tickets_payload,
            estado_tickets_previo=estado_tickets_previo
        )
        if faltantes:
            return jsonify({
                "ok": False,
                "message": f"Faltan campos obligatorios de tickets para Tipo '{tipo_val}': {', '.join(faltantes)}"
            }), 400

        link_sp_val = _clean_val(request.form.get("link_sharepoint", ""))
        doc_val = _clean_val(request.form.get("documentacion", "")) or link_sp_val

        nuevo = {
            "id": request.form.get("id") or generar_nuevo_id(lista),
            "fecha_sistema": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "fechasolicitado": formatear_fecha_hora(request.form.get("fechasolicitado", "")),
            "fechaejecucion": formatear_fecha_hora(request.form.get("fechaejecucion", "")),
            "entorno": _clean_val(request.form.get("entorno", "")).lower(),
            "tipo": tipo_val,
            "estado_tickets": estado_tickets_val,
            "proceso": request.form.get("proceso"),
            "descripcion": request.form.get("descripcion", ""),
            "CTI": tickets_payload["CTI"],
            "TICERT": tickets_payload["TICERT"],
            "REQI": tickets_payload["REQI"],
            "INCIDENCIA": tickets_payload["INCIDENCIA"],
            "PROI": tickets_payload["PROI"],
            "documentacion": doc_val,
            "link_sharepoint": link_sp_val,
            "estado": request.form.get("estado", ""),
            "desarrolladorbi": request.form.get("desarrolladorbi") or request.form.get("solicitante", ""),
            "liderintegratel": request.form.get("liderintegratel"),
            "responsablepap": request.form.get("responsablepap"),
            "verificado": request.form.get("verificado") or verificado_previo
        }

        if idx == -1:
            lista.append(nuevo)
        else:
            lista[idx] = nuevo

        guardar_datos(lista)

        return jsonify({"ok": True})

    except Exception as e:
        return jsonify({"ok": False, "message": str(e)}), 500


# -------------------------
# MARCAR VERIFICADO (SPA READY)
# -------------------------
@pases_bp.route('/pases/verificar/<string:pase_id>', methods=['POST'])
def verificar_pase(pase_id):
    try:
        payload = request.get_json(silent=True) or {}
        nuevo_estado = payload.get("verificado")

        lista = cargar_datos()
        encontrado = False

        for p in lista:
            if p.get("id") == pase_id:
                actual = p.get("verificado") or "Pendiente por verificar"
                if nuevo_estado in ["Verificado", "Pendiente por verificar"]:
                    p["verificado"] = nuevo_estado
                else:
                    p["verificado"] = "Verificado" if actual != "Verificado" else "Pendiente por verificar"
                encontrado = True
                break

        if not encontrado:
            return jsonify({"ok": False, "message": "Pase no encontrado"}), 404

        guardar_datos(lista)
        return jsonify({"ok": True})

    except Exception as e:
        return jsonify({"ok": False, "message": str(e)}), 500

# -------------------------
# ELIMINAR (SPA READY)
# -------------------------
@pases_bp.route(
    '/pases/eliminar/<string:pase_id>',
    methods=['POST'],
    endpoint='eliminar_pase_unico'
)
def eliminar_pase(pase_id):
    try:
        lista = cargar_datos()

        nueva_lista = [
            p for p in lista
            if p.get('id') != pase_id
        ]

        if len(nueva_lista) == len(lista):
            return jsonify({
                "ok": False,
                "message": "Pase no encontrado"
            }), 404

        guardar_datos(nueva_lista)

        return jsonify({
            "ok": True,
            "message": "Eliminado con éxito"
        })

    except Exception as e:
        return jsonify({
            "ok": False,
            "message": str(e)
        }), 500
    

# -------------------------
# SUBIR Y GUARDAR EXCEL EN DATA_DIR (OPENSHIFT READY)
# -------------------------
@pases_bp.route('/pases/excel/procesos', methods=['POST'])
def subir_excel_procesos():
    try:
        file = request.files.get('file')
        if not file or file.filename == '':
            return jsonify({"ok": False, "message": "No se seleccionó ningún archivo Excel."}), 400

        ext = os.path.splitext(file.filename)[1].lower()
        if ext not in ['.xlsx', '.xls']:
            return jsonify({"ok": False, "message": "Formato no válido. Usa un archivo .xlsx o .xls."}), 400

        os.makedirs(EXCELS_DIR, exist_ok=True)
        file.save(PROCESOS_EXCEL)
        procesos = sorted(_extraer_procesos_desde_archivo(PROCESOS_EXCEL), key=lambda s: s.lower())
        guardar_maestros_json({
            "procesos_pap": {
                "fileName": file.filename,
                "procesos": procesos,
                "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            }
        })

        return jsonify({
            "ok": True,
            "fileName": file.filename,
            "savedPath": PROCESOS_EXCEL,
            "savedInJson": DATA_FILE,
            "procesos": procesos
        })
    except Exception as e:
        return jsonify({"ok": False, "message": f"Error al guardar procesos_pap.xlsx en data/: {str(e)}"}), 500


@pases_bp.route('/pases/excel/despliegue', methods=['POST'])
def subir_excel_despliegue():
    try:
        file = request.files.get('file')
        if not file or file.filename == '':
            return jsonify({"ok": False, "message": "No se seleccionó ningún archivo Excel."}), 400

        ext = os.path.splitext(file.filename)[1].lower()
        if ext not in ['.xlsx', '.xls']:
            return jsonify({"ok": False, "message": "Formato no válido. Usa un archivo .xlsx o .xls."}), 400

        os.makedirs(EXCELS_DIR, exist_ok=True)
        file.save(DESPLIEGUE_EXCEL)

        solicitadores_bi = sorted(_extraer_primera_columna_hoja(DESPLIEGUE_EXCEL, "solicitadores_bi"), key=lambda s: s.lower())
        lider_itg = sorted(_extraer_primera_columna_hoja(DESPLIEGUE_EXCEL, "lider_itg"), key=lambda s: s.lower())
        responsable_pap = sorted(_extraer_primera_columna_hoja(DESPLIEGUE_EXCEL, "responsable_pap"), key=lambda s: s.lower())
        guardar_maestros_json({
            "despliegue_datos_pases": {
                "fileName": file.filename,
                "solicitadores_bi": solicitadores_bi,
                "lider_itg": lider_itg,
                "responsable_pap": responsable_pap,
                "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            }
        })

        return jsonify({
            "ok": True,
            "fileName": file.filename,
            "savedPath": DESPLIEGUE_EXCEL,
            "savedInJson": DATA_FILE,
            "solicitadores_bi": solicitadores_bi,
            "lider_itg": lider_itg,
            "responsable_pap": responsable_pap
        })
    except Exception as e:
        return jsonify({"ok": False, "message": f"Error al guardar despliegue_datos_pases.xlsx en data/: {str(e)}"}), 500


# -------------------------
# IMPORTAR
# -------------------------
@pases_bp.route('/pases/importar', methods=['POST'])
def importar():
    file = request.files['file']
    if not file or file.filename == '':
        return redirect('/pases')

    try:
        if file.filename.endswith('.csv'):
            df = pd.read_csv(file, sep=None, engine='python')
        else:
            df = pd.read_excel(file, engine='openpyxl')

        df.columns = df.columns.str.strip()

        def clean(v):
            return _clean_val(v)

        mapas = cargar_mapas_despliegue()
        lista = cargar_datos()

        for _, row in df.iterrows():
            tickets_raw = row.get('Tickets') if 'Tickets' in df.columns else row.get('tickets')
            tk = separar_tickets(tickets_raw)

            solicitante_raw = row.get('Solicitante') if 'Solicitante' in df.columns else row.get('desarrolladorbi')
            aprobador_raw = row.get('Aprobador') if 'Aprobador' in df.columns else row.get('liderintegratel')
            ejecutor_raw = row.get('Ejecutor') if 'Ejecutor' in df.columns else row.get('responsablepap')

            desarrollador_hom = traducir_por_nombre(solicitante_raw, mapas["solicitadores_bi"])
            lider_hom = traducir_por_nombre(aprobador_raw, mapas["lider_itg"])
            responsable_hom = traducir_por_nombre(ejecutor_raw, mapas["responsable_pap"])

            fecha_sol_val = formatear_fecha_hora(
                row.get('Solicitado') if 'Solicitado' in df.columns
                else (row.get('fechasolicitado') if 'fechasolicitado' in df.columns else row.get('fecha'))
            )
            fecha_eje_val = formatear_fecha_hora(
                row.get('Ejecución') if 'Ejecución' in df.columns
                else (row.get('Ejecucion') if 'Ejecucion' in df.columns else row.get('fechaejecucion'))
            )
            descripcion_val = clean(
                row.get('Descripción') if 'Descripción' in df.columns
                else (row.get('Descripcion') if 'Descripcion' in df.columns
                      else (row.get('descripcion') if 'descripcion' in df.columns else row.get('name_proceso')))
            )
            estado_tickets_val = clean(
                row.get('Estado tickets') if 'Estado tickets' in df.columns
                else (row.get('Estado Tickets') if 'Estado Tickets' in df.columns
                      else row.get('estado_tickets', ''))
            )
            verificado_val = clean(
                row.get('Verificado') if 'Verificado' in df.columns
                else row.get('verificado', '')
            ) or "Pendiente por verificar"

            link_sp_imp = clean(row.get('link_sharepoint'))
            doc_imp = clean(row.get('Documentación') if 'Documentación' in df.columns else row.get('documentacion')) or link_sp_imp

            item = {
                "id": "",
                "fecha_sistema": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "fechasolicitado": fecha_sol_val,
                "fechaejecucion": fecha_eje_val,
                "entorno": clean(row.get('Entorno') if 'Entorno' in df.columns else row.get('entorno')).lower(),
                "tipo": clean(row.get('Tipo') if 'Tipo' in df.columns else row.get('tipo')),
                "estado_tickets": estado_tickets_val,
                "proceso": clean(row.get('Proceso') if 'Proceso' in df.columns else row.get('proceso')),
                "descripcion": descripcion_val,
                "CTI": clean(row.get('CTI')) or clean(row.get('cti')) or tk["CTI"],
                "TICERT": clean(row.get('TICERT')) or tk["TICERT"],
                "REQI": clean(row.get('REQI')) or tk["REQI"],
                "INCIDENCIA": clean(row.get('INCIDENCIA')) or tk["INCIDENCIA"],
                "PROI": clean(row.get('PROI')) or tk["PROI"],
                "documentacion": doc_imp,
                "link_sharepoint": link_sp_imp or doc_imp,
                "estado": clean(row.get('Estado') if 'Estado' in df.columns else row.get('estado')),
                "desarrolladorbi": desarrollador_hom,
                "liderintegratel": lider_hom,
                "responsablepap": responsable_hom,
                "verificado": verificado_val
            }

            clave_nueva = (
                item["proceso"].strip().lower(),
                item["fechasolicitado"].strip().lower(),
                item["descripcion"].strip().lower()
            )

            found = False
            for i, e in enumerate(lista):
                clave_existente = (
                    str(e.get("proceso", "")).strip().lower(),
                    str(e.get("fechasolicitado", "")).strip().lower(),
                    str(e.get("descripcion", "")).strip().lower()
                )
                if clave_existente == clave_nueva and any(clave_nueva):
                    id_prev = str(e.get("id", ""))
                    item["id"] = id_prev if id_prev.startswith("PaseReg-") else generar_nuevo_id(lista)
                    if not clean(row.get('Verificado') if 'Verificado' in df.columns else row.get('verificado', '')):
                        item["verificado"] = e.get("verificado") or "Pendiente por verificar"
                    lista[i] = item
                    found = True
                    break

            if not found:
                item["id"] = generar_nuevo_id(lista)
                lista.append(item)

        guardar_datos(lista)

    except Exception as e:
        print("Error importación:", e)

    return redirect('/pases')


# -------------------------
# EXPORT CSV
# -------------------------
@pases_bp.route('/pases/exportar/csv')
def exportar_csv():
    df = pd.DataFrame(cargar_datos())
    df = df.reindex(columns=COLUMNAS_ORDENADAS).fillna("")

    output = io.BytesIO()
    df.to_csv(output, index=False, encoding='utf-8-sig')
    output.seek(0)

    return send_file(output, mimetype='text/csv', as_attachment=True,
                     download_name="pases.csv")


# -------------------------
# EXPORT EXCEL
# -------------------------
@pases_bp.route('/pases/exportar/excel')
def exportar_excel():
    df = pd.DataFrame(cargar_datos())
    df = df.reindex(columns=COLUMNAS_ORDENADAS).fillna("")

    output = io.BytesIO()

    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name='Pases')

        ws = writer.sheets['Pases']

        border = Border(
            left=Side(style='thin'),
            right=Side(style='thin'),
            top=Side(style='thin'),
            bottom=Side(style='thin')
        )

        for col in ws.columns:
            max_len = 0
            col_letter = col[0].column_letter

            for cell in col:
                cell.border = border
                if cell.value:
                    max_len = max(max_len, len(str(cell.value)))

            ws.column_dimensions[col_letter].width = max_len + 2

    output.seek(0)

    return send_file(output,
                     mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                     as_attachment=True,
                     download_name="pases.xlsx")