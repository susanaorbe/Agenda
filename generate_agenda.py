from renderer import generate_html
from scrapers import (
    fetch_and_parse_agenda,
    get_active_daddylive_domain,
    update_channels_json_from_api,
)


def main():
    update_channels_json_from_api()
    daddylive_domain = get_active_daddylive_domain()
    agenda_events = fetch_and_parse_agenda()
    final_html = generate_html(agenda_events, daddylive_domain=daddylive_domain)
    with open("index.html", "w", encoding="utf-8") as out_f:
        out_f.write(final_html)
    print("index.html generado correctamente.")


if __name__ == "__main__":
    main()
