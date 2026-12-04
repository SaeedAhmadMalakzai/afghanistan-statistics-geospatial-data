"""The title of an OCHA incident names the place the map shows (pure)."""
from __future__ import annotations

from naqsha.ingest.connectors.humanitarian import Place, incident_title

UNITS = {"AF2008": ("AF20", "Khulm", 2), "AF20": ("AF", "Samangan", 1), "AF21": ("AF", "Balkh", 1),
         "AF1401": ("AF14", "Khost", 2), "AF14": ("AF", "Khost", 1)}


def test_an_incident_keeps_the_sources_names_when_the_province_agrees():
    p = Place("AF1401", "AF14", "same", "AF1401", "Khost", source_province="AF14")
    assert incident_title("Flood", "Khost", "Khost", p, UNITS) == "Flood in Khost, Khost"


def test_an_incident_ocha_lists_under_another_province_is_titled_where_the_map_draws_it():
    p = Place("AF2008", "AF20", "renumbered", "AF2110", "Khulm", "Khulm", source_province="AF21")
    assert incident_title("Earthquake", "Khulm", "Balkh", p, UNITS) == "Earthquake in Khulm, Samangan"
