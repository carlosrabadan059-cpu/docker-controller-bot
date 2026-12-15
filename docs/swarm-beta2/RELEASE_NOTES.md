# Docker Controller Bot 5.7.1-swarm-beta2

Mejoras visuales de `/list` sobre la beta1. Solo cambia la presentación y su configuración: las protecciones de las tareas Swarm, la limpieza, la clasificación de estados y el ocultado de histórico son los de la beta1.

## Cambios

- **Solo el alias cuando es inequívoco.** Se oculta el nombre real entre paréntesis. Si dos filas se llamarían igual (dos alias iguales, un alias igual al nombre de otro contenedor, un nombre corto repetido en dos stacks), ambas añaden su nombre real, y si aun así coinciden, su identificador.
- **Clúster sin ID largo.** Con un solo clúster el encabezado es `🐝 Docker Swarm`. Con varios, se muestra el prefijo más corto (mínimo 8 caracteres) que los distingue.
- **Servicio saludable sin texto.** `🟢` basta. Error, degradado, actualizándose, detenido a propósito, completado y desconocido conservan su texto.
- **Agrupación personalizada.** Nuevo `listing_groups` en `settings.json`: `{"swarm": {"<cluster-id>": {"<service-id>": "Mi app"}}}`. Sustituye al stack; los nombres de grupo iguales sin distinguir mayúsculas se fusionan.
- **Compacto para móvil.** Sangría de un espacio y una línea por servicio.
- **Esquema exacto de los ajustes nuevos:** `docs/swarm-beta2/SETTINGS.md`.
- **Modo diagnóstico.** `"listing_show_canonical": true` devuelve el formato de la beta1 (nombre real junto al alias e ID completo del clúster). Los nombres reales siguen además en `/info` y en los menús.
- Las protecciones contra colisiones de alias (una orden escrita que coincide con un alias se rechaza) no cambian.

## Ejemplo

```
🐝 Docker Swarm
📦 blog
 🔴 app · 0/1 · Error
 🟠 cache · 1/2 · Degradado
📦 Mi tienda
 🟢 db · 1/1
 🟢 Tienda · 3/3
```

(servicios `shop_web` con alias «Tienda» y `shop_db`, agrupados por el usuario en «Mi tienda»; `blog_app` y `blog_cache` en su stack `blog`.)

## Compatibilidad y migración

- Claves nuevas en `settings.json`: `listing_groups` (`{}`) y `listing_show_canonical` (`false`). Se añaden con su valor por defecto; hay que reiniciar el bot para releer los cambios, como con los alias.
- Quien siga la guía de alias de la beta1 y busque el ID del clúster en `/list` ya no lo verá con un solo clúster: usar `docker info --format '{{.Swarm.Cluster.ID}}'` o el modo diagnóstico.
- Rollback a la beta1 o anterior: restaurar la copia de la configuración (ver `docs/swarm-beta1/DEPLOYMENT.md`).

## Verificación

- 762 pruebas con dobles, todas correctas (754 de la beta1 + 8 nuevas: 7 del formato y 1 de compatibilidad con la configuración de la beta1; una aserción de la beta1 se adaptó al formato compacto).
- No se repitió la validación en Swarm real ni la limpieza aislada de la beta1: este cambio no toca esas rutas.
- Imágenes locales `docker-controller-bot:swarm-beta2-arm64` y `swarm-beta2-amd64`, no publicadas en registros.
