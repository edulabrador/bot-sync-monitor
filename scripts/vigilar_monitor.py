"""Ejecutar en otro equipo cada 5 minutos. No arranca ni modifica el monitor."""
import argparse
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import monitor as m


def consultar(repo, ahora, abrir, limite=25):
    if not re.fullmatch(m.REPOSITORIO, repo):
        raise ValueError("Repositorio no válido")
    url = f"https://raw.githubusercontent.com/{repo}/estado/estado.json"
    try:
        req = Request(url, headers={"Cache-Control": "no-cache"})
        with abrir(req, timeout=15) as respuesta:
            datos = json.loads(respuesta.read(500000))
        instante = m._fecha(m._objeto(datos).get("ultima_muestra"))
        if instante and instante <= ahora:
            minutos = int((ahora - instante).total_seconds() // 60)
            return ("parado" if minutos >= limite else "ok"), minutos
    except m.ERRORES_DE_RED:
        pass
    return "desconocido", None


def revisar(repo, ruta, entorno, ahora, abrir, smtp=None):
    estado, minutos = consultar(repo, ahora, abrir)
    anterior = {}
    if ruta.exists():
        anterior = json.loads(ruta.read_text("utf8"))
        if (not isinstance(anterior, dict) or set(anterior) != {"aviso", "fallos"}
                or anterior["aviso"] not in ("", "desconocido", "parado", "ok") or type(anterior["fallos"]) is not int):
            raise ValueError("El archivo no pertenece al vigilante")
    fallos = anterior.get("fallos", 0) + 1 if estado == "desconocido" else 0
    aviso = anterior.get("aviso", "")
    if estado != aviso and (not fallos or fallos >= 3):
        if estado != "ok" or aviso:
            titulo = {"ok": "El monitor vuelve a ejecutarse", "parado": "El monitor lleva 25 minutos o más sin actualizarse",
                      "desconocido": "No se puede consultar el monitor"}[estado]
            detalle = "Sin datos recientes" if minutos is None else f"Hace {minutos} min"
            texto, html = m.correo_html("ok" if estado == "ok" else "info", titulo,
                                        [("Última muestra", detalle)],
                                        "Revisa GitHub Actions y Cloud Scheduler." if estado != "ok" else "Sin acciones pendientes.")
            m.enviar(entorno, m.mensaje_de_correo(entorno, dict(asunto=titulo, texto=texto, html=html), ahora), smtp)
        aviso = estado
    with tempfile.NamedTemporaryFile(mode="w", dir=ruta.parent, delete=False) as f:
        json.dump({"aviso": aviso, "fallos": fallos}, f)
    os.replace(f.name, ruta)
    return estado


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--estado-local", type=Path, required=True, help="Fichero exclusivo del vigilante en otro equipo")
    args = parser.parse_args()
    try:
        print(revisar(args.repo, args.estado_local, os.environ, datetime.now(timezone.utc), m.abridor()))
    except Exception as error:
        sys.exit(f"No se pudo completar la vigilancia ({type(error).__name__})")
