# Swarm beta1: funcionalidades y limitaciones

## Disponible

| Área | Qué hace | Cómo se validó |
|---|---|---|
| Listado | `/list` muestra clústeres Swarm una vez, servicios por stack, réplicas `en marcha/deseadas`, estado | Dobles (753) y Swarm real de un nodo |
| Estados | Saludable, degradado, detenido a propósito, actualizándose, error, completado, desconocido. Usa el healthcheck local cuando puede observar el contenedor | Dobles; real: saludable, error y recuperación |
| Nombres | Nombre corto + nombre real; desambiguación con identidad canónica | Dobles; real |
| Alias | `listing_aliases` en `settings.json`, recarga al reiniciar el bot | Real (servicio y contenedor) |
| Histórico | Oculta tareas sustituidas solo con sucesora verificada; conserva fallos e incertidumbre | Real: rolling update, kill de tarea, servicio en bucle de fallo |
| Cobertura parcial | Aviso «Vista parcial de Swarm» y se mantienen las tareas locales | Dobles |
| Bloqueo | Start, stop, restart, delete, exec y update rechazados sobre tareas; filtrados en masivo, proyectos, programadas y auto-update | Real para las seis operaciones directas; resto con dobles |
| Limpieza | Por ID, sin force, conserva tareas Swarm y volúmenes, informa de parciales | Real (`isolated_prune_check.py`) |
| Convencional / Compose | Sin cambios de comportamiento | Real |

## Limitaciones conocidas

1. **Solo lectura de Swarm.** No hay control nativo de servicios (escalar, actualizar, reiniciar un servicio). Para eso hay que usar el manager. Está aplazado a una fase futura que debe acordarse.
2. **Notificaciones.** Siguen basadas en eventos de contenedor y pueden avisar de reemplazos normales de tareas Swarm. La reconciliación a nivel de servicio (Issue 7) no está hecha.
3. **Validación de un solo nodo.** No probados: varios nodos, nodos inaccesibles, jobs (servicios replicated-job/global-job), despliegues start-first/stop-first, discrepancias temporales entre manager y nodo.
4. **Instantáneas no atómicas.** Las consultas a Docker no forman una foto atómica. Ante una discrepancia, el bot prefiere mostrar evidencia de más hasta que un refresco posterior la reconcilie.
5. **Cobertura.** Solo se ven los nodos cuyo Docker está registrado en el bot. Un manager sí es necesario para ver el clúster. Cómo se presentan los nodos no registrados no se ha validado.
6. **Alias.** Se editan a mano en `settings.json` y necesitan reiniciar el bot. Un alias Swarm pertenece al ID de servicio: si se elimina y recrea el servicio, hay que reasignarlo.
7. **Plazos.** Cada petición de inventario tiene un timeout de 2 s; las llamadas de transporte pueden continuar hasta su propio timeout después de que venza el plazo del listado.
8. **Intermitencia sin explicar.** Un `BrokenPipeError` apareció una vez al finalizar un transporte SSH simulado (código de salida 0) y no se reprodujo; causa no demostrada.
9. **El propio bot como servicio Swarm** no se ha validado (detección del propio contenedor y actualización). El procedimiento documentado lo ejecuta como contenedor normal en un manager.
10. **Limpieza de imágenes, redes, volúmenes y caché de build** mantiene su comportamiento original y actúa sobre el daemon completo: elegir el host con cuidado.
11. **AMD64** solo verificado por emulación.
12. **Empaquetado.** El Dockerfile ya no compila la release etiquetada de upstream con comprobación SHA256, sino el árbol local: la imagen debe construirse desde un commit identificado (`--build-arg VCS_REF=<sha>`). No hay imagen publicada en ningún registro.
13. **Telemetría.** El bot informa de su versión a su cliente de telemetría; con esta beta será `5.7.1-swarm-beta1`.
