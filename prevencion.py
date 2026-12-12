"""Prevención y diagnóstico. Las observaciones detalladas nunca se copian al estado público."""
import hashlib
import json
import re
from datetime import date, timedelta
from statistics import median, quantiles

SERVICIOS = {
    "base": ("Base de datos", "Comprueba el disco, los bloqueos y el registro de SQLite."),
    "ia": ("Inteligencia artificial", "Revisa los proveedores, la cuota y la autenticación del modelo."),
    "tienda": ("Catálogo de WooCommerce", "Revisa el acceso al catálogo y la antigüedad de su respaldo."),
    "whatsapp": ("Envío por WhatsApp", "Comprueba las entregas y la configuración de Meta antes de reenviar."),
}
CAUSAS = {
    "no_responde": "Revisa el equipo, su conexión y el túnel.",
    "sin_worker": "Revisa los ciclos de atención y el registro del trabajador.",
    "sin_suscripcion": "Verifica la suscripción activa de WhatsApp en Meta.",
}


def perfil(entorno, local):
    modo = entorno.get("CAMPANA", "")
    if modo == "auto":
        return (local.month, local.day) >= (12, 1) or (local.month, local.day) <= (1, 7)
    return modo == "1"


def inicial():
    return {"alertas": {}, "latencias": [], "anomalias": 0, "cola_desde": 0, "ultima_cola": 0,
            "vencimientos": {}, "mensual": "", "diario": "", "recuperacion": 0, "horas": {}}


def validar(datos):
    if not datos:
        return
    base = inicial()
    if set(datos) != set(base) or any(type(datos[k]) != type(v) for k, v in base.items()):
        raise ValueError("Estado preventivo incompleto")
    for k in ("diario", "mensual"):
        if datos[k]:
            date.fromisoformat(datos[k])
    numeros = [datos[k] for k in ("anomalias", "cola_desde", "ultima_cola", "recuperacion")]
    if len(datos["latencias"]) > 96 or len(datos["horas"]) > 25:
        raise ValueError("Histórico demasiado largo")
    for h, fila in datos["horas"].items():
        if not h.isdecimal() or not isinstance(fila, list) or len(fila) != 4:
            raise ValueError("Hora inválida")
        numeros.extend(fila)
    if any(type(n) is not int or n < 0 for n in numeros + datos["latencias"]):
        raise ValueError("Métrica inválida")
    for k, v in datos["alertas"].items():
        if k not in (*SERVICIOS, "cola", "anomalia") or v not in ("fallo", "respaldo", "urgente", "aviso"):
            raise ValueError("Alerta inválida")
    for k, v in datos["vencimientos"].items():
        if not re.fullmatch("[a-f0-9]{32}", k) or v not in (30, 15, 7, 1, 0):
            raise ValueError("Recordatorio inválido")


def calendario(texto):
    fechas = json.loads(texto or "{}")
    if not isinstance(fechas, dict) or len(fechas) > 40:
        raise ValueError("Calendario inválido")
    salida = {}
    for nombre, fecha in fechas.items():
        if not re.fullmatch(r"[\w .-]{1,60}", nombre) or not isinstance(fecha, str):
            raise ValueError("Fecha o nombre inválido")
        salida[nombre] = date.fromisoformat(fecha)
    return salida


def vencimientos(p, fechas, hoy, informar):
    pendientes = {}
    for nombre, fecha in fechas.items():
        dias = (fecha - hoy).days
        umbral = next((n for n in (0, 1, 7, 15, 30) if dias <= n), None)
        if umbral is None:
            continue
        clave = hashlib.sha256(f"{nombre}/{fecha}".encode()).hexdigest()[:32]
        anterior = p["vencimientos"].get(clave)
        if anterior == umbral or informar("Revisar vencimiento", [("Acceso", nombre), ("Fecha", str(fecha)),
                ("Plazo", f"{dias} días" if dias > 0 else "Vence hoy o ya ha caducado")],
                "Renueva el acceso y actualiza la fecha del calendario."):
            pendientes[clave] = umbral
        elif anterior is not None:
            pendientes[clave] = anterior
    p["vencimientos"] = pendientes


def diagnosticar(p, resultado, ahora, intervalo, campana, informar, umbrales, grave=3000):
    def cambio(clave, valor, titulo, filas, accion):
        previo = p["alertas"].get(clave)
        if valor == previo:
            return
        if not valor:
            if informar("Recuperación · " + titulo, filas, "La última muestra ha vuelto a la normalidad."):
                p["alertas"].pop(clave, None)
        elif informar(("Urgente · " if valor in ("urgente", "fallo") else "Aviso · ") + titulo, filas, accion):
            p["alertas"][clave] = valor

    if not resultado or not resultado["ok"]:
        p["anomalias"] = p["cola_desde"] = 0
        return
    filas = [("Webhook", "Responde"), ("Trabajador", "En marcha")]
    etiquetas = {"ok": "Correcto", "respaldo": "Usando respaldo", "fallo": "Fallo observado"}
    for k, (nombre, _) in SERVICIOS.items():
        filas.append((nombre, etiquetas.get(resultado.get(k), "Sin muestra reciente")))
    for k, (nombre, accion) in SERVICIOS.items():
        estado = resultado.get(k)
        if estado in etiquetas:
            cambio(k, None if estado == "ok" else estado, nombre, filas, accion)

    n = resultado.get("cola_pendiente")
    if n is not None:
        t = int(ahora.timestamp())
        if t - p["ultima_cola"] > intervalo * 120:
            p["cola_desde"] = 0
        p["ultima_cola"] = t
        p["cola_desde"] = (p["cola_desde"] or t) if n >= umbrales[0] else 0
        edad = resultado.get("espera_cola", 0)
        subidas = resultado.get("aumentos", 0)
        nivel = None
        if n and edad >= umbrales[1]:
            nivel = "urgente"
        elif subidas >= 3 or (p["cola_desde"] and t - p["cola_desde"] >= (60 if campana else 180)):
            nivel = "aviso"
        if nivel or not n or (n < umbrales[0] and not subidas):
            cambio("cola", nivel, "Cola de atención",
                   [("Tareas", str(n)), ("Espera máxima", f"{edad} s"), ("Aumentos seguidos", str(subidas))] + filas,
                   "Revisa el trabajador y los proveedores. Comprueba las entregas antes de repetir envíos.")

    ms = resultado.get("ms")
    if ms is None:
        return
    serie = p["latencias"]
    if len(serie) >= 20:
        habitual = median(serie)
        p95 = quantiles(serie, n=20, method="inclusive")[-1]
        limite = max(500, habitual * 3, 1.5 * p95)
        p["anomalias"] = p["anomalias"] + 1 if ms >= limite else 0
        # Si también cruza el umbral fijo, el aviso de degradación tiene prioridad.
        if p["anomalias"] == 0 or (p["anomalias"] >= 3 and ms < grave):
            cambio("anomalia", "aviso" if p["anomalias"] else None, "Latencia fuera de lo habitual",
                   [("Última", f"{ms} ms"), ("Mediana", f"{habitual:.0f} ms"), ("Percentil 95", f"{p95:.0f} ms")],
                   "Comprueba el túnel y compara los tiempos de respuesta.")
        if p["anomalias"]:
            return  # Un episodio lento no redefine la referencia mientras sigue abierto.
    p["latencias"] = (serie + [ms])[-96:]


def informes(p, dias, local, campana, mensual, informar):
    from estadisticas import resumen
    hoy = local.date()
    if local.hour < 9:
        return
    ayer = hoy - timedelta(days=1)
    if campana and p["diario"] != str(hoy) and str(ayer) in dias:
        if informar(f"Resumen de campaña · {ayer}", resumen(dias, ayer, ayer), "Revisa los incidentes del día."):
            p["diario"] = str(hoy)
    inicio = hoy.replace(day=1)
    fin = inicio - timedelta(days=1)
    primero = fin.replace(day=1)
    if not mensual or p["mensual"] == str(inicio) or not any(str(primero) <= d <= str(fin) for d in dias):
        return
    anterior = primero - timedelta(days=1)
    filas = resumen(dias, primero, fin)
    previo = resumen(dias, anterior.replace(day=1), anterior)
    filas.append(("Disponibilidad del mes anterior", previo[0][1]))
    filas.append(("Caídas del mes anterior", dict(previo)["Incidencias"]))
    causas = {k: sum(v[k] for d, v in dias.items() if str(primero) <= d <= str(fin)) for k in CAUSAS}
    mayor = max(causas, key=causas.get)
    filas.append(("Causa más frecuente", mayor if causas[mayor] else "Sin causas registradas"))
    accion = CAUSAS[mayor] if causas[mayor] else "Verifica la cobertura y las fechas de renovación."
    if informar(f"Fiabilidad mensual · {primero:%Y-%m}", filas, accion):
        p["mensual"] = str(inicio)
