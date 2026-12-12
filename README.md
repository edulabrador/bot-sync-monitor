# bot-sync-monitor

[![Tests](https://github.com/edulabrador/bot-sync-monitor/actions/workflows/tests.yml/badge.svg)](https://github.com/edulabrador/bot-sync-monitor/actions/workflows/tests.yml)
![Python](https://img.shields.io/badge/python-3.10%2B%20%C2%B7%20sin%20dependencias-3776ab?logo=python&logoColor=white)
![GitHub Actions](https://img.shields.io/badge/corre%20en-GitHub%20Actions-2088FF?logo=githubactions&logoColor=white)
![Coste](https://img.shields.io/badge/coste-0%20%E2%82%AC-22c55e)

Vigilante externo y gratuito («dead man's switch») para un bot de **WhatsApp Cloud API** que corre en tu
propio ordenador detrás de un túnel cuya dirección cambia en cada arranque (por ejemplo, un túnel rápido de
Cloudflare). Te avisa por **correo** y, si quieres, con una **notificación push** en el móvil cuando el bot
deja de responder: ordenador apagado o suspendido, programa cerrado, sin internet, túnel caído o Meta
apuntando a una dirección que ya no existe. Un bot no puede avisar de su propia caída: esto corre fuera.

- **GitHub Actions sin coste de cómputo:** runners estándar en un repositorio público. ntfy no necesita cuenta, Google Cloud
  Scheduler (opcional) incluye 3 tareas gratis al mes y healthchecks.io (opcional) tiene plan gratuito.
- **Sin dependencias:** módulos de Python con biblioteca estándar, un script de shell para
  los pasos de git y un workflow.
- **Sin datos tuyos en el código ni en el historial:** todo lo privado va en secretos cifrados de GitHub.
- **Con tests:** `python -m unittest discover -s tests -v` (también corren solos en cada push).
- **Estado:** funcional, con tests en CI (Python 3.10 y 3.13). Sin versiones publicadas: se usa desde `main`.
- Inspirado en [Upptime](https://github.com/upptime/upptime), reducido a lo mínimo para direcciones dinámicas.

<table>
  <tr>
    <td width="50%" valign="top"><img src="docs/img/correo-rojo.png" alt="Correo de ejemplo: el bot no responde"></td>
    <td width="50%" valign="top"><img src="docs/img/correo-verde.png" alt="Correo de ejemplo: el bot vuelve a responder"></td>
  </tr>
  <tr>
    <td align="center"><sub>🔴 Aviso de caída</sub></td>
    <td align="center"><sub>🟢 Aviso de vuelta</sub></td>
  </tr>
</table>

<sub>Correos generados con la función <code>redactar()</code> de <code>monitor.py</code> a partir de datos
ficticios (nombre del bot, horas y causa inventados).</sub>

## Cómo funciona

```mermaid
flowchart LR
    C["Cloud Scheduler cada 5 min<br/>o cron de GitHub (respaldo)"] --> A["GitHub Actions<br/>monitor.yml"]
    A --> W["scripts/workflow.sh<br/>trae estado.json (rama estado)"]
    W --> M["monitor.py"]
    M -->|"1. suscripción de la app (solo lectura)"| META["Meta Graph API"]
    META -->|"dirección del webhook"| M
    M -->|"2. GET .../salud (3 intentos)"| BOT["Tu bot<br/>detrás del túnel"]
    EV["ntfy: eventos del bot<br/>(tema -ctl, opcional)"] --> M
    M -->|"3. solo si cambia el estado"| E["Correo SMTP"]
    M -->|"3. solo si cambia el estado"| P["Push ntfy<br/>con «Ya lo sé»"]
    M --> G["workflow.sh guarda estado.json<br/>y avisa a healthchecks.io"]
```

1. Pregunta a Meta, **solo lectura**, la suscripción de tu app (`GET /{APP_ID}/subscriptions`) y toma la
   dirección activa de WhatsApp (`whatsapp_business_account`) con el campo `messages`. Las suscripciones de
   Messenger o Instagram, que también tienen ese campo, no cuentan.
2. Llama a esa dirección cambiando `/whatsapp` por `/salud` (3 intentos separados 20 segundos para una caída
   nueva; si ya está caído o apagado, un solo intento por ejecución, sin esperas adicionales).
3. Si falla, lo **confirma 2 minutos después** en la misma ejecución (evita falsas alarmas por cortes de un
   minuto). Avisa **solo cuando cambia el estado**:
   - 🔴 «El bot no responde», con la causa probable y qué hacer.
   - 🔴 «El bot sigue sin responder»: recordatorios a la 1 h y a las 3 h, cada 6 h el resto del primer día
     (9 h, 15 h y 21 h) y después **uno al día**.
   - 🟢 «El bot vuelve a responder», con cuánto tiempo estuvo caído (y qué le pasó al ordenador, si el bot
     lo cuenta: ver «Eventos del bot»).
   - 🔵 «No puedo comprobar el bot» si Meta no contesta al monitor durante 30 minutos. **No cuenta como
     caída**: sin Meta no se sabe si el bot responde, y casi siempre es un fallo pasajero de Meta o de GitHub.

Los estados que guarda el monitor y los avisos que manda al pasar de uno a otro:

```mermaid
stateDiagram-v2
    [*] --> arriba
    arriba --> abajo: falla y se confirma 2 min después, aviso rojo
    abajo --> abajo: recordatorios a 1 h, 3 h, 9 h, 15 h, 21 h y luego diarios
    abajo --> arriba: vuelve a responder, aviso verde
    abajo --> apagado: «Ya lo sé» o evento pausa del bot
    arriba --> apagado: deja de responder tras un evento pausa, sin aviso rojo
    apagado --> apagado: un correo al día, sin push
    apagado --> arriba: vuelve a responder, aviso verde sin sonar
    arriba --> pausa: variable PAUSA_HASTA
    pausa --> arriba: termina la pausa y responde
```

**Avisos de un vistazo.** El correo lleva todo el detalle; el móvil, dos líneas (qué pasa y qué hacer) con la
hora delante, y al pulsarlo abre el historial del monitor. Las fechas se escriben como las dirías: «hoy a las
12:15», «ayer a las 12:15», «el lunes 19 a las 12:15». En las horas de silencio (por defecto de 00:00 a 08:00,
hora de Madrid) los recordatorios y los verdes llegan por correo sin sonar en el móvil; el primer rojo suena
siempre. Todos los correos de una misma caída citan al primero, así que el programa de correo los agrupa en un
hilo (Gmail agrupa también por asunto, así que allí puede que se vean sueltos).

**«Ya lo sé».** Los avisos rojos del móvil traen un botón: si lo pulsas, el monitor entiende que lo sabes,
deja de mandarte pushes de esa caída y solo te escribe un correo al día hasta que el bot vuelva.

**Si el monitor estuvo parado** (workflow desactivado, token caducado o retrasos del cron), el aviso verde no
se inventa la duración: dice «estuvo caído entre 2 h y 8 d» y desde cuándo no hubo comprobaciones.

## Qué necesita tu bot

Un único punto de salud público junto al webhook:

| Petición | Respuesta si va bien | Respuesta si está parado por dentro |
|---|---|---|
| `GET https://<tu-direccion>/salud` | `200` con `{"estado": "ok"}` | `503` con `{"estado": "sin worker"}` |

Si el webhook de Meta termina en `/whatsapp`, el monitor llama a la misma dirección con `/salud`. Si termina
en otra ruta, añade `/salud` al final de esa ruta. Cualquier otra respuesta, o ninguna, cuenta como caída.

## Puesta en marcha (unos 20 minutos)

### 1. Copia el repositorio

Pulsa **Fork** (o descarga los archivos y súbelos a un repositorio nuevo). Debe ser **público** para que
GitHub Actions sea gratis e ilimitado; en uno privado gastaría los minutos gratuitos en pocos días. No
subas nunca un archivo `.env` ni claves: todo lo privado va en el paso 2.

En tu copia, ve a **Actions** y pulsa **«I understand my workflows, go ahead and enable them»**.

El job del monitor exige un repositorio público antes de reservar el runner. Si lo haces privado, las
comprobaciones se omiten para evitar consumir tu cuota de pago. El workflow de tests sigue disponible.
No cambies el monitor a un runner de mayor tamaño: esos runners pueden tener coste incluso en repos públicos.
El importe bruto del panel de facturación no es el cobro: comprueba también descuentos e importe neto.
Referencia: [facturación de GitHub Actions](https://docs.github.com/en/billing/concepts/product-billing/github-actions).

### 2. Crea los secretos

**Settings → Secrets and variables → Actions → New repository secret**, uno por fila:

| Secreto | Qué es | Dónde se consigue |
|---|---|---|
| `WHATSAPP_APP_ID` | Identificador de tu app de Meta | developers.facebook.com → tu app → Configuración → Básica |
| `WHATSAPP_APP_SECRET` | Clave secreta de esa app | En la misma página («Clave secreta de la app») |
| `SMTP_SERVIDOR` | Servidor de correo saliente | Tu proveedor de correo (p. ej. `smtp.tudominio.com`) |
| `SMTP_PUERTO` | `465` (SSL) o `587` (STARTTLS) | Tu proveedor. Sin él, `465`. Office 365, por ejemplo, usa `587` |
| `SMTP_USUARIO` | Buzón que envía los avisos | Un buzón tuyo, mejor uno solo para avisos |
| `SMTP_CLAVE` | Contraseña de ese buzón | La del buzón o una contraseña de aplicación |
| `AVISOS_EMAIL` | Quién recibe los avisos | Tu correo |

Opcionales, para personalizar los avisos sin que el texto quede en el código público:

| Secreto | Para qué |
|---|---|
| `NOMBRE_BOT` | Nombre que aparece en la cabecera del correo (por defecto «Bot de mensajería») |
| `COMO_ARRANCAR` | Qué tienes que abrir para encender el bot (p. ej. «el acceso directo del escritorio») |
| `NTFY_TEMA` | Avisos push al móvil con el botón «Ya lo sé» (paso 4) y eventos del bot |
| `HEALTHCHECK_URL` | Aviso si el propio monitor deja de ejecutarse (paso 6) |

La clave de la app solo se usa para **leer** la suscripción; el monitor nunca cambia nada en Meta. Con cualquier
puerto que no sea el 465 se exige STARTTLS: la clave del buzón nunca viaja sin cifrar.

### 3. Pruébalo

**Actions → Bot sync monitor → Run workflow.** Con el bot encendido debe terminar en verde, decir
«El bot responde (\*\*\*.trycloudflare.com)» y no mandar nada. La primera ejecución crea la rama `estado`, donde
se guarda el último estado conocido. Para probar el aviso, apaga el bot y lánzalo: tarda unos 3 minutos porque
confirma el fallo, y llega el correo rojo. Enciéndelo y lánzalo otra vez: llega el verde.

### 4. Avisos push al móvil (opcional, gratis, sin cuenta)

1. Inventa un tema largo y aleatorio, de **20 a 60** letras, números, `-` o `_` (el monitor usa además el tema
   `<tema>-ctl`, y ntfy no admite más de 64 caracteres). **Es la contraseña de tus avisos**: quien lo conozca
   puede leerlos y pulsar «Ya lo sé» por ti, así que no uses palabras ni nombres.
2. Instala la app **ntfy** (Android o iPhone), pulsa **+** y suscríbete a ese tema en `ntfy.sh`.
3. Guárdalo como secreto `NTFY_TEMA`.

Todas las notificaciones van con la misma prioridad y la hora delante, para que el móvil las ordene por hora.

### 5. Lanzamiento fiable cada 5 minutos (recomendado, gratis)

El cron de GitHub no es fiable: en repositorios nuevos o poco activos puede saltarse la mayoría de las
ejecuciones (en una prueba real hizo 2 de 66 en una noche, y unas 6 al día de las 144 programadas durante una
semana). El respaldo se programa cada 15 minutos y **Google Cloud Scheduler** solicita ejecutar el monitor cada 5 minutos.
GitHub puede retrasar o rechazar una ejecución: no es una garantía de puntualidad. La capa
gratuita incluye 3 tareas al mes por cuenta de facturación y no gasta créditos; necesitas un proyecto de Google
Cloud con facturación activada.

1. **Token de GitHub** (https://github.com/settings/personal-access-tokens/new): tipo *fine-grained*,
   caducidad 1 año, **Only select repositories** → solo tu copia de este repositorio, permisos →
   **Actions: Read and write** y nada más. Cópialo con el icono de copiar y no lo pegues en ningún otro sitio.
2. **Tarea** (https://console.cloud.google.com/cloudscheduler, activa la API si lo pide) → **Crear tarea**:
   - Frecuencia `*/5 * * * *` (cada 5 minutos; sigue siendo una sola tarea, así que gratis), la zona horaria que quieras.
   - Destino **HTTP**, método **POST**, URL
     `https://api.github.com/repos/<tu-usuario>/<tu-repositorio>/actions/workflows/monitor.yml/dispatches`
   - Cuerpo: `{"ref":"main"}`
   - Encabezados: `Accept: application/vnd.github+json`, `Content-Type: application/json` y
     `Authorization: Bearer <tu-token>` (con un espacio tras `Bearer`).
3. Pulsa **Forzar ejecución**. En **Actions** debe aparecer una ejecución nueva al momento. Si Cloud
   Logging muestra un error 401, el token está mal pegado o ha caducado: regenéralo y vuelve a pegarlo.

Pon en tu calendario renovar el token antes de que caduque (el paso 6 te avisa si se te olvida).
Configura dos reintentos del lanzador, con esperas de 30 a 60 segundos y un plazo de petición de 30 segundos,
para fallos HTTP al contactar con GitHub. Si GitHub acepta el lanzamiento y después falla internamente, estos
reintentos no lo detectan: la siguiente ejecución programada vuelve a intentarlo.

Cloud Scheduler solo envía la orden de ejecución. El monitor no permanece encendido: GitHub reserva un runner
para cada orden y lo libera al terminar. Cada cinco minutos son 288 lanzamientos diarios, 8.640 en 30 días,
además de hasta 96 lanzamientos diarios de respaldo. Recortar segundos no elimina esos arranques. Para eliminarlos conservando la
frecuencia habría que trasladar el script, su estado y sus avisos a otro servicio de ejecución.

### 6. Vigila al vigilante (recomendado, gratis)

Si el monitor deja de ejecutarse (token de Cloud Scheduler caducado, workflow desactivado, fallo de GitHub),
nadie te avisaría. [healthchecks.io](https://healthchecks.io) lo resuelve: cada ejecución le manda una señal y,
si deja de llegar, te escribe él.

1. Crea una cuenta gratuita y pulsa **Add Check**.
2. Con Cloud Scheduler: **Period** 5 minutos y **Grace Time** 30 minutos. Solo con el cron de GitHub, que es
   irregular: **Period** 1 hora y **Grace Time** 6 horas.
3. Copia la **Ping URL** (`https://hc-ping.com/…`) y guárdala como secreto `HEALTHCHECK_URL`.

Si una ejecución termina en error, el monitor manda la señal de fallo y healthchecks.io también te avisa. Si
desactivas el monitor a propósito, pausa también el check en healthchecks.io.

## Eventos del bot (opcional): un solo aviso por incidente

<details>
<summary>Formato de los eventos y qué hace el monitor con cada uno</summary>

Si tu bot puede hacer una petición HTTP, que avise al monitor dejando un mensaje en el tema privado
`<NTFY_TEMA>-ctl` de ntfy (no lo suscribas en el móvil: es solo para el monitor). Cuerpo de la petición
`POST https://ntfy.sh/`:

```json
{"topic": "<NTFY_TEMA>-ctl", "message": "{\"tipo\": \"pausa\", \"cuando\": \"2026-10-20T20:00:00+02:00\"}"}
```

| `tipo` | Cuándo lo envía el bot | Qué hace el monitor |
|---|---|---|
| `pausa` | Al cerrarlo tú a propósito (o al pulsar «Ya lo sé» en el móvil) | No manda alertas de caída; un correo al día si sigue apagado; el verde, sin sonar |
| `arranque` | Al encenderse, con `"causa"`: qué le pasó al ordenador | Quita la pausa y pone esa causa en el aviso verde |
| `caida_avisada` | Si se detiene por un error y ya te avisó él | No repite el aviso rojo; los recordatorios y el verde siguen |

- `cuando` mejor con zona horaria (`+02:00` o `Z`). Sin zona se entiende hora de Madrid. Si falta o va
  adelantada más de 5 minutos respecto a cuándo llegó a ntfy, vale la hora de ntfy.
- Los eventos se aplican en el orden en que llegaron a ntfy.
- Tras un `arranque`, el bot debe volver a responder como siempre: si aún no responde, el fallo se confirma a
  los 2 minutos igual que cualquier otro (no hay alarma instantánea por arrancar despacio).
- ntfy guarda los mensajes 12 horas. La `causa` de un arranque **no se guarda en el repositorio** (que es
  público): el monitor la vuelve a leer de ntfy hasta que el bot responde. Aun así, no envíes datos de
  clientes ni claves en estos eventos: viajan por ntfy.sh. Sin eventos, el monitor funciona igual.

</details>

## Uso diario

**Apagados intencionados.** Pausa con fin automático (hora de Madrid), para no olvidarte de reactivarlo:
**Settings → Secrets and variables → Actions → Variables → New repository variable**, nombre
`PAUSA_HASTA`, valor `2026-10-20 08:00` (o solo `2026-10-20` para todo el día). Al llegar esa hora vuelve a
vigilar solo; bórrala para reanudar antes. Desde la terminal:

```bash
gh variable set PAUSA_HASTA --body "2026-10-20 08:00" -R <tu-usuario>/<tu-repositorio>
gh variable delete PAUSA_HASTA -R <tu-usuario>/<tu-repositorio>
```

Para pararlo sin fecha: **Actions → Bot sync monitor → ⋯ → Disable workflow** (y *Enable* para volver).
Si tu bot envía el evento `pausa` (ver arriba), basta con cerrarlo: no hace falta pausar el monitor. Y si ya
te llegó el aviso rojo, pulsa «Ya lo sé» en el móvil.

**Horas de silencio.** Variable `HORAS_SILENCIO` (por defecto `0-8`, hora de Madrid): en esas horas los
recordatorios y los verdes no suenan en el móvil. `23-7` cruza la medianoche; `0-0` lo desactiva. Los correos
dicen las horas que tengas puestas.

**Confirmación.** Variable `CONFIRMAR`: segundos entre la primera comprobación fallida y la que la confirma
(por defecto `120`, entre `30` y `240`).

**Si cambias una clave** (la del buzón o la de la app de Meta), actualiza el secreto correspondiente. Si el
correo o el push falla, el monitor reintenta solo el canal pendiente mientras el aviso siga vigente.
La ejecución queda en rojo si no se entrega un aviso previsto. Una transición nueva sustituye al aviso anterior.

## Panel, diagnóstico e informes

Abre `PANEL.md` en la rama `estado` o toca una notificación para ver el diagnóstico y el historial.
El panel aparece también en el resumen de cada ejecución correcta. Los tres botones de una caída permiten
reconocerla, pedir otro aviso en 30 minutos o aplazarlo dos horas. El plazo empieza al recibir la pulsación
en ntfy. Se avisa en la primera comprobación posterior al vencimiento si sigue caído. Los botones caducan
al cerrar la incidencia. Las notificaciones antiguas sin identificador se ignoran.

El panel agrupa por día de Madrid. La disponibilidad es el tiempo observado en servicio dividido por la suma
del tiempo observado en servicio y en caída. Se estima con el último estado conocido entre muestras.
Se excluyen pausas, errores de Meta y huecos mayores que dos intervalos. Los tiempos de recuperación son
tiempos transcurridos entre detecciones, incluidos posibles huecos. El monitor no sabe quién recuperó el bot.
Se guardan 93 días de agregados, 24 franjas horarias, hasta 96 latencias de referencia y los últimos 20 cambios.
El historial Git conserva versiones anteriores. Cada lanzamiento publica un estado, incluso si toma varias muestras.
Para reducir el tamaño del historial, los días se guardan en líneas independientes y se omiten commits idénticos.

| Variable de Actions | Valor inicial | Efecto |
|---|---|---|
| `INFORME_SEMANAL` | `1` | Correo el lunes desde las 09:00 de Madrid o al reanudarse esa semana, si hay muestras de la anterior. Usa `0` para desactivarlo. |
| `INTERVALO_MIN` | `5` | Frecuencia esperada. Avisa por correo tras cuatro intervalos sin lanzamientos externos. Los lanzamientos manuales también cuentan. |
| `LENTO_MS` | `1000` | Marca respuestas lentas en el panel. |
| `DEGRADADO_MS` | `3000` | Avisa por correo tras tres respuestas correctas consecutivas por encima o en el umbral. |

El monitor firma `X-Monitor-Salud` con HMAC-SHA256 del texto `monitor-salud-v1:<segundos Unix>`
y el secreto de la app. Envía la fecha y la firma hexadecimal separadas por dos puntos.
Los bots sin esta opción siguen funcionando. Si están disponibles, la cola, el tiempo activo y los segundos
desde el último ciclo se incluyen en el correo de degradación. No se publican en el panel ni en el estado.
Si el bot indica que el trabajador está detenido se confirma el fallo aunque el HTTP sea 200.
El control de frecuencia depende de que alguna ejecución llegue a arrancar. Mantén el vigilante externo.

### Prevención y diagnóstico

Abre [panel.html](panel.html) en un navegador local. Selecciona un archivo de estado o pulsa «Consultar GitHub»
para leer los agregados públicos de este repositorio. El panel no se publica como sitio. No envía el archivo
seleccionado. Los periodos de 7, 30 y 90 días incluyen el día de la última muestra. La vista de 24 horas
usa franjas horarias y marca los datos con más de 25 minutos de antigüedad.

El diagnóstico firmado puede incluir el estado de la base y observaciones de los últimos 15 minutos de IA,
WooCommerce y envío por WhatsApp. No envía consultas de pago, pedidos ni mensajes de prueba. Un proveedor
sin actividad reciente queda sin confirmar. Un error observado genera un correo con una acción específica.
Se informa de la recuperación al recibir otra muestra correcta. Se registra cuántas muestras tenían al menos
cinco tareas. Los recuentos exactos de la cola y la antigüedad de cada tarea no se publican.

La cola avisa tras tres aumentos consecutivos, diez tareas durante tres minutos o una espera de cinco minutos.
El aviso se emite al observar la condición y depende de la frecuencia de comprobación. La latencia también
se compara con su referencia tras 20 muestras. Se avisa tras tres respuestas que alcanzan el mayor de
500 ms, tres veces la mediana o 1,5 veces el percentil 95. Un corte aislado no dispara el aviso.

| Variable en Actions | Funcionamiento |
|---|---|
| `CAMPANA` | Desactivada por defecto. Usa `1` para campaña o `auto` del 1 de diciembre al 7 de enero, hora de Madrid. |
| `INTERVALO_CAMPANA` | Por defecto 5 minutos. Con `1` y lanzamientos externos cada cinco minutos, toma hasta cinco muestras por ejecución. |
| `SILENCIO_CAMPANA` | Horas de silencio durante la campaña. Si falta, hereda el horario normal. |
| `COLA_AVISO`, `ESPERA_COLA` | Umbrales de tareas y segundos. En campaña se usan cinco tareas durante un minuto y 180 segundos de espera salvo ajuste explícito. |
| `INFORME_MENSUAL` | `1` por defecto. Resume el mes anterior desde las 09:00 de Madrid y compara con el precedente. Usa `0` para desactivarlo. |
| `APERTURA`, `CIERRE` | Horas del intervalo comercial diario, de 9 inclusive a 21 exclusive por defecto. Se cuenta la hora de confirmación. |
| `EXIGIR_VIGILANTE` | Con `1` falla la ejecución si falta el secreto `HEALTHCHECK_URL`. Un destino configurado que falla siempre se señala. |

En campaña se confirma a los 30 segundos, se adelanta el primer recordatorio al minuto 10 y se sustituye el
informe semanal por uno diario. Solo los lanzamientos externos o manuales agrupan muestras, hasta cinco minutos
por lote. Si una comprobación falla o rebasa la siguiente hora prevista, se detiene el lote. El guardado se
hace al final. Los retrasos de GitHub pueden afectar a la frecuencia. El modo intensivo aumenta el tiempo
de ejecución. Comprueba los límites de la cuenta antes de usarlo. No cambia la configuración de Cloud Scheduler.

El secreto opcional `VENCIMIENTOS` contiene únicamente nombres y fechas conocidas, nunca claves. Ejemplo
`{"GitHub Scheduler":"2027-03-15","Meta":"2027-04-30","TLS":"2027-06-01"}`. El propietario actualiza las fechas
al renovar. El aviso llega al primer umbral pendiente de 30, 15, 7, 1 o 0 días. No se consultan credenciales
ni se renuevan automáticamente. El aviso mensual cuenta eventos `recuperacion` del supervisor local recibidos
por ntfy. No atribuye al supervisor todas las recuperaciones observadas.

### Vigilancia independiente opcional

Configura Healthchecks.io como se explica arriba o utiliza un tercer equipo independiente con Python y SMTP.
Para esta segunda opción, una vez que haya una muestra del nuevo monitor, programa cada cinco minutos en ese
equipo `python scripts/vigilar_monitor.py --repo usuario/repositorio --estado-local control-vigilante.json`.
Usa las mismas variables SMTP y AVISOS_EMAIL. Reserva un archivo local exclusivo para el vigilante.
Se avisa a los 25 minutos sin muestras o tras tres lecturas fallidas seguidas y se notifica la recuperación.
La lectura pública de GitHub puede tener retraso de caché. Si vas a desactivar la vigilancia intencionadamente,
pausa también el control externo. El código no programa tareas ni crea cuentas por sí solo.

## Tiempos reales

Con Cloud Scheduler cada 5 minutos y la confirmación a los 2 minutos, el aviso rojo llega **unos 3-8
minutos** después de la caída (horas si solo usas el cron de GitHub). Una ejecución con el bot funcionando
dura unos segundos; con el bot caído, de 1 a 5 minutos. Un corte de uno o dos minutos no avisa.

## Seguridad y privacidad

- Ningún dato privado va en el código: credenciales, nombre de tu negocio y textos personalizados son
  secretos cifrados. GitHub los oculta en los registros y nadie, ni tú, puede volver a leerlos.
- Los registros de Actions de un repositorio público los puede leer cualquiera: el script nunca imprime
  secretos ni la dirección de tu bot. De un servicio de túneles compartido dice solo el servicio
  (`***.trycloudflare.com`); de un dominio propio, ni eso (`*** (dominio propio)`).
- `estado.json` (rama `estado`, pública) guarda fechas, categorías, cursor de ntfy, canales pendientes y contadores,
  pero no de quién es, su dirección ni ningún texto que mande el bot.
- `monitor.py` nunca recibe el token de GitHub: el checkout no guarda credenciales y solo
  `scripts/workflow.sh` usa el token, para leer y guardar el estado y saber cuándo fue la ejecución anterior.
- El workflow del monitor no se ejecuta con *pull requests*: quien copie el repositorio no puede llegar a tus
  secretos. El de tests sí, pero no usa ningún secreto.
- Las acciones de terceros (`actions/checkout`, `actions/setup-python`) van fijadas a un commit concreto.
- No pongas datos personales en descripciones, temas ni mensajes de commit.
- Protege tu cuenta de GitHub con verificación en dos pasos: guarda la clave de tu app de Meta.

## Dónde está el estado

<details>
<summary>La rama <code>estado</code> y cómo empezar de cero</summary>

En la rama **`estado`**, que contiene `estado.json` y `PANEL.md`. Así el historial de `main` no se llena de
«Actualiza estado» y tus cambios nunca chocan con los del monitor. El monitor la lee al empezar cada ejecución
(nunca un estado viejo) y solo hace commit si cambia; si alguien la movió mientras tanto, no la pisa: la
ejecución termina en rojo y la siguiente parte del estado nuevo.

Para empezar de cero (por ejemplo, tras tener el monitor desactivado mucho tiempo), borra la rama `estado`: la
siguiente ejecución la vuelve a crear. Si vienes de una versión anterior, el `estado.json` de `main` ya no se
usa y la primera ejecución empieza de cero.

</details>

## Que no se apague solo

<details>
<summary>El latido mensual</summary>

GitHub desactiva los cron de los repositorios públicos tras 60 días sin actividad. Si `main` lleva 25 días sin
ningún commit, el monitor hace uno que solo actualiza `.github/latido`. Con Cloud Scheduler da igual: lanza el
workflow por su cuenta.

</details>

## Problemas frecuentes

<details>
<summary>Síntomas y soluciones</summary>

| Síntoma | Causa y solución |
|---|---|
| La ejecución termina en rojo y GitHub te escribe «Run failed» | Revisa la configuración y los canales de entrega. Si el estado está dañado, restaura una versión válida de la rama de estado. |
| «Internal server error» antes de empezar los pasos | Fallo interno de GitHub. La siguiente ejecución vuelve a comprobar el bot; se puede reintentar la fallida en Actions. No cuenta como una comprobación correcta al calcular huecos del monitor. |
| «No puedo comprobar el bot» | Meta lleva 30 minutos sin contestar al monitor: fallo pasajero, o la clave de la app cambió (actualiza `WHATSAPP_APP_SECRET`). |
| «Meta no tiene ninguna dirección activa» | El webhook de WhatsApp de la app está vacío o sin el campo `messages`: arranca el bot para que lo registre. |
| No aparecen ejecuciones | Workflow desactivado (actívalo en Actions) o la tarea de Cloud Scheduler da 401 (renueva el token). Con `HEALTHCHECK_URL`, healthchecks.io te avisa. |
| Llegan avisos estando el bot encendido | Comprueba que `/salud` responde desde fuera de tu red con `{"estado": "ok"}`. |
| «No se pudo guardar el estado» | Alguien cambió la rama `estado` durante la ejecución. La siguiente ejecución parte del estado nuevo. |

</details>

## Contenido

| Archivo | Qué es |
|---|---|
| `monitor.py` | El vigilante (Python 3.10+, solo biblioteca estándar) |
| `scripts/workflow.sh` | Leer y guardar el estado, latido y aviso a healthchecks.io |
| `.github/workflows/monitor.yml` | Cuándo y cómo se ejecuta el monitor |
| `.github/workflows/tests.yml` | Tests en cada push (Python 3.10 y 3.13) |
| `tests/` | Tests de `monitor.py` y de `scripts/workflow.sh` |
| `docs/img/` | Correos de ejemplo de este README (datos ficticios) |
| `estado.json` (rama `estado`) | Último estado conocido (lo actualiza el propio workflow) |
