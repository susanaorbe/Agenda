# Agenda Deportiva

Generador estático de agenda deportiva en español que unifica eventos y canales de distintas fuentes y publica un único archivo `index.html` autocontenido mediante GitHub Actions.

## Arquitectura del proyecto

- `generate_agenda.py`: punto de entrada que coordina la actualización de canales, el raspado de fuentes, el informe de salud del scraping y la generación de `index.html`.
- `config.py`: zona horaria (`Europe/Madrid`), sesión HTTP con reintentos, normalización de texto, franjas horarias y listas/regex de canales excluidos.
- `rules.py`: motor de clasificación por deporte y competición, marcado de favoritos, limpieza de tarjetas y claves de deduplicación.
- `scrapers.py`:
  - Actualización de `channels.json` desde la API de CDN Live TV.
  - Extracción de `futbolenlatv.es` y `FCTV33` (con resolución dinámica vía Taplink, override por variable de entorno y caché local).
  - Extracción de favoritos y emisoras adicionales desde `sport-tv-guide.live` mediante Playwright.
- `renderer.py`: unificación, cruce de canales online, escape HTML/JSON e inyección de plantilla.
- `templates/agenda.html`, `static/agenda.css`, `static/agenda.js`: interfaz web oscura con filtros combinables por franja horaria, deporte, fuente, competición, búsqueda tolerante a horas, favoritos en `localStorage` y reproductor modal.
- `tests/test_rules.py`: batería de pruebas unitarias para reglas de clasificación, configuración y renderizado.

## Ejecución local

```bash
pip install -r requirements.txt
python -m playwright install chromium
python generate_agenda.py
```

## Variables de entorno opcionales

| Variable | Descripción |
| :--- | :--- |
| `SPORT_TV_GUIDE_USER` | Usuario de `sport-tv-guide.live` (opcional; si falta se omite esa fuente). |
| `SPORT_TV_GUIDE_PASS` | Contraseña de `sport-tv-guide.live`. |
| `FCTV33_DOMAIN_OVERRIDE` | Fuerza un dominio concreto para FCTV33 sin pasar por Taplink. |
| `MIN_EXPECTED_EVENTS` | Mínimo de eventos totales esperados (por defecto `1`). |
| `STRICT_SCRAPE_CHECK` | Si es `1`, devuelve código de salida `1` cuando no se alcance `MIN_EXPECTED_EVENTS`. |
| `DISABLE_EXTERNAL_STREAM_LINK` | Si es `1`, oculta el enlace externo del icono de cabecera. |
| `EXTERNAL_STREAM_PORTAL_URL` | URL personalizada para el icono de cabecera. |
| `EXTERNAL_STREAM_PORTAL_LABEL` | Texto/título accesible para el icono de cabecera. |

## Pruebas

```bash
python -m unittest discover -s tests -p "test_*.py" -v
```
