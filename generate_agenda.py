from renderer import generate_html
from scrapers import (
    fetch_and_parse_agenda,
    fetch_daddylive_24_7_channels,
    get_active_daddylive_domain,
    update_channels_json_from_api,
)


def main():
    # update_channels_json_from_api()  # Comentado: CDN Live deshabilitado temporalmente
    daddylive_domain = get_active_daddylive_domain()
    daddylive_channels = fetch_daddylive_24_7_channels(daddylive_domain)
    agenda_events = fetch_and_parse_agenda()
    final_html = generate_html(
        agenda_events,
        daddylive_domain=daddylive_domain,
        daddylive_channels=daddylive_channels,
    )
    with open("index.html", "w", encoding="utf-8") as out_f:
        out_f.write(final_html)
    print("index.html generado correctamente.")


if __name__ == "__main__":
    main()
