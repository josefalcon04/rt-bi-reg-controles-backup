"""
Consultas del dashboard de tendencias RENTESEG.
Este módulo NO crea Blueprint ni registra rutas.
Las rutas se registran desde renteseg.py.
"""
import pandas as pd
from app.servicios.bases.connection_manager import conectar_netezza


def _consultar_netezza(sql):
    conexion = None
    try:
        conexion = conectar_netezza()
        if conexion is None:
            raise ConnectionError("No se pudo obtener conexión a Netezza.")
        return pd.read_sql(sql, conexion)
    finally:
        if conexion is not None:
            conexion.close()


def consultar_tendencia_ra(fecha_desde, fecha_hasta):
    """
    Detalle para el primer gráfico de tendencia.
    Se conserva la lógica del SQL del usuario y se agrega TIPO_ABONADO
    al nivel de agrupación para mostrar el desglose contextual en el tooltip.
    """
    sql = f"""
        SELECT
            CAST(
                SUBSTR(FECHA_PROCESO, 1, 4) || '-' ||
                SUBSTR(FECHA_PROCESO, 5, 2) || '-' ||
                SUBSTR(FECHA_PROCESO, 7, 2)
                AS DATE
            ) AS FECHA_PROCESO,
            MODALIDAD_CONTRATO,
            ESTADO_SERVICIO,
            ESTADO_SERVICIO_ACT,
            TIPO_ABONADO,
            SUM(TOTAL_RA) AS TOTAL_RA,
            SUM(TOTAL_ERRORES) AS TOTAL_ERRORES
        FROM
        (
            SELECT
                ID_RA,
                CASE
                    WHEN TIPO_ABONADO = '1' THEN 'Persona Natural'
                    WHEN TIPO_ABONADO = '2' THEN 'Persona Juridica'
                    ELSE 'Otro'
                END AS TIPO_ABONADO,
                CASE
                    WHEN MODALIDAD_CONTRATO = '1' THEN 'Prepago'
                    WHEN MODALIDAD_CONTRATO = '2' THEN 'Postpago'
                    WHEN MODALIDAD_CONTRATO = '3' THEN 'Control'
                    ELSE 'Sin modalidad'
                END AS MODALIDAD_CONTRATO,
                CASE
                    WHEN ESTADO_SERVICIO = '1' THEN 'Activo'
                    WHEN ESTADO_SERVICIO = '2' THEN 'Suspendido'
                    WHEN ESTADO_SERVICIO = '3' THEN 'Con Corte'
                    WHEN ESTADO_SERVICIO = '4' THEN 'Baja'
                    WHEN ESTADO_SERVICIO = '5' THEN 'Previo Activacion'
                    WHEN ESTADO_SERVICIO = '0' THEN 'Sin Asignar'
                    ELSE 'Sin estado'
                END AS ESTADO_SERVICIO,
                CASE
                    WHEN ESTADO_SERVICIO_ACT = '1' THEN 'Activo'
                    WHEN ESTADO_SERVICIO_ACT = '2' THEN 'Suspendido'
                    WHEN ESTADO_SERVICIO_ACT = '3' THEN 'Con Corte'
                    WHEN ESTADO_SERVICIO_ACT = '4' THEN 'Baja'
                    WHEN ESTADO_SERVICIO_ACT = '5' THEN 'Previo Activacion'
                    WHEN ESTADO_SERVICIO_ACT = '0' THEN 'Sin Asignar'
                    WHEN ESTADO_SERVICIO_ACT = '10' THEN 'Alta'
                    ELSE 'Sin estado'
                END AS ESTADO_SERVICIO_ACT,
                FECHA_PROCESO,
                TOTAL_RA,
                TOTAL_ERRORES
            FROM PROD_REGU_RTS_DATA..T_RTS_RAERRORES
            WHERE IDPROCESO = 'RA'
              AND FECHA_PROCESO BETWEEN '{fecha_desde}' AND '{fecha_hasta}'
        ) AS X
        GROUP BY 1, 2, 3, 4, 5
        ORDER BY 1 DESC, 2 DESC, 3, 4, 5
    """
    return _consultar_netezza(sql)



def consultar_tendencia_estado_ra(fecha_desde, fecha_hasta):
    """Datos diarios de TOTAL_RA agrupados por ESTADO_SERVICIO_ACT."""
    sql = f"""
        SELECT
            CAST(
                SUBSTR(FECHA_PROCESO, 1, 4) || '-' ||
                SUBSTR(FECHA_PROCESO, 5, 2) || '-' ||
                SUBSTR(FECHA_PROCESO, 7, 2)
                AS DATE
            ) AS FECHA_PROCESO,
            ESTADO_SERVICIO_ACT,
            SUM(TOTAL_RA) AS TOTAL_RA
        FROM
        (
            SELECT
                CASE
                    WHEN ESTADO_SERVICIO_ACT = '1' THEN 'Activo'
                    WHEN ESTADO_SERVICIO_ACT = '2' THEN 'Suspendido'
                    WHEN ESTADO_SERVICIO_ACT = '3' THEN 'Con Corte'
                    WHEN ESTADO_SERVICIO_ACT = '4' THEN 'Baja'
                    WHEN ESTADO_SERVICIO_ACT = '5' THEN 'Previo Activacion'
                    WHEN ESTADO_SERVICIO_ACT = '0' THEN 'Sin Asignar'
                    WHEN ESTADO_SERVICIO_ACT = '10' THEN 'Alta'
                    ELSE 'Sin estado'
                END AS ESTADO_SERVICIO_ACT,
                FECHA_PROCESO,
                TOTAL_RA
            FROM PROD_REGU_RTS_DATA..T_RTS_RAERRORES
            WHERE IDPROCESO = 'RA'
              AND FECHA_PROCESO BETWEEN '{fecha_desde}' AND '{fecha_hasta}'
        ) AS X
        GROUP BY 1, 2
        ORDER BY 1, 2
    """
    return _consultar_netezza(sql)


def consultar_documento_ra(fecha_desde, fecha_hasta):
    """
    Datos para el gráfico de dona: total RA por tipo de documento,
    conservando el detalle por ESTADO_SERVICIO_ACT para el tooltip.
    """
    sql = f"""
        SELECT
            CAST(
                SUBSTR(FECHA_PROCESO, 1, 4) || '-' ||
                SUBSTR(FECHA_PROCESO, 5, 2) || '-' ||
                SUBSTR(FECHA_PROCESO, 7, 2)
                AS DATE
            ) AS FECHA_PROCESO,
            TIPO_DOCUMENTO_LEGAL,
            ESTADO_SERVICIO_ACT,
            SUM(TOTAL_RA) AS TOTAL_RA
        FROM
        (
            SELECT
                FECHA_PROCESO,
                CASE
                    WHEN TIPO_DOCUMENTO_LEGAL = '1' THEN 'DNI'
                    WHEN TIPO_DOCUMENTO_LEGAL = '2' THEN 'RUC'
                    WHEN TIPO_DOCUMENTO_LEGAL = '3' THEN 'CE'
                    WHEN TIPO_DOCUMENTO_LEGAL = '4' THEN 'PSP'
                    WHEN TIPO_DOCUMENTO_LEGAL = '5' THEN 'Doc Leg Req Migracion'
                    WHEN TIPO_DOCUMENTO_LEGAL = 'F' THEN 'Ficticio'
                    ELSE '(En blanco)'
                END AS TIPO_DOCUMENTO_LEGAL,
                CASE
                    WHEN ESTADO_SERVICIO_ACT = '1' THEN 'Activo'
                    WHEN ESTADO_SERVICIO_ACT = '2' THEN 'Suspendido'
                    WHEN ESTADO_SERVICIO_ACT = '3' THEN 'Con Corte'
                    WHEN ESTADO_SERVICIO_ACT = '4' THEN 'Baja'
                    WHEN ESTADO_SERVICIO_ACT = '5' THEN 'Previo Activacion'
                    WHEN ESTADO_SERVICIO_ACT = '0' THEN 'Sin Asignar'
                    WHEN ESTADO_SERVICIO_ACT = '10' THEN 'Alta'
                    ELSE 'Sin estado'
                END AS ESTADO_SERVICIO_ACT,
                TOTAL_RA
            FROM PROD_REGU_RTS_DATA..T_RTS_RAERRORES
            WHERE IDPROCESO = 'RA'
              AND FECHA_PROCESO BETWEEN '{fecha_desde}' AND '{fecha_hasta}'
        ) AS X
        GROUP BY 1, 2, 3
        ORDER BY 1 DESC, 2, 3
    """
    return _consultar_netezza(sql)


def consultar_matriz_estado_dia_ra(fecha_desde, fecha_hasta):
    """Matriz de TOTAL_RA por ESTADO_SERVICIO_ACT y día."""
    sql = f"""
        SELECT
            CAST(
                SUBSTR(FECHA_PROCESO, 1, 4) || '-' ||
                SUBSTR(FECHA_PROCESO, 5, 2) || '-' ||
                SUBSTR(FECHA_PROCESO, 7, 2)
                AS DATE
            ) AS FECHA_PROCESO,
            ESTADO_SERVICIO_ACT,
            SUM(TOTAL_RA) AS TOTAL_RA
        FROM
        (
            SELECT
                CASE
                    WHEN ESTADO_SERVICIO_ACT = '1' THEN 'Activo'
                    WHEN ESTADO_SERVICIO_ACT = '2' THEN 'Suspendido'
                    WHEN ESTADO_SERVICIO_ACT = '3' THEN 'Con Corte'
                    WHEN ESTADO_SERVICIO_ACT = '4' THEN 'Baja'
                    WHEN ESTADO_SERVICIO_ACT = '5' THEN 'Previo Activacion'
                    WHEN ESTADO_SERVICIO_ACT = '0' THEN 'Sin Asignar'
                    WHEN ESTADO_SERVICIO_ACT = '10' THEN 'Alta'
                    ELSE 'Sin estado'
                END AS ESTADO_SERVICIO_ACT,
                FECHA_PROCESO,
                TOTAL_RA
            FROM PROD_REGU_RTS_DATA..T_RTS_RAERRORES
            WHERE IDPROCESO = 'RA'
              AND FECHA_PROCESO BETWEEN '{fecha_desde}' AND '{fecha_hasta}'
        ) AS X
        GROUP BY 1, 2
        ORDER BY 1, 2
    """
    return _consultar_netezza(sql)
