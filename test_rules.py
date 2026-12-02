from datetime import date
import os
import unittest

from config import (
    clean_channel_display_name,
    clean_time,
    contains_previo_or_previa,
    get_time_slot,
    is_excluded_channel,
    normalize_search_text,
)
from renderer import (
    _build_header_external_link_html,
    _build_online_channels_index,
    _is_channel_online_in_catalog,
)
from rules import (
    clean_fctv_card_lines,
    event_similarity_key,
    get_sport_and_competition,
    is_event_allowed_by_futbolenlatv_rules,
    normalize_competition_label,
    parse_motor_event,
)


class TestConfigHelpers(unittest.TestCase):
    def test_normalize_search_text(self):
        self.assertEqual(normalize_search_text("  Fútbol   España / LaLiga  "), "futbol espana laliga")

    def test_contains_previo_or_previa(self):
        self.assertTrue(contains_previo_or_previa("Previo Real Madrid - Barcelona"))
        self.assertTrue(contains_previo_or_previa("La Previa de la Jornada"))
        self.assertFalse(contains_previo_or_previa("Real Madrid - Barcelona"))

    def test_get_time_slot(self):
        self.assertEqual(get_time_slot("02:30"), "madrugada")
        self.assertEqual(get_time_slot("09:00"), "manana")
        self.assertEqual(get_time_slot("16:15"), "tarde")
        self.assertEqual(get_time_slot("21:00"), "noche")

    def test_clean_time_and_channel_name(self):
        self.assertEqual(clean_time("21:00"), "21:00")
        self.assertEqual(clean_time("99:99"), "")
        self.assertEqual(clean_channel_display_name("M+ LaLiga TV - Orange TV"), "M+ LaLiga TV")

    def test_is_excluded_channel(self):
        self.assertTrue(is_excluded_channel("LaLiga TV Bar"))
        self.assertTrue(is_excluded_channel("FIBA YouTube"))
        self.assertFalse(is_excluded_channel("M+ Liga de Campeones"))


class TestRulesClassification(unittest.TestCase):
    def test_allowed_laliga_real_madrid_favorite(self):
        sport, icon, comp, is_fav, is_cfg, _, _ = get_sport_and_competition(
            "real madrid - getafe laliga ea sports m+ laliga",
            "LaLiga EA Sports",
            "m+ laliga",
            ["Real Madrid - Getafe", "LaLiga EA Sports"],
        )
        self.assertEqual(sport, "Fútbol")
        self.assertTrue(is_fav)
        self.assertTrue(is_cfg)
        self.assertIn("LaLiga", comp)

    def test_excluded_segunda_division(self):
        sport, _, _, _, _, _, _ = get_sport_and_competition(
            "racing santander - levante laliga hypermotion",
            "LaLiga Hypermotion",
            "laliga tv hypermotion",
            ["Racing Santander - Levante"],
        )
        self.assertEqual(sport, "")

    def test_excluded_other_sports(self):
        for sample in (
            "six nations rugby francia - irlanda",
            "pga tour golf pebble beach",
            "nfl playoffs cowboys - packers",
        ):
            sport, _, _, _, _, _, _ = get_sport_and_competition(sample, "", "movistar", [sample])
            self.assertEqual(sport, "", f"Debía excluirse: {sample}")

    def test_tennis_spanish_player_allowed_and_foreign_excluded(self):
        sport_es, _, _, is_fav_es, _, _, _ = get_sport_and_competition(
            "atp madrid carlos alcaraz - jannik sinner",
            "ATP Masters 1000 Madrid",
            "movistar deportes",
            ["Carlos Alcaraz - Jannik Sinner"],
        )
        self.assertEqual(sport_es, "Tenis")
        self.assertTrue(is_fav_es)

        sport_other, _, _, _, _, _, _ = get_sport_and_competition(
            "atp madrid casper ruud - taylor fritz",
            "ATP Masters 1000 Madrid",
            "movistar deportes",
            ["Casper Ruud - Taylor Fritz"],
        )
        self.assertEqual(sport_other, "")

    def test_basketball_allowed_and_eurocup_excluded(self):
        sport_acb, _, _, is_fav_rm, _, _, _ = get_sport_and_competition(
            "baloncesto liga endesa real madrid - unicaja",
            "Liga Endesa",
            "movistar deportes",
            ["Real Madrid - Unicaja"],
        )
        self.assertEqual(sport_acb, "Baloncesto")
        self.assertTrue(is_fav_rm)

        sport_ec, _, _, _, _, _, _ = get_sport_and_competition(
            "baloncesto eurocup valencia basket - virtus",
            "EuroCup",
            "movistar deportes",
            ["Valencia Basket - Virtus"],
        )
        self.assertEqual(sport_ec, "")

    def test_motor_parsing_f1_vs_f2(self):
        comp_f1, title_f1, fav_f1 = parse_motor_event(
            "formula 1 gp de espana carrera dazn f1",
            "Fórmula 1",
            ["GP de España - Carrera"],
        )
        self.assertEqual(comp_f1, "Fórmula 1")
        self.assertTrue(fav_f1)
        self.assertTrue(title_f1)

        comp_f2, _, _ = parse_motor_event(
            "fia formula 2 gp de espana carrera",
            "Formula 2",
            ["GP de España - Carrera"],
        )
        self.assertEqual(comp_f2, "")

    def test_clean_fctv_card_lines_and_dedup_key(self):
        cleaned = clean_fctv_card_lines(["21:00", "LIVE", "Real Madrid vs Barcelona", "HD"])
        self.assertIn("Real Madrid vs Barcelona", cleaned)

        ev_a = {
            "date_obj": date(2026, 12, 2),
            "hora": "21:00",
            "deporte": "Fútbol",
            "competicion": "LaLiga",
            "evento": "Real Madrid - Barcelona",
        }
        ev_b = {
            "date_obj": date(2026, 12, 2),
            "hora": "21:00",
            "deporte": "Fútbol",
            "competicion": "LaLiga",
            "evento": "REAL MADRID - BARCELONA",
        }
        self.assertEqual(event_similarity_key(ev_a), event_similarity_key(ev_b))
        self.assertTrue(
            is_event_allowed_by_futbolenlatv_rules(
                "Fútbol", "LaLiga", "Real Madrid - Barcelona", ["M+ LaLiga"]
            )
        )
        self.assertTrue(normalize_competition_label("laliga ea sports"))


class TestRendererHelpers(unittest.TestCase):
    def test_channel_online_lookup(self):
        exact, any_country = _build_online_channels_index([
            {"name": "M+ LaLiga HD ES", "code": "ES", "status": "online"},
        ])
        self.assertTrue(_is_channel_online_in_catalog("M+ LaLiga", "ES", exact, any_country))
        self.assertFalse(_is_channel_online_in_catalog("Canal Inexistente", "ES", exact, any_country))

    def test_header_external_link_configurable(self):
        os.environ["DISABLE_EXTERNAL_STREAM_LINK"] = "1"
        try:
            self.assertEqual(_build_header_external_link_html(), "⚡")
        finally:
            os.environ.pop("DISABLE_EXTERNAL_STREAM_LINK", None)


if __name__ == "__main__":
    unittest.main()
