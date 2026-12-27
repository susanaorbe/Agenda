import re
from urllib.parse import urljoin


_STREAM_SRC_RE = re.compile(
    r"""https?://[^\s"'<>]+/(?:stream|cast)/stream-\d+\.php(?:\?[^\s"'<>]*)?""",
    re.IGNORECASE,
)
_PLAYER_OPT_RE = re.compile(
    r"""<(?:button|a|option)[^>]*(?:data-(?:url|src|stream|player)|value)=["']([^"']+)["'][^>]*>([^<]*)</""",
    re.IGNORECASE,
)


def _normalize_stream_sources(raw_html: str, base_url: str, stream_id: str) -> list[dict[str, str]]:
    sources: list[dict[str, str]] = []
    seen: set[str] = set()

    def add_source(label: str, url: str) -> None:
        full = urljoin(base_url, (url or "").strip())
        if not full or "/watch.php" in full.lower() or full in seen:
            return
        seen.add(full)
        sources.append({
            "label": re.sub(r"\s+", " ", label or "").strip() or f"Opción {len(sources) + 1}",
            "url": full,
        })

    for idx, match in enumerate(_STREAM_SRC_RE.findall(raw_html or ""), start=1):
        add_source("Embed code" if idx == 1 else f"Stream {idx}", match)

    for raw_url, raw_label in _PLAYER_OPT_RE.findall(raw_html or ""):
        clean_label = re.sub(r"\s+", " ", raw_label or "").strip()
        if "stream" in raw_url.lower() or "player" in clean_label.lower():
            add_source(clean_label or f"Player {len(sources) + 1}", raw_url)

    if stream_id:
        add_source("Stream", f"{base_url}/stream/stream-{stream_id}.php")
        add_source("Cast", f"{base_url}/cast/stream-{stream_id}.php")

    return sources


def update_channels_json_from_api() -> None:
    """Deshabilitado temporalmente mientras CDN Live está comentado."""
    return


def get_active_daddylive_domain() -> str:
    return "dlstreams.pk"


def fetch_daddylive_24_7_channels(domain: str = "dlstreams.pk") -> list[dict]:
    """Plantilla base de canales DaddyLive con opciones de stream (sin watch.php)."""
    base_url = f"https://{domain}"
    sample_ids = [
        ("466", "Diema Sport 2 Bulgaria (ID 466)"),
        ("531", "Antena 3 Spain (ID 531)"),
    ]
    channels: list[dict] = []
    for stream_id, name in sample_ids:
        sources = _normalize_stream_sources("", base_url, stream_id)
        channels.append({
            "id": stream_id,
            "stream_id": stream_id,
            "name": name,
            "url": sources[0]["url"] if sources else f"{base_url}/stream/stream-{stream_id}.php",
            "sources": sources,
            "source": "daddylive",
        })
    return channels


def fetch_and_parse_agenda() -> list[dict]:
    return []
