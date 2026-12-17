
from flask import Blueprint, render_template, request, jsonify
from app.servicios.bases.connection_manager import conectar_teradata

import pandas as pd
import json
import re
from datetime import date


# ============================================================
# BLUEPRINT
# ============================================================

devoluciones_fijas_bp = Blueprint(
    "devoluciones_fijas",
    __name__
)


# ============================================================
# CONFIGURACION
# ============================================================

TABLA = "PE_PROD_ESL_VIEW.VW_DEVOL_TRAZABILIDAD"

COLUMNAS = [
    "NRO_TICKET",
    "REGISTROS",
    "NUM_SERVICIOS",
    "SERV_NO_EXISTE",
    "SERV_NO_VIGENTE",
    "NO_TIENE_SERVICIO",
    "AVERIA_MAYOR_60D",
    "SERVICIOS_ENCONTRADOS",
    "SIN_RENTA",
    "VOZ_FIJA",
    "SERVICIOS_DEVOLVER_MONTO_0",
    "SERVICIOS_DEVOLVER",
    "MONTO_POR_DEVOLVER",
    "CANTIDAD_DEVUELTO",
    "MONTO_DEVUELTO",
    "CANTIDAD_RECHAZADO",
    "MONTO_RECHAZADO",
    "PERIODO",
    "FECHA_PROCESO"
]

COLUMNAS_NUMERICAS = [
    "REGISTROS",
    "NUM_SERVICIOS",
    "SERV_NO_EXISTE",
    "SERV_NO_VIGENTE",
    "NO_TIENE_SERVICIO",
    "AVERIA_MAYOR_60D",
    "SERVICIOS_ENCONTRADOS",
    "SIN_RENTA",
    "VOZ_FIJA",
    "SERVICIOS_DEVOLVER_MONTO_0",
    "SERVICIOS_DEVOLVER",
    "MONTO_POR_DEVOLVER",
    "CANTIDAD_DEVUELTO",
    "MONTO_DEVUELTO",
    "CANTIDAD_RECHAZADO",
    "MONTO_RECHAZADO"
]


# ============================================================
# CONEXION Y CONSULTA TERADATA
# ============================================================

def obtener_datos(fecha_desde=None, fecha_hasta=None):

    conn = None

    try:

        query = f"""
            SELECT
                {', '.join(COLUMNAS)}
            FROM {TABLA}
        """

        condiciones = []

        if fecha_desde:

            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", fecha_desde):
                raise ValueError("Fecha inicial inválida")

            date.fromisoformat(fecha_desde)

            condiciones.append(
                f"FECHA_PROCESO >= DATE '{fecha_desde}'"
            )

        else:

            condiciones.append(
                "FECHA_PROCESO >= ADD_MONTHS(CURRENT_DATE, -12)"
            )

        if fecha_hasta:

            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", fecha_hasta):
                raise ValueError("Fecha final inválida")

            date.fromisoformat(fecha_hasta)

            condiciones.append(
                f"FECHA_PROCESO < DATE '{fecha_hasta}' + 1"
            )

        if condiciones:
            query += " WHERE " + " AND ".join(condiciones)

        query += " ORDER BY FECHA_PROCESO DESC"

        conn = conectar_teradata()

        df = pd.read_sql(query, conn)

        df.columns = df.columns.str.upper()

        if df.empty:
            return pd.DataFrame(columns=COLUMNAS)

        # Normalizar campos numéricos
        for col in COLUMNAS_NUMERICAS:

            df[col] = pd.to_numeric(
                df[col],
                errors="coerce"
            ).fillna(0)

        # Normalizar fechas
        df["FECHA_PROCESO"] = pd.to_datetime(
            df["FECHA_PROCESO"],
            errors="coerce"
        )

        df = df.dropna(
            subset=["FECHA_PROCESO"]
        )

        # Orden cronológico para los gráficos
        df = df.sort_values("FECHA_PROCESO")

        return df

    except Exception as e:

        print(
            "[DEVOLUCIONES FIJAS] Error Teradata:",
            str(e)
        )

        raise

    finally:

        if conn is not None:
            conn.close()


# ============================================================
# UTILIDADES
# ============================================================

def numero(valor):

    if pd.isna(valor):
        return 0

    return float(valor)


def entero(valor):

    return int(numero(valor))


def preparar_json(df):

    if df.empty:
        return []

    registros = df.copy()

    registros["FECHA_PROCESO"] = (
        registros["FECHA_PROCESO"]
        .dt.strftime("%Y-%m-%d")
    )

    # Convierte NaN y tipos NumPy a valores JSON válidos
    return json.loads(
        registros.to_json(
            orient="records",
            force_ascii=False
        )
    )


# ============================================================
# KPI PRINCIPALES
# ============================================================

def calcular_kpis(df):

    if df.empty:

        return {
            "tickets": 0,
            "registros": 0,
            "servicios": 0,
            "servicios_encontrados": 0,
            "servicios_devolver": 0,
            "monto_por_devolver": 0,
            "cantidad_devuelto": 0,
            "monto_devuelto": 0,
            "cantidad_rechazado": 0,
            "monto_rechazado": 0,
            "pendientes": 0,
            "monto_pendiente": 0
        }

    monto_por_devolver = numero(
        df["MONTO_POR_DEVOLVER"].sum()
    )

    monto_devuelto = numero(
        df["MONTO_DEVUELTO"].sum()
    )

    monto_rechazado = numero(
        df["MONTO_RECHAZADO"].sum()
    )

    pendientes = max(
        0,
        entero(
            df["SERVICIOS_DEVOLVER"].sum()
            - df["CANTIDAD_DEVUELTO"].sum()
            - df["CANTIDAD_RECHAZADO"].sum()
        )
    )

    monto_pendiente = max(
        0,
        monto_por_devolver
        - monto_devuelto
        - monto_rechazado
    )

    return {

        "tickets": int(
            df["NRO_TICKET"].nunique()
        ),

        "registros": entero(
            df["REGISTROS"].sum()
        ),

        "servicios": entero(
            df["NUM_SERVICIOS"].sum()
        ),

        "servicios_encontrados": entero(
            df["SERVICIOS_ENCONTRADOS"].sum()
        ),

        "servicios_devolver": entero(
            df["SERVICIOS_DEVOLVER"].sum()
        ),

        "monto_por_devolver": monto_por_devolver,

        "cantidad_devuelto": entero(
            df["CANTIDAD_DEVUELTO"].sum()
        ),

        "monto_devuelto": monto_devuelto,

        "cantidad_rechazado": entero(
            df["CANTIDAD_RECHAZADO"].sum()
        ),

        "monto_rechazado": monto_rechazado,

        "pendientes": pendientes,

        "monto_pendiente": monto_pendiente
    }


# ============================================================
# EVOLUCION MENSUAL
# ============================================================

def grafico_mensual(df):

    if df.empty:
        return []

    resultado = (
        df.assign(
            PERIODO_GRAFICO=df[
                "FECHA_PROCESO"
            ].dt.strftime("%Y-%m")
        )
        .groupby("PERIODO_GRAFICO")
        .agg({
            "MONTO_POR_DEVOLVER": "sum",
            "MONTO_DEVUELTO": "sum",
            "MONTO_RECHAZADO": "sum"
        })
        .reset_index()
        .sort_values("PERIODO_GRAFICO")
    )

    resultado = resultado.rename(
        columns={
            "PERIODO_GRAFICO": "periodo"
        }
    )

    return json.loads(
        resultado.to_json(orient="records")
    )


# ============================================================
# EVOLUCION DIARIA
# ============================================================

def grafico_diario(df):

    if df.empty:
        return []

    resultado = (
        df.assign(
            FECHA_GRAFICO=df[
                "FECHA_PROCESO"
            ].dt.strftime("%Y-%m-%d")
        )
        .groupby("FECHA_GRAFICO")
        .agg({
            "MONTO_POR_DEVOLVER": "sum",
            "MONTO_DEVUELTO": "sum",
            "MONTO_RECHAZADO": "sum"
        })
        .reset_index()
        .sort_values("FECHA_GRAFICO")
    )

    resultado = resultado.rename(
        columns={
            "FECHA_GRAFICO": "fecha"
        }
    )

    return json.loads(
        resultado.to_json(orient="records")
    )


# ============================================================
# CAUSAS DE NO DEVOLUCION
# ============================================================

def grafico_causas(df):

    causas = {

        "Servicio no existe":
            "SERV_NO_EXISTE",

        "Servicio no vigente":
            "SERV_NO_VIGENTE",

        "No tiene servicio":
            "NO_TIENE_SERVICIO",

        "Avería mayor a 60 días":
            "AVERIA_MAYOR_60D",

        "Sin renta":
            "SIN_RENTA",

        "Devolución con monto cero":
            "SERVICIOS_DEVOLVER_MONTO_0"
    }

    resultado = []

    for nombre, columna in causas.items():

        resultado.append({

            "causa": nombre,

            "cantidad": entero(
                df[columna].sum()
            )

        })

    return sorted(
        resultado,
        key=lambda x: x["cantidad"],
        reverse=True
    )


# ============================================================
# RESULTADOS DE DEVOLUCION
# ============================================================

def grafico_resultados(df):

    if df.empty:
        return []

    cantidad_devuelto = entero(
        df["CANTIDAD_DEVUELTO"].sum()
    )

    cantidad_rechazado = entero(
        df["CANTIDAD_RECHAZADO"].sum()
    )

    cantidad_pendiente = max(
        0,
        entero(
            df["SERVICIOS_DEVOLVER"].sum()
            - cantidad_devuelto
            - cantidad_rechazado
        )
    )

    return [

        {
            "estado": "Devuelto",
            "cantidad": cantidad_devuelto,
            "monto": numero(
                df["MONTO_DEVUELTO"].sum()
            )
        },

        {
            "estado": "Rechazado",
            "cantidad": cantidad_rechazado,
            "monto": numero(
                df["MONTO_RECHAZADO"].sum()
            )
        },

        {
            "estado": "Pendiente",
            "cantidad": cantidad_pendiente,
            "monto": max(
                0,
                numero(
                    df["MONTO_POR_DEVOLVER"].sum()
                    - df["MONTO_DEVUELTO"].sum()
                    - df["MONTO_RECHAZADO"].sum()
                )
            )
        }

    ]


# ============================================================
# DASHBOARD PRINCIPAL
# ============================================================

@devoluciones_fijas_bp.route(
    "/devoluciones/fijas"
)
def dashboard_fijas():

    return render_template(
        "devoluciones_fija.html"
    )


# ============================================================
# API DEL DASHBOARD
# ============================================================

@devoluciones_fijas_bp.route(
    "/devoluciones/fijas/data"
)
def data_fijas():

    try:

        fecha_desde = request.args.get("desde")
        fecha_hasta = request.args.get("hasta")

        # Validar rango de fechas
        if fecha_desde:
            date.fromisoformat(fecha_desde)

        if fecha_hasta:
            date.fromisoformat(fecha_hasta)

        if fecha_desde and fecha_hasta:

            if date.fromisoformat(fecha_desde) > date.fromisoformat(fecha_hasta):

                return jsonify({
                    "error": "La fecha inicial no puede ser mayor que la final"
                }), 400

        df = obtener_datos(
            fecha_desde,
            fecha_hasta
        )

        # Tabla limitada a 500 registros
        detalle = (
            df.sort_values(
                "FECHA_PROCESO",
                ascending=False
            )
            .head(500)
        )

        respuesta = {

            "kpis": calcular_kpis(df),

            "evolucion": grafico_mensual(df),

            "evolucion_diaria": grafico_diario(df),

            "causas": grafico_causas(df),

            "resultados": grafico_resultados(df),

            "detalle": preparar_json(detalle),

            "total_filas": len(df),

            "detalle_limitado": len(df) > 500

        }

        return jsonify(respuesta)

    except ValueError as e:

        return jsonify({
            "error": str(e)
        }), 400

    except Exception as e:

        print(
            "[DEVOLUCIONES FIJAS API]",
            str(e)
        )

        return jsonify({
            "error": "No se pudo obtener información de Teradata"
        }), 500


# ============================================================
# PERIODOS DISPONIBLES
# ============================================================

@devoluciones_fijas_bp.route(
    "/devoluciones/fijas/periodos"
)
def periodos_fijas():

    conn = None

    try:

        query = f"""
            SELECT
                CAST(FECHA_PROCESO AS DATE) AS FECHA
            FROM {TABLA}
            GROUP BY 1
            ORDER BY 1 DESC
        """

        conn = conectar_teradata()

        df = pd.read_sql(query, conn)

        if df.empty:
            return jsonify([])

        df["FECHA"] = pd.to_datetime(
            df["FECHA"],
            errors="coerce"
        )

        fechas = (
            df["FECHA"]
            .dropna()
            .dt.strftime("%Y-%m-%d")
            .tolist()
        )

        return jsonify({
            "fechas": fechas
        })

    except Exception as e:

        print(
            "[PERIODOS FIJAS]",
            str(e)
        )

        return jsonify({
            "error": "No se pudieron consultar los periodos"
        }), 500

    finally:

        if conn is not None:
            conn.close()
