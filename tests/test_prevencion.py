"""Pruebas con fechas fijas, correo simulado y sin llamadas a proveedores."""
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from unittest import mock, skipUnless
from datetime import timedelta

from test_monitor import Base, Escenario, T0, MIN, ok, mal, m, Respuesta
import prevencion as p
from estadisticas import CAMPOS
from scripts import vigilar_monitor as vigia


class Prevencion(Base):
    def test_umbral_y_recuperacion(self):
        e = Escenario(self)
        for t, n, edad in [(0, 10, 40), (2, 11, 120), (3, 10, 160), (4, 10, 175),
                           (5, 1, 300), (6, 1, 360), (7, 0, 0)]:
            e.red.salud = (200, {"estado": "ok", "cola_pendiente": n, "espera_cola": edad})
            e.correr(T0 + t * MIN)
        self.assertEqual(len(e.asuntos()), 3)
        for mensaje, palabra in zip(e.asuntos(), ("Aviso", "Urgente", "Recuperación")):
            self.assertIn(palabra, mensaje)
        self.assertNotIn("cola_pendiente", json.dumps(e.archivo))

    def test_crecimiento_y_datos_ausentes(self):
        e = Escenario(self)
        for datos in (dict(cola_pendiente=4, aumentos=3), {}, dict(cola_pendiente=0)):
            e.red.salud = (200, dict(estado="ok", **datos))
            e.correr(T0)
        self.assertEqual(len(e.asuntos()), 2)

    def test_sin_alarma_por_hueco(self):
        e = Escenario(self)
        e.red.salud = (200, dict(estado="ok", cola_pendiente=11))
        e.correr(T0)
        e.correr(T0 + 40 * MIN)
        self.assertFalse(e.asuntos())

    def test_diagnostico_por_componente_y_reintento(self):
        for componente in p.SERVICIOS:
            e = Escenario(self)
            for i, estado in enumerate(("fallo", "fallo", "fallo", "sin muestra", "ok")):
                e.buzon.falla = not i
                e.red.salud = (200, {"estado": "ok", componente: estado})
                e.correr(T0 + i * MIN)
            self.assertEqual(len(e.asuntos()), 2)
            self.assertIn(p.SERVICIOS[componente][0], e.asuntos()[0])
            self.assertIn("Recuperación", e.asuntos()[1])
            self.assertEqual(e.estado["estado"], "arriba")

    def test_anomalia_relativa_y_recuperacion(self):
        e = Escenario(self)
        for i, ms in enumerate([200]*20 + [900, 900, 900, 920, 180]):
            with mock.patch.object(m, "comprobar", return_value=dict(ok(), ms=ms)):
                e.correr(T0 + i * MIN)
        self.assertEqual(len(e.asuntos()), 2)
        self.assertIn("fuera de lo habitual", e.asuntos()[0])
        self.assertIn("Recuperación", e.asuntos()[1])

    def test_no_duplica_degradacion_y_anomalia(self):
        e = Escenario(self)
        for i, ms in enumerate([200]*20 + [3200]*4):
            with mock.patch.object(m, "comprobar", return_value=dict(ok(), ms=ms)):
                e.correr(T0 + i * MIN)
        self.assertEqual(len(e.asuntos()), 1)

    def test_vencimientos(self):
        e = Escenario(self, VENCIMIENTOS='{"Credencial privada":"2026-11-19"}')
        for d in (0, 1, 15, 20, 23, 29, 30, 31):
            e.correr(T0 + timedelta(days=d))
        self.assertEqual(len(e.asuntos()), 5)
        self.assertNotIn("Credencial privada", json.dumps(e.archivo))
        self.assertNotIn("Credencial privada", str(self.registro))

    def test_calendario_mal_formado_no_impide_vigilar(self):
        e = Escenario(self, VENCIMIENTOS='{"privado":"fecha incorrecta"}')
        self.assertEqual(e.correr(T0), 1)
        self.assertEqual(e.estado["estado"], "arriba")
        self.assertNotIn("privado", str(self.registro))

    def test_fechas_campana(self):
        for mes, dia, activo in ((11, 30, False), (12, 1, True), (1, 7, True), (1, 8, False)):
            self.assertEqual(p.perfil({"CAMPANA": "auto"}, T0.replace(month=mes, day=dia)), activo)

    def test_lote_una_muestra_por_minuto(self):
        entorno = dict(CAMPANA="1", INTERVALO_CAMPANA="1", GITHUB_EVENT_NAME="workflow_dispatch")
        correr = mock.Mock(return_value=0)
        esperas = []
        reloj = iter([0, 5, 65, 125, 185])
        self.assertEqual(m.lote("ruta", entorno, correr, lambda: next(reloj), esperas.append, T0), 0)
        self.assertEqual(esperas, [55]*4)
        self.assertEqual(correr.call_count, 5)
        self.assertEqual(correr.call_args.args[1]["GITHUB_EVENT_NAME"], "")

    def test_lote_se_detiene_ante_error_o_retraso(self):
        for codigo, segundos in ((0, 75), (1, 1)):
            correr = mock.Mock(return_value=codigo)
            reloj = iter([0, segundos])
            entorno = dict(CAMPANA="1", INTERVALO_CAMPANA="1", GITHUB_EVENT_NAME="workflow_dispatch")
            self.assertEqual(m.lote("ruta", entorno, correr, lambda: next(reloj), self.fail, T0), codigo)
            self.assertEqual(correr.call_count, 1)

    def test_campana_y_recordatorio(self):
        e = Escenario(self, CAMPANA="1")
        e.red.salud = TimeoutError()
        e.correr(T0)
        self.assertIn(30, e.dormido)
        e.correr(T0 + 9 * MIN)
        self.assertEqual(len(e.asuntos()), 1)
        e.correr(T0 + 10 * MIN)
        self.assertEqual(len(e.asuntos()), 2)
        e.correr(T0 + 11 * MIN)
        self.assertEqual(len(e.asuntos()), 2)

    def test_diario_y_mensual(self):
        e = Escenario(self, CAMPANA="1", INFORME_MENSUAL="1")
        fin = T0.replace(day=31)
        e.correr(fin)
        for minuto in (0, 5):
            e.correr(fin + timedelta(days=1, minutes=minuto))
        self.assertEqual(len(e.asuntos()), 2)
        self.assertIn("Resumen de campaña", e.asuntos()[0])
        self.assertIn("Fiabilidad mensual", e.asuntos()[1])

    def test_mensual_con_comparacion(self):
        dias = {"2026-08-03": dict.fromkeys(CAMPOS, 0), "2026-09-11": dict.fromkeys(CAMPOS, 0)}
        dias["2026-09-11"].update(incidencias=2, comercial=1, sin_worker=2, automaticas=1)
        salida = mock.Mock(return_value=True)
        p.informes(p.inicial(), dias, m.madrid(T0), False, True, salida)
        filas = dict(salida.call_args.args[1])
        self.assertEqual(filas["Causa más frecuente"], "sin_worker")
        self.assertEqual(filas["Caídas del mes anterior"], "0")
        self.assertEqual(filas["Incidencias en horario comercial"], "1")

    def test_eventos_repetidos(self):
        e = Escenario(self)
        e.red.evento({"tipo": "recuperacion"}, T0)
        e.red.evento({"tipo": "recuperacion"}, T0)
        e.correr(T0)
        e.correr(T0+MIN)
        self.assertEqual(e.estado["dias"]["2026-10-20"]["automaticas"], 1)

    def test_migracion_estado_anterior(self):
        e = Escenario(self)
        antiguo = {"estado": "arriba", "dias": {"2026-10-19": dict.fromkeys(CAMPOS[:11], 0)}}
        Path(e.ruta).write_text(json.dumps(antiguo))
        e.correr(T0)
        self.assertEqual(set(e.estado["dias"]["2026-10-19"]), set(CAMPOS))

    def test_horas_y_medianoche(self):
        e = Escenario(self)
        e.correr(T0 + 58*MIN)
        e.correr(T0 + 63*MIN)
        h = e.estado["prevencion"]["horas"]
        self.assertEqual([v[0] for v in h.values()], [120, 180])
        e.correr(T0 + timedelta(days=2))
        self.assertEqual(len(e.estado["prevencion"]["horas"]), 1)

    def test_vigilante_independiente(self):
        e = Escenario(self)
        ruta = Path(e.ruta)
        def abrir(*a, **kw):
            return Respuesta(200, json.dumps({"ultima_muestra": m._iso(T0)}).encode())
        for t in (0, 24, 25, 30, 0):
            vigia.revisar("u/r", ruta, e.entorno, T0 + t*MIN, abrir, e.buzon)
        self.assertEqual(len(e.asuntos()), 2)
        self.assertIn("25 minutos", e.asuntos()[0])
        self.assertIn("vuelve", e.asuntos()[1])

    def test_vigilante_no_pisa_estado_principal(self):
        e = Escenario(self)
        e.correr(T0)
        original = e.archivo
        with self.assertRaises(ValueError):
            vigia.revisar("u/r", Path(e.ruta), e.entorno, T0, mock.Mock(side_effect=TimeoutError), e.buzon)
        self.assertEqual(e.archivo, original)

    def test_vigilante_tolera_corte(self):
        e = Escenario(self)
        for i in range(4):
            vigia.revisar("u/r", Path(e.ruta), e.entorno, T0+i*MIN,
                          mock.Mock(side_effect=TimeoutError), e.buzon)
        self.assertEqual(len(e.asuntos()), 1)
        self.assertIn("No se puede consultar", e.asuntos()[0])

    @skipUnless(shutil.which("google-chrome"), "requiere Chrome en el runner")
    def test_panel_en_navegador(self):
        e = Escenario(self)
        e.correr(T0)
        e.correr(T0 + 5*MIN)
        html = (Path(__file__).resolve().parents[1] / "panel.html").read_text("utf8")
        prueba = """
cargar(%s);
const botones=document.querySelectorAll('[data-n]');
for (const b of botones) {
  b.click();
  if (el("chart").children.length !== (b.dataset.n==='1'?24:Number(b.dataset.n))) throw Error("periodo");
  if (!el("cards").textContent.includes("100.00 %%")) throw Error("tiempo");
  el("chart").lastElementChild.click();
  if (!el("detail").textContent.includes("ms")) throw Error("detalle");
}
document.body.setAttribute('data-prueba','correcta');
""" % json.dumps(e.archivo)
        with tempfile.TemporaryDirectory() as ruta:
            f = Path(ruta)/"prueba.html"
            f.write_text(html.replace("</script>", prueba + "</script>"), "utf8")
            r = subprocess.run(["google-chrome", "--headless", "--disable-background-networking",
                                "--user-data-dir=" + ruta + "/perfil", "--dump-dom", f.as_uri()],
                               capture_output=True, timeout=40, text=True)
            self.assertIn('data-prueba="correcta"', r.stdout, r.stderr[-500:])
