# Procedimiento: backup, despliegue y rollback (5.7.1-swarm-beta1)

Estado: **propuesta, no ejecutada**. Requiere autorización expresa antes de tocar cualquier servidor. Las rutas entre `<...>` se sustituyen por las reales; este documento no contiene credenciales y no debe recibirlas.

Modelo asumido: el bot corre como **contenedor normal** (Compose o `docker run`) en un nodo manager de Swarm, con `/var/run/docker.sock` y un volumen en `/app/config`, como en el README. Ejecutarlo como servicio Swarm no está validado.

## 0. Requisitos previos

- [ ] Autorización del usuario para acceder al servidor y desplegar.
- [ ] El commit de la beta existe y la imagen se construye desde él (`--build-arg VCS_REF=<sha>`), o se transfiere la imagen ya validada por ID.
- [ ] Ventana de mantenimiento: el bot deja de responder unos segundos y pierde la cola de mensajes en memoria.
- [ ] Nadie lanza actualizaciones ni tareas programadas durante el cambio (silenciar con `/mute` si es necesario).

## 1. Backup (antes de cambiar nada)

```sh
STAMP=$(date +%Y%m%d-%H%M%S)
BACKUP=<ruta-de-backups>/dcb-$STAMP && mkdir -p "$BACKUP" && chmod 700 "$BACKUP"

# 1. Configuración: ajustes, programaciones, caché de actualizaciones, estado.
#    Con el bot parado para una copia consistente, o aceptando una copia en caliente.
cp -a <ruta-del-volumen-config> "$BACKUP/config"

# 2. Qué imagen y configuración corre ahora.
docker inspect <contenedor-del-bot> > "$BACKUP/container-inspect.json"
docker image inspect <imagen-actual> --format '{{.Id}} {{json .RepoDigests}}' > "$BACKUP/image-id.txt"

# 3. Imagen actual, para no depender del registro durante el rollback.
docker tag <imagen-actual> dcb-rollback:$STAMP
docker save dcb-rollback:$STAMP -o "$BACKUP/image.tar"

# 4. La definición compose tal cual está desplegada.
cp <ruta-compose>.yml "$BACKUP/"
```

Comprobar: `ls -l "$BACKUP"` y que `config/settings.json` tiene tamaño no nulo. **`container-inspect.json` puede contener variables de entorno con el token de Telegram:** conservarlo con permisos 700 y no compartirlo.

## 2. Despliegue

1. Verificar la imagen candidata: `docker image inspect <imagen-beta> --format '{{.Id}} {{.Architecture}}'` y comparar con el ID que anote quien compile. Cada reconstrucción da un ID distinto: tras construir desde el commit, comparar los SHA256 de `/app/*.py` y `/app/locale/*.json` con el árbol del tag `v5.7.1-swarm-beta1`.
2. Cambiar en la definición solo `image:` a la beta (mejor por ID/digest). No cambiar volúmenes ni variables.
3. `docker compose up -d <servicio-del-bot>` (o recrear el contenedor con la misma definición).
4. No ejecutar nada más en el servidor.

## 3. Verificación posterior

Criterios observables, en este orden:

1. `docker logs --tail 50 <contenedor>`: sin tracebacks; «Connected to host ...».
2. `docker inspect --format '{{.State.Health.Status}}' <contenedor>` → `healthy`.
3. `/list` responde y muestra el clúster Swarm (`🐝 Docker Swarm <id>`) con los servicios esperados y sin avisos de vista parcial inesperados.
4. Un contenedor convencional de baja importancia: `/list` y logs funcionan, y parar/arrancar funciona.
5. Intentar parar una tarea Swarm desde el menú: debe rechazarse con «Docker Swarm gestiona …» y la tarea seguir en marcha (`docker service ps`).
6. `/schedule`: las tareas programadas existentes siguen listadas.
7. Un ciclo de comprobación de actualizaciones sin errores.

Si 1, 2 o 3 fallan, o 4–6 muestran pérdida de funcionalidad: **rollback**.

## 4. Rollback

```sh
# 1. Parar el bot nuevo.
docker compose stop <servicio-del-bot>

# 2. Restaurar la configuración (la beta añade listing_aliases y el estado «skipped» al historial).
mv <ruta-del-volumen-config> <ruta-del-volumen-config>.beta-$STAMP
cp -a "$BACKUP/config" <ruta-del-volumen-config>

# 3. Restaurar la imagen anterior si ya no está en el nodo.
docker image inspect dcb-rollback:$STAMP >/dev/null 2>&1 || docker load -i "$BACKUP/image.tar"

# 4. Restaurar la definición compose del backup (image: vuelve a la anterior) y arrancar.
cp "$BACKUP/<fichero-compose>.yml" <ruta-compose>.yml
docker compose up -d <servicio-del-bot>
```

Después repetir las comprobaciones 1–2 de la sección 3 y confirmar que `/list` funciona como antes. Conservar `*.beta-$STAMP` y los logs de la beta para diagnóstico.

El rollback no afecta a los servicios Swarm ni a los contenedores del servidor: la beta solo lee el clúster y su limpieza respeta las tareas.

## 5. Límites de este procedimiento

- No se ha ensayado en un servidor real. Debe ensayarse antes en un entorno desechable (Docker Desktop con Swarm local, o un daemon `docker:dind`), con el bot de la versión anterior y el de la beta, comprobando que el rollback restaura el estado.
- Se desconoce si la versión anterior tolera las claves nuevas de la configuración; por eso el rollback restaura la copia en lugar de editarla.
- Probar la limpieza con el daemon totalmente aislado (`docker:dind` como host del bot) no se ha hecho: exige descargar la imagen y un contenedor privilegiado, y debe autorizarse aparte.
