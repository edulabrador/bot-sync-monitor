"""Métricas agregadas. Solo se publican contadores, tiempos y categorías cerradas."""
from datetime import date, datetime, timedelta, timezone

CAMPOS = ("ok", "caida", "pausa", "desconocido", "meta", "incidencias", "recuperaciones",
          "duracion", "maxima", "ms", "muestras", "no_responde", "sin_worker", "sin_suscripcion",
          "comercial", "automaticas", "acumulacion")
CATEGORIAS = ("ok", "caida", "pausa", "desconocido", "confirmando")
TIPOS = ("caida", "recordatorio", "vuelta", "apagado", "sin_comprobar", "comprobando")


def validar(e):
    from prevencion import validar as validar_prevencion
    validar_prevencion(e["prevencion"])
    if e["categoria"] and e["categoria"] not in CATEGORIAS:
        raise ValueError("Categoría inválida")
    for dia, valores in e["dias"].items():
        date.fromisoformat(dia)
        if isinstance(valores, dict) and set(valores) == set(CAMPOS[:11]):
            valores.update(dict.fromkeys(CAMPOS[11:], 0))
        if not isinstance(valores, dict) or set(valores) != set(CAMPOS) or any(
                type(n) is not int or n < 0 for n in valores.values()):
            raise ValueError("Contadores inválidos")
    if e["informe"]:
        date.fromisoformat(e["informe"])
    for item in e["historial"]:
        if not isinstance(item, list) or len(item) != 2 or item[1] not in ("abajo", "arriba", "apagado", "pausa"):
            raise ValueError("Historial inválido")
        datetime.fromisoformat(item[0])
    p = e["pendiente"]
    if p:
        if (set(p) != {"tipo", "desde", "cuando", "correo", "push", "intencionado", "causa"}
                or p["tipo"] not in TIPOS or p["causa"] not in ("", "sin_worker", "no_responde", "sin_suscripcion", "meta")
                or any(type(p[k]) is not bool for k in ("correo", "push", "intencionado"))):
            raise ValueError("Entrega pendiente inválida")
        for k in ("desde", "cuando"):
            if not datetime.fromisoformat(p[k]).tzinfo:
                raise ValueError("Entrega sin fecha UTC")


def registrar(e, anterior, resultado, ahora, madrid, intervalo, comercial=(9, 21)):
    local = madrid(ahora)
    hoy = local.date()
    dias = e["dias"] = {k: v.copy() for k, v in anterior["dias"].items()
                         if 0 <= (hoy - date.fromisoformat(k)).days < 93}
    hora = int(ahora.timestamp()) // 3600
    horas = e["prevencion"]["horas"]
    for k in list(horas):
        if not hora - 23 <= int(k) <= hora:
            del horas[k]

    def fila(dia):
        return dias.setdefault(dia.isoformat(), dict.fromkeys(CAMPOS, 0))

    categoria = anterior["categoria"]
    if categoria and anterior["ultima_muestra"]:
        previo = datetime.fromisoformat(anterior["ultima_muestra"])
        if categoria == "confirmando":
            categoria = "caida" if e["estado"] == "abajo" else "desconocido"
        # Los huecos sin observación no se imputan a funcionamiento ni a caída.
        if ahora - previo > timedelta(minutes=intervalo * 2):
            categoria = "desconocido"
        cursor = max(previo, ahora - timedelta(days=93))
        while cursor < ahora:
            dia = madrid(cursor).date()
            siguiente = datetime.combine(dia + timedelta(days=1), datetime.min.time(), timezone.utc)
            fin = min(ahora, siguiente - madrid(siguiente).utcoffset())
            if (hoy - dia).days < 93:
                fila(dia)[categoria] += int((fin - cursor).total_seconds())
            cursor = fin
        if categoria in ("ok", "caida"):
            for h in range(max(hora - 23, int(previo.timestamp()) // 3600), hora + 1):
                inicio = max(int(previo.timestamp()), h * 3600)
                fin = min(int(ahora.timestamp()), (h + 1) * 3600)
                horas.setdefault(str(h), [0]*4)[int(categoria == "caida")] += max(0, fin - inicio)
    actual = fila(hoy)
    if e["estado"] != anterior["estado"] and e["estado"] != "desconocido":
        e["historial"] = (anterior["historial"] + [[ahora.isoformat(), e["estado"]]])[-20:]
        if e["estado"] == "abajo":
            actual["incidencias"] += 1
            actual[e["causa"]] += 1
            actual["comercial"] += int(comercial[0] <= local.hour < comercial[1])
        if anterior["estado"] == "abajo" and e["estado"] == "arriba":
            segundos = max(0, int((ahora - datetime.fromisoformat(anterior["desde"])).total_seconds()))
            actual["recuperaciones"] += 1
            actual["duracion"] += segundos
            actual["maxima"] = max(actual["maxima"], segundos)
    e["ultima_muestra"] = ahora.isoformat()
    if resultado is None or e["estado"] == "apagado":
        e["categoria"] = "pausa"
    elif resultado["causa"] == "meta":
        actual["meta"] += 1
        e["categoria"] = "desconocido"
    elif resultado["ok"]:
        e["categoria"] = "ok"
        if "ms" in resultado:
            actual["ms"] += resultado["ms"]
            actual["muestras"] += 1
            bucket = horas.setdefault(str(hora), [0]*4)
            bucket[2] += resultado["ms"]
            bucket[3] += 1
        if resultado.get("cola_pendiente", 0) >= 5:
            actual["acumulacion"] += 1
    else:
        e["categoria"] = "caida" if e["estado"] == "abajo" else "confirmando"


def resumen(dias, inicio, fin):
    filas = [v for k, v in dias.items() if inicio.isoformat() <= k <= fin.isoformat()]
    total = {k: sum(v[k] for v in filas) for k in CAMPOS}
    medido = total["ok"] + total["caida"]
    disponibilidad = f'{100 * total["ok"] / medido:.2f} %' if medido else "Sin datos"
    media = total["duracion"] / total["recuperaciones"] if total["recuperaciones"] else None
    return [("Disponibilidad estimada", disponibilidad), ("Tiempo observado", f"{medido/3600:.2f} h"),
            ("Tiempo caído observado", f'{total["caida"]/60:.1f} min'),
            ("Pausa o apagado", f'{total["pausa"]/60:.1f} min'),
            ("Sin comprobar", f'{total["desconocido"]/60:.1f} min'),
            ("Incidencias", str(total["incidencias"])), ("Recuperaciones observadas", str(total["recuperaciones"])),
            ("Recuperación media", f"{media/60:.1f} min" if media is not None else "Sin datos"),
            ("Mayor caída cerrada", f'{max((v["maxima"] for v in filas), default=0)/60:.1f} min' if media is not None else "Sin datos"),
            ("Consultas fallidas a Meta", str(total["meta"])),
            ("Incidencias en horario comercial", str(total["comercial"])),
            ("Recuperaciones automáticas confirmadas", str(total["automaticas"])),
            ("Muestras con al menos cinco tareas", str(total["acumulacion"]))]


def panel(e, local, nivel):
    hoy = local.date()
    a, b = [resumen(e["dias"], hoy - timedelta(days=n-1), hoy) for n in (7, 30)]
    lineas = ["# Estado del bot", "", f'**{e["categoria"].capitalize()}** · {local:%d/%m/%Y %H:%M} (Madrid)',
              "", "[Ver diagnóstico](#diagnóstico) · [Ver historial](#historial)", "",
              "## Diagnóstico", "", f'Último estado confirmado: {e["estado"]}. Latencia: {nivel}.',
              f'Causa registrada: {e["causa"] or "ninguna"}.',
              "Frecuencia irregular." if e["aviso_frecuencia"] else "Sin alerta de frecuencia.",
              "", "| Indicador | 7 días | 30 días |", "|:--|--:|--:|"]
    lineas.extend(f"| {k} | {v} | {w} |" for (k, v), (_, w) in zip(a, b))
    lineas += ["", "Solo se cuentan los intervalos observados. Las ventanas incluyen hoy.",
               "", "## Historial", "", "| Cambio (UTC) | Estado |", "|:--|:--|"]
    for fecha, estado in reversed(e["historial"]):
        lineas.append(f"| {datetime.fromisoformat(fecha):%Y-%m-%d %H:%M} | {estado} |")
    lineas += ["", "## Latencia media de respuestas correctas", "", "| Día | Media | Muestras |", "|:--|--:|--:|"]
    for dia, v in sorted(e["dias"].items(), reverse=True)[:30]:
        n = v["muestras"]
        media = f'{v["ms"]/n:.0f} ms' if n else "Sin datos"
        lineas.append(f"| {dia} | {media} | {n} |")
    return "\n".join(lineas) + "\n"
