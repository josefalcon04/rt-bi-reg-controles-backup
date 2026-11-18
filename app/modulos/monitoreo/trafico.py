# =========================================================
# MONITOREO DE TRAFICO
# =========================================================

from flask import Blueprint, render_template, jsonify, request
from app.servicios.bases.connection_manager import conectar_netezza
from datetime import date, datetime
from decimal import Decimal


# =========================================================
# BLUEPRINT
# =========================================================

monitoreo_trafico_bp = Blueprint(
    "monitoreo_trafico",
    __name__
)


# =========================================================
# CONSULTAS
# =========================================================

QUERY_CATALOGO_TRAFICO = """
    SELECT
        A.PREFIJO_CARGA,
        CASE
            WHEN A.PREFIJO_CARGA = 'XdrCursaOut'
                THEN 'Diario - 14:00'
            WHEN A.PREFIJO_CARGA = 'XdrCursaIn'
                THEN 'Cada 2 horas'
            WHEN A.PREFIJO_CARGA = 'XdrCursaDATOS'
                THEN 'Cada hora - minuto 20'
            WHEN A.PREFIJO_CARGA = 'XdrCursadoFijo'
                THEN 'Cada 2 horas (horas impares)'
            WHEN A.PREFIJO_CARGA = 'XdrTasadoFijo'
                THEN 'Cada 2 horas (horas impares)'
            WHEN A.PREFIJO_CARGA = 'XdrTasFa_Fija'
                THEN 'Diario - 07:30'
            WHEN A.PREFIJO_CARGA = 'Edr'
                THEN 'Cada hora - minuto 10'
            WHEN A.PREFIJO_CARGA = 'XdeIli'
                THEN 'Cada hora - minuto 20'
            WHEN A.PREFIJO_CARGA = 'XdeTas'
                THEN 'Cada hora - minuto 20'
            WHEN A.PREFIJO_CARGA IN (
                'INT', 'LL_AXE', 'LL_NEAX', 'MM4',
                'TR_5ESS_UTYPE', 'TR_5ESS_NUTYPE',
                'TR_AXE', 'TR_CPSA', 'TR_NEAX', 'TR_TETULAR'
            )
                THEN 'Diario 05:00'
            WHEN A.PREFIJO_CARGA = 'NAP'
                THEN 'Diario 04:00'
            WHEN A.PREFIJO_CARGA IN (
                'Repro_XdrCursaFijo',
                'Repro_XdrTasadFijo',
                'Repro_MM4VOLTE'
            )
                THEN 'A demanda'
            ELSE 'Sin trazabilidad'
        END AS FRECUENCIA,
        A.FLAG_ORQUESTA,
        A.NOMBRE_INPUT,
        A.EXTENSION,
        B.SEPARADOR,
        B.CAMPOS_CREACION
    FROM MPER_DATA..CONFIG_ORQUESTA A
    LEFT JOIN MPER_DATA..CONFIG_STAGE B
        ON TRIM(UPPER(A.PREFIJO_CARGA)) =
           TRIM(UPPER(B.PREFIJO_CARGA))
    ORDER BY A.PREFIJO_CARGA
"""


# La consulta se limita al año actual mediante un rango de fechas.
# Se usa un límite superior exclusivo para incluir todo el 31 de diciembre.
QUERY_ARCHIVOS_PROCESADOS = """
    SELECT
        A.ID_LOG,
        A.TIPO_CARGA,
        A.NOMBRE_PLANO,
        A.CANTIDAD_PLANO,
        A.NOMBRE_TABLA,
        A.CANTIDAD_TABLA,
        A.FECHA_HORA_INI AS FECHA_HORA_INI_STAGE,
        A.FECHA_HORA_FIN AS FECHA_HORA_FIN_STAGE,
        A.ESTADO AS ESTADO_STAGE,
        A.CANTIDAD_REJECTADOS,
        A.NOMBRE_PLANO_REJECTADO,
        B.CANTIDAD_INSERTADO_FIN,
        B.FECHA_HORA_INI AS FECHA_HORA_INI_FINAL,
        B.FECHA_HORA_FIN AS FECHA_HORA_FIN_FINAL,
        B.ESTADO AS ESTADO_FINAL,
        B.MENSAJE_ERROR
    FROM MPER_DATA..LOG_CARGA_STAGE A
    LEFT JOIN MPER_DATA..LOG_CARGA_FINAL B
        ON A.ID_LOG = B.ID_LOG
    WHERE A.FECHA_HORA_INI >= '{fecha_inicio}'
      AND A.FECHA_HORA_INI < '{fecha_fin}'
    ORDER BY A.FECHA_HORA_INI DESC
"""

QUERY_BUSQUEDA_ARCHIVOS = """
    SELECT
        A.ID_LOG,
        A.TIPO_CARGA,
        A.NOMBRE_PLANO,
        A.CANTIDAD_PLANO,
        A.NOMBRE_TABLA,
        A.CANTIDAD_TABLA,
        A.FECHA_HORA_INI AS FECHA_HORA_INI_STAGE,
        A.FECHA_HORA_FIN AS FECHA_HORA_FIN_STAGE,
        A.ESTADO AS ESTADO_STAGE,
        A.CANTIDAD_REJECTADOS,
        A.NOMBRE_PLANO_REJECTADO,
        B.CANTIDAD_INSERTADO_FIN,
        B.FECHA_HORA_INI AS FECHA_HORA_INI_FINAL,
        B.FECHA_HORA_FIN AS FECHA_HORA_FIN_FINAL,
        B.ESTADO AS ESTADO_FINAL,
        B.MENSAJE_ERROR
    FROM MPER_DATA..LOG_CARGA_STAGE A
    LEFT JOIN MPER_DATA..LOG_CARGA_FINAL B
        ON A.ID_LOG = B.ID_LOG
    WHERE (
        UPPER(COALESCE(A.NOMBRE_PLANO, '')) LIKE UPPER('%{buscar}%')
        OR UPPER(COALESCE(A.NOMBRE_TABLA, '')) LIKE UPPER('%{buscar}%')
        OR UPPER(COALESCE(A.TIPO_CARGA, '')) LIKE UPPER('%{buscar}%')
        OR UPPER(COALESCE(A.NOMBRE_PLANO_REJECTADO, '')) LIKE UPPER('%{buscar}%')
        OR CAST(A.ID_LOG AS VARCHAR(50)) LIKE '%{buscar}%'
    )
    ORDER BY A.FECHA_HORA_INI DESC
    LIMIT 100
"""


# =========================================================
# UTILIDADES
# =========================================================

def _serializar_valor(valor):
    """Convierte tipos devueltos por el driver a valores JSON."""
    if isinstance(valor, (datetime, date)):
        return valor.strftime("%Y-%m-%d %H:%M:%S") if isinstance(
            valor, datetime
        ) else valor.strftime("%Y-%m-%d")

    if isinstance(valor, Decimal):
        return float(valor)

    return valor


def _ejecutar_consulta(cursor, query):
    """Ejecuta una consulta y devuelve filas como diccionarios."""
    cursor.execute(query)

    columnas = [columna[0].lower() for columna in cursor.description]
    filas = cursor.fetchall()

    return [
        {
            columnas[indice]: _serializar_valor(valor)
            for indice, valor in enumerate(fila)
        }
        for fila in filas
    ]


# =========================================================
# OBTENER INFORMACION DE TRAFICO
# =========================================================

def obtener_datos_trafico(buscar=None):
    """
    Sin búsqueda: devuelve archivos de la semana en curso (lunes a lunes).
    Con búsqueda: busca en el histórico completo, sin restringir la semana.
    """
    conn = None
    cursor = None

    try:
        conn = conectar_netezza()
        cursor = conn.cursor()

        # 1. Catálogo completo de prefijos
        catalogo = _ejecutar_consulta(cursor, QUERY_CATALOGO_TRAFICO)

        hoy = date.today()
        # Lunes como inicio de semana; límite superior exclusivo: lunes siguiente.
        from datetime import timedelta
        inicio_semana = hoy - timedelta(days=hoy.weekday())
        fin_semana = inicio_semana + timedelta(days=7)

        if buscar:
            # Escapar comillas simples para evitar alterar la consulta SQL.
            termino = buscar.strip().replace("'", "''")
            query_archivos = QUERY_BUSQUEDA_ARCHIVOS.format(buscar=termino)
            archivos = _ejecutar_consulta(cursor, query_archivos)
            tipo_consulta = "historico"
        else:
            query_archivos = QUERY_ARCHIVOS_PROCESADOS.format(
                fecha_inicio=inicio_semana.strftime("%Y-%m-%d"),
                fecha_fin=fin_semana.strftime("%Y-%m-%d")
            )
            archivos = _ejecutar_consulta(cursor, query_archivos)
            tipo_consulta = "semana_actual"

        return {
            "ok": True,
            "catalogo": catalogo,
            "archivos": archivos,
            "total_catalogo": len(catalogo),
            "total_archivos": len(archivos),
            "tipo_consulta": tipo_consulta,
            "busqueda": buscar or "",
            "periodo_inicio": inicio_semana.strftime("%Y-%m-%d"),
            "periodo_fin": (fin_semana - timedelta(days=1)).strftime("%Y-%m-%d"),
            "limite_busqueda_historica": 100 if buscar else None,
            "fuentes": {
                "catalogo": [
                    "MPER_DATA..CONFIG_ORQUESTA",
                    "MPER_DATA..CONFIG_STAGE"
                ],
                "archivos": [
                    "MPER_DATA..LOG_CARGA_STAGE",
                    "MPER_DATA..LOG_CARGA_FINAL"
                ]
            }
        }

    except Exception as e:
        print("==========================================")
        print("[ERROR MONITOREO TRAFICO]")
        print(str(e))
        print("==========================================")

        return {
            "ok": False,
            "error": str(e),
            "catalogo": [],
            "archivos": [],
            "total_catalogo": 0,
            "total_archivos": 0
        }

    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


# =========================================================
# PANTALLA PRINCIPAL
# =========================================================

@monitoreo_trafico_bp.route("/trafico")
def monitoreo_trafico():
    """
    Renderiza la pestaña de monitoreo de tráfico.
    """
    return render_template("trafico.html")


# =========================================================
# API: DATOS DE TRAFICO
# =========================================================

@monitoreo_trafico_bp.route("/trafico/datos")
def trafico_datos():
    """
    Devuelve el catálogo de tráfico y los archivos procesados
    para que trafico.html los consuma mediante fetch().
    """
    termino = request.args.get("buscar", "").strip()
    datos = obtener_datos_trafico(buscar=termino or None)

    status_code = 200 if datos["ok"] else 500
    return jsonify(datos), status_code
