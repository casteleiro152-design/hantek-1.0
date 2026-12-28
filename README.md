# HantekScope — Hantek 1008C

Aplicación de escritorio independiente para Windows, con interfaz propia y adquisición USB basada en el proyecto abierto `mfg92/hantek1008py`.

## Qué incluye esta versión
- Interfaz oscura original para ocho canales analógicos.
- Conexión USB por VID/PID `0783:5725`.
- Inicialización y calibración de offsets mediante la biblioteca Hantek1008Py.
- Adquisición continua (ROLL) usando el motor de protocolo de Hantek1008Py.
- Visualización de las ocho señales.
- Métricas iniciales Vpp y RMS por canal.
- Grabación de bloques de muestras en CSV.
- Compilación automática de un EXE de Windows x64 mediante GitHub Actions.

## Importante sobre el controlador de Windows
Esta versión intenta abrir el equipo con PyUSB/libusb. El controlador original que aparece en el equipo del usuario es Hantek 3.4.7.0 (`oem130.inf`, servicio `DSO6CDE`). Que Windows y el software OEM reconozcan el instrumento no garantiza que libusb pueda reclamar la interfaz USB al mismo tiempo. El programa no cambia ni desinstala el controlador. Si el driver OEM mantiene la interfaz ocupada, la conexión dará un error explícito; no se debe ejecutar Zadig ni sustituir el driver sin decidirlo primero.

El autor de Hantek1008Py indica que Windows no ha sido probado y que el protocolo fue invertido parcialmente para su investigación; no garantiza precisión o fiabilidad universal. Por ello, las mediciones de esta primera integración deben contrastarse con el software original y una señal conocida antes de usarse para diagnóstico.

## Crear el EXE con GitHub
1. Crea o abre el repositorio `HantekScope`.
2. Sube el contenido completo de este ZIP a la raíz del repositorio, incluyendo la carpeta oculta `.github`.
3. Abre la pestaña **Actions** y habilita GitHub Actions si GitHub lo solicita.
4. Selecciona **Build HantekScope for Windows**.
5. Espera a que termine en verde.
6. Abre la ejecución y descarga el artefacto **HantekScope-Windows-x64**.
7. Extrae el ZIP descargado y ejecuta `HantekScope.exe` en tu PC con el Hantek conectado.

## Uso
1. Cierra el software original de Hantek antes de conectar desde HantekScope.
2. Conecta el Hantek 1008C.
3. Ejecuta `HantekScope.exe` y pulsa **CONECTAR**.
4. Si la adquisición inicia, aparecerán las trazas y las métricas.
5. Usa **GRABAR CSV** para guardar bloques de muestras.

## Licencias
- Hantek1008Py: Apache License 2.0. Su archivo de licencia se descarga en la compilación desde el repositorio original y se conserva en `vendor/`.
- Este proyecto de interfaz: código original de este repositorio.

## Limitaciones de esta primera entrega
- Se implementa modo continuo ROLL a 440 muestras/s/canal porque es el modo de adquisición documentado por la biblioteca integrada.
- La escala vertical y el timebase se inicializan con los valores de la biblioteca; los controles de configuración avanzada se añadirán tras validar adquisición y calibración en el equipo físico.
- No se incluye generador de señales.
- No se afirma que el EXE esté probado en el Hantek físico hasta que el usuario lo ejecute y se contraste la lectura.
