import nzpy
import logging
# Desactivar trazas internas del driver Netezza
logging.getLogger("nzpy").setLevel(logging.WARNING)
logging.getLogger("nzpy.Connection").setLevel(logging.WARNING)

# Conexión a la base de datos
def conectar_netezza():
    try:
        conn = nzpy.connect(
            host="10.4.35.1", 
            database="SB_BI",
            port=5480, 
            user="APP_MONITOR_BI", 
            password="P3ru2026%!"
            #user="jfalconf",             
            #password="jfalconf23!"
        )
        print("Conexión exitosa a Netezza")
        return conn
    except Exception as e:
        print(f"Error en la conexión: {e}")
        return None
