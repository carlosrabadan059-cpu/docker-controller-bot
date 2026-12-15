# Docker Controller Bot 5.7.1-swarm-beta1

Primera versión candidata con visualización de Docker Swarm. Es una beta: el bot (`core.VERSION`) y la etiqueta OCI `org.opencontainers.image.version` declaran la misma versión, `5.7.1-swarm-beta1`, y una prueba lo comprueba. No está pensada para producción hasta completar la validación multinodo (ver «Limitaciones conocidas»).

## Novedades

- **Vista de Swarm en `/list`.** Si un manager está registrado entre los hosts, el listado muestra cada clúster una vez, con los servicios agrupados por stack o aplicación, réplicas en marcha y deseadas, y un estado: saludable, degradado, detenido a propósito, actualizándose, error, completado o desconocido.
- **Nombres legibles.** Los servicios se muestran con nombre corto; el nombre real de Docker aparece al lado.
- **Alias persistentes** (`listing_aliases` en `settings.json`) para servicios Swarm (por ID de clúster y de servicio) y para contenedores convencionales (por ID de host y nombre real).
- **Tareas históricas ocultas** únicamente cuando hay una sucesora verificada (servicio, tarea, nodo, ID de contenedor y generación). Si falta evidencia o hay contradicción, la tarea anterior sigue visible.
- **Protección de las tareas Swarm.** Arrancar, parar, reiniciar, eliminar, ejecutar comandos y recrear/actualizar contenedores gestionados por Swarm se rechaza con un mensaje explícito, también en acciones masivas, proyectos, tareas programadas (se registran como omitidas) y actualizaciones automáticas. Logs e información siguen disponibles.
- **Limpieza de contenedores más segura.** Recorre los contenedores detenidos y los elimina uno a uno por ID, sin `force` ni borrado de volúmenes; conserva las tareas Swarm e informa de cuántas conservó. Un fallo parcial se comunica con el recuento de eliminados y fallidos, y una tarea programada lo registra como fallida.
- **Textos** en los ocho idiomas (es, en, ca, de, gl, it, nl, ru).

## Cambios de empaquetado

- El `Dockerfile` copia `requirements.txt` y `src/` del contexto local en lugar de descargar el ZIP de una release de upstream; se retira `APP_SHA256`. Comprueba que existe `swarm.py` y que el código compila e importa.
- `.dockerignore` pasa a lista de inclusión (solo `Dockerfile`, `requirements.txt`, `src/*.py`, `src/locale/*.json`) con defensa extra contra credenciales y `settings.json`.
- Las etiquetas OCI `source`, `url` y `documentation` apuntan al repositorio de esta rama.
- Base `alpine:3.25.0`; dependencias sin cambios.

## Compatibilidad

- Docker convencional y Compose conservan su comportamiento (validado).
- Plataformas: se compiló `linux/arm64` y `linux/amd64`. AMD64 se verificó por emulación; no hay ejecución en AMD64 nativo.
- Los datos existentes se conservan. La beta añade la clave `listing_aliases` (vacía por defecto) a `settings.json` y un nuevo estado `skipped` en el historial de tareas programadas. Se desconoce cómo una versión anterior trata esas entradas: por eso el procedimiento de rollback restaura la copia de seguridad de la configuración.

## Verificación

- 754 pruebas con dobles (709 originales + 45 nuevas), todas correctas sobre el árbol final.
- Swarm real de un solo nodo (Docker Desktop, 15 de diciembre de 2026): listado, alias, agrupación, histórico, fallo y recuperación, bloqueo de mutaciones, limpieza y Docker/Compose, todo correcto.
- Limpieza de extremo a extremo (confirmación, dispatcher, callback, `prune_containers`) con guarda anti-recursos ajenos: `docs/swarm-beta1/isolated_prune_check.py`, 12/12.
- Las imágenes ARM64 y AMD64, recompiladas desde el árbol final, contienen los mismos 32 archivos `src/` que el repositorio (SHA256 idénticos). No se publica ninguna imagen en registros.

## English summary

First candidate with read-only Docker Swarm support: services shown in `/list` grouped by stack, with replicas, state, short names and persistent aliases; superseded task history hidden only on verified evidence; container operations on Swarm tasks blocked everywhere (menus, bulk, schedules, auto-update); container cleanup keeps Swarm tasks and volumes and reports partial failures. Native Swarm service control and smart notifications are not included. Validated on a single-node Swarm; multi-node is untested.
