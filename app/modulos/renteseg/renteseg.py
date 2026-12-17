import logging
from datetime import datetime

import pandas as pd
from flask import Blueprint, jsonify, render_template, request

from app.servicios.bases.connection_manager import conectar_netezza
from .renteseg_tendencia_ra import (
    consultar_tendencia_ra,
    consultar_tendencia_estado_ra,
    consultar_documento_ra,
    consultar_matriz_estado_dia_ra
)

logger = logging.getLogger(__name__)

renteseg_bp = Blueprint(
    "renteseg",
    __name__,
    template_folder="templates"
)


def _validar_fechas():
    """Valida fechas recibidas desde los filtros del dashboard."""
    desde = request.args.get("desde", "2026-01-01")
    hasta = request.args.get("hasta", "2026-12-31")

    try:
        fecha_desde = datetime.strptime(desde, "%Y-%m-%d").date()
        fecha_hasta = datetime.strptime(hasta, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        raise ValueError("Formato de fecha inválido. Utilice YYYY-MM-DD.")

    if fecha_desde > fecha_hasta:
        raise ValueError("La fecha desde no puede ser mayor que la fecha hasta.")

    return fecha_desde.strftime("%Y%m%d"), fecha_hasta.strftime("%Y%m%d")


def _consultar_netezza(sql):
    """
    Ejecuta una consulta usando la conexión centralizada del proyecto.
    Devuelve un DataFrame y cierra la conexión al finalizar.
    """
    conexion = None
    try:
        conexion = conectar_netezza()
        if conexion is None:
            raise ConnectionError("No se pudo obtener conexión a Netezza.")

        return pd.read_sql(sql, conexion)

    finally:
        if conexion is not None:
            conexion.close()


def _consultar_resumen(fecha_desde, fecha_hasta):
    """
    Query 1: resumen diario de registros reportados y errores.
    Se conserva el filtro IDPROCESO = 'RA' del SQL proporcionado.
    """
    sql = f"""
        SELECT
            CAST(
                SUBSTR(FECHA_PROCESO, 1, 4) || '-' ||
                SUBSTR(FECHA_PROCESO, 5, 2) || '-' ||
                SUBSTR(FECHA_PROCESO, 7, 2)
                AS DATE
            ) AS FECHA_PROCESO,
            IDPROCESO,
            SUM(TOTAL_RA) AS TOTAL_RA,
            SUM(TOTAL_ERRORES) AS TOTAL_ERRORES
        FROM PROD_REGU_RTS_DATA..T_RTS_RAERRORES
        WHERE IDPROCESO = 'RA'
          AND FECHA_PROCESO BETWEEN '{fecha_desde}' AND '{fecha_hasta}'
        GROUP BY 1, 2
        ORDER BY 1 DESC
    """
    return _consultar_netezza(sql)


def _consultar_campos(fecha_desde, fecha_hasta):
    """
    Query 2: errores por fecha y campo, cruzados con el catálogo.
    Mantiene la comparación por POSITION utilizada y validada en Netezza.
    """
    sql = f"""
        SELECT
            CAST(
                SUBSTR(FECHA_PROCESO, 1, 4) || '-' ||
                SUBSTR(FECHA_PROCESO, 5, 2) || '-' ||
                SUBSTR(FECHA_PROCESO, 7, 2)
                AS DATE
            ) AS FECHA_PROCESO,
            CAMPO,
            SUM(TOTAL_ERRORES) AS TOTAL_ERRORES
        FROM
        (
            SELECT
                B.FECHA_PROCESO,
                C.CAMPO,
                C.CODIGO_ERROR,
                SUM(B.TOTAL_ERRORES) AS TOTAL_ERRORES
            FROM PROD_REGU_RTS_DATA..T_RTS_RAERRORES B
            INNER JOIN PROD_REGU_RTS_DATA..CATALOGOS_ERRORES_RTS C
                ON POSITION(
                    CAST(',' AS VARCHAR(1)) || TRIM(C.CODIGO_ERROR) ||
                    CAST(',' AS VARCHAR(1))
                    IN
                    CAST(',' AS VARCHAR(1)) || TRIM(B.CODIGO_ERROR) ||
                    CAST(',' AS VARCHAR(1))
                ) > 0
            WHERE B.IDPROCESO = 'RA'
              AND B.FECHA_PROCESO BETWEEN '{fecha_desde}' AND '{fecha_hasta}'
              AND B.CODIGO_ERROR <> '0000000000'
            GROUP BY
                B.FECHA_PROCESO,
                C.CAMPO,
                C.CODIGO_ERROR
        ) AS X
        GROUP BY 1, 2
        ORDER BY 1 DESC
    """
    return _consultar_netezza(sql)


def _normalizar_dataframe(df):
    """Convierte fechas y valores NumPy a tipos serializables por jsonify."""
    if df.empty:
        return []

    df = df.copy()
    for columna in df.columns:
        if pd.api.types.is_datetime64_any_dtype(df[columna]):
            df[columna] = df[columna].dt.strftime("%Y-%m-%d")
        else:
            df[columna] = df[columna].where(pd.notnull(df[columna]), None)

    return df.to_dict(orient="records")


@renteseg_bp.route("/calidad-dato/renteseg", methods=["GET"])
def index():
    return render_template("renteseg.html")


@renteseg_bp.route("/calidad-dato/renteseg/data", methods=["GET"])
def data():
    """Endpoint AJAX que alimenta KPIs, gráficos y matriz del dashboard."""
    try:
        fecha_desde, fecha_hasta = _validar_fechas()

        df_resumen = _consultar_resumen(fecha_desde, fecha_hasta)
        df_campos = _consultar_campos(fecha_desde, fecha_hasta)

        if not df_resumen.empty:
            df_resumen["FECHA_PROCESO"] = pd.to_datetime(
                df_resumen["FECHA_PROCESO"]
            )
            for columna in ("TOTAL_RA", "TOTAL_ERRORES"):
                df_resumen[columna] = pd.to_numeric(
                    df_resumen[columna], errors="coerce"
                ).fillna(0)

        if not df_campos.empty:
            df_campos["FECHA_PROCESO"] = pd.to_datetime(
                df_campos["FECHA_PROCESO"]
            )
            df_campos["TOTAL_ERRORES"] = pd.to_numeric(
                df_campos["TOTAL_ERRORES"], errors="coerce"
            ).fillna(0)

        return jsonify({
            "success": True,
            "resumen": _normalizar_dataframe(df_resumen),
            "campos": _normalizar_dataframe(df_campos)
        })

    except ValueError as exc:
        return jsonify({"success": False, "error": str(exc)}), 400

    except Exception as exc:
        logger.exception("Error al cargar dashboard RENTESEG")
        return jsonify({
            "success": False,
            "error": "No se pudo consultar la información de RENTESEG.",
            "detail": str(exc)
        }), 500


@renteseg_bp.route("/calidad-dato/renteseg/tendencia-ra/data", methods=["GET"])
def tendencia_ra_data():
    """Endpoint AJAX del primer gráfico de tendencias RA."""
    try:
        fecha_desde, fecha_hasta = _validar_fechas()
        df = consultar_tendencia_ra(fecha_desde, fecha_hasta)

        if not df.empty:
            df["FECHA_PROCESO"] = pd.to_datetime(df["FECHA_PROCESO"])
            for columna in ("TOTAL_RA", "TOTAL_ERRORES"):
                df[columna] = pd.to_numeric(
                    df[columna], errors="coerce"
                ).fillna(0)

        return jsonify({
            "success": True,
            "detalle": _normalizar_dataframe(df)
        })

    except ValueError as exc:
        return jsonify({"success": False, "error": str(exc)}), 400

    except Exception as exc:
        logger.exception("Error al cargar tendencia RA")
        return jsonify({
            "success": False,
            "error": "No se pudo consultar la tendencia del registro de abonados.",
            "detail": str(exc)
        }), 500


@renteseg_bp.route("/calidad-dato/renteseg/tendencia-ra/estado/data", methods=["GET"])
def tendencia_ra_estado_data():
    """Endpoint AJAX del segundo gráfico: tendencia diaria por estado."""
    try:
        fecha_desde, fecha_hasta = _validar_fechas()
        df = consultar_tendencia_estado_ra(fecha_desde, fecha_hasta)

        if not df.empty:
            df["FECHA_PROCESO"] = pd.to_datetime(df["FECHA_PROCESO"])
            df["TOTAL_RA"] = pd.to_numeric(
                df["TOTAL_RA"], errors="coerce"
            ).fillna(0)

        return jsonify({
            "success": True,
            "estados": _normalizar_dataframe(df)
        })

    except ValueError as exc:
        return jsonify({"success": False, "error": str(exc)}), 400

    except Exception as exc:
        logger.exception("Error al cargar tendencia diaria por estado RA")
        return jsonify({
            "success": False,
            "error": "No se pudo consultar la tendencia diaria por estado.",
            "detail": str(exc)
        }), 500



@renteseg_bp.route("/calidad-dato/renteseg/tendencia-ra/documento/data", methods=["GET"])
def tendencia_ra_documento_data():
    """Endpoint AJAX del tercer gráfico: dona por tipo de documento."""
    try:
        fecha_desde, fecha_hasta = _validar_fechas()
        df = consultar_documento_ra(fecha_desde, fecha_hasta)

        if not df.empty:
            df["FECHA_PROCESO"] = pd.to_datetime(df["FECHA_PROCESO"])
            df["TOTAL_RA"] = pd.to_numeric(
                df["TOTAL_RA"], errors="coerce"
            ).fillna(0)

        return jsonify({
            "success": True,
            "documentos": _normalizar_dataframe(df)
        })

    except ValueError as exc:
        return jsonify({"success": False, "error": str(exc)}), 400

    except Exception as exc:
        logger.exception("Error al cargar distribución RA por documento")
        return jsonify({
            "success": False,
            "error": "No se pudo consultar la distribución por tipo de documento.",
            "detail": str(exc)
        }), 500



@renteseg_bp.route("/calidad-dato/renteseg/tendencia-ra/matriz/data", methods=["GET"])
def tendencia_ra_matriz_data():
    """Endpoint AJAX del cuarto gráfico: matriz por estado y día."""
    try:
        fecha_desde, fecha_hasta = _validar_fechas()
        df = consultar_matriz_estado_dia_ra(fecha_desde, fecha_hasta)

        if not df.empty:
            df["FECHA_PROCESO"] = pd.to_datetime(df["FECHA_PROCESO"])
            df["TOTAL_RA"] = pd.to_numeric(
                df["TOTAL_RA"], errors="coerce"
            ).fillna(0)

        return jsonify({
            "success": True,
            "matriz": _normalizar_dataframe(df)
        })

    except ValueError as exc:
        return jsonify({"success": False, "error": str(exc)}), 400

    except Exception as exc:
        logger.exception("Error al cargar matriz RA por estado y día")
        return jsonify({
            "success": False,
            "error": "No se pudo consultar el detalle por estado y día.",
            "detail": str(exc)
        }), 500
