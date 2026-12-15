# Ajustes de `/list` en `settings.json` (5.7.1-swarm-beta2)

Se editan a mano en `settings.json`, en el volumen de configuración (`/app/config`), y se releen al **reiniciar el bot**. Una entrada inválida se ignora sin afectar a las demás; el bot no reescribe el archivo salvo cuando cambias otro ajuste, y entonces conserva estas claves.

## `listing_aliases` (sin cambios respecto a la beta1)

```json
{
  "listing_aliases": {
    "swarm": {
      "<cluster-id>": {"<service-id>": "Web"}
    },
    "containers": {
      "<host-id>": {"<nombre-real-del-contenedor>": "Media"}
    }
  }
}
```

## `listing_groups` (nuevo)

Agrupa servicios Swarm bajo un nombre propio en lugar de su stack.

```json
{
  "listing_groups": {
    "swarm": {
      "<cluster-id>": {
        "<service-id>": "Mi app",
        "<otro-service-id>": "Mi app"
      }
    }
  }
}
```

| Parte | Tipo | Regla |
|---|---|---|
| `listing_groups` | objeto | Por defecto `{}`. Si no es un objeto, se ignora entero |
| `"swarm"` | objeto | Única clase que el listado consulta; otras claves no tienen efecto |
| `<cluster-id>` | cadena | ID **completo** del clúster: `docker info --format '{{.Swarm.Cluster.ID}}'` |
| `<service-id>` | cadena | ID **completo** del servicio: `docker service inspect <servicio> --format '{{.ID}}'` |
| nombre del grupo | cadena | De 1 a 80 caracteres tras quitar espacios de los extremos; solo caracteres imprimibles (sin saltos de línea ni de control). Si no cumple, esa entrada se ignora |

Comportamiento:
- Sustituye al stack del servicio; los servicios sin entrada conservan su stack.
- Los nombres iguales sin distinguir mayúsculas se fusionan en un grupo (se muestra la grafía del primero en orden alfabético).
- Un servicio sin stack y sin entrada se muestra primero, sin encabezado.
- Un ID de servicio inexistente no hace nada. Si eliminas y recreas el servicio, tiene un ID nuevo y hay que reasignarlo.
- El nombre se recorta a 120 columnas de Telegram al mostrarse y se escapa para HTML.

## `listing_show_canonical` (nuevo)

```json
{
  "listing_show_canonical": true
}
```

| Valor | Efecto |
|---|---|
| `false` (por defecto) o ausente | Formato compacto: solo el alias o nombre corto, ID de clúster solo si hay varios |
| `true` | Diagnóstico, como en la beta1: `Alias (nombre-real)` en cada fila y el ID completo del clúster |
| cualquier otra cosa (`"true"`, `1`, `"yes"`) | Se trata como `false`: solo vale el booleano JSON `true` |

## Ejemplo completo

```json
{
  "listing_aliases": {
    "swarm": {"yf7pj3rhij7w90oz4motw73f6": {"abc123def456ghi789jkl012m": "Tienda"}}
  },
  "listing_groups": {
    "swarm": {"yf7pj3rhij7w90oz4motw73f6": {"abc123def456ghi789jkl012m": "Mi tienda"}}
  },
  "listing_show_canonical": false
}
```

(Los IDs de este ejemplo son inventados.)

## Compatibilidad

Un `settings.json` de la beta1, sin `listing_groups` ni `listing_show_canonical`, funciona igual: las claves nuevas toman sus valores por defecto y los alias se conservan (cubierto por una prueba). Volver a la beta1 con estas claves presentes está pensado para que las ignore, pero no se ha comprobado: el procedimiento de rollback restaura la copia de configuración.
