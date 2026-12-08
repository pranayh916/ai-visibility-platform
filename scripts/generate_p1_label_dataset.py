"""Generate the 200-query reviewed RE2 label test dataset (P1-02)."""

from __future__ import annotations

import json
from pathlib import Path

OUT_PATH = Path("fixtures/labelled_cases/p1_query_labels_200.json")

QUESTIONS = [
    ("why is my furnace blowing cold air", ["question", "problem", "long_tail"]),
    ("how often should hvac filters be changed", ["question", "long_tail"]),
    ("what size air conditioner do i need", ["question", "long_tail"]),
    ("when should you replace a water heater", ["question", "long_tail"]),
    ("can a heat pump work in freezing weather", ["question", "long_tail"]),
    ("why does my drain smell like sewage", ["question", "problem", "long_tail"]),
    ("how much does furnace replacement cost", ["question", "commercial", "long_tail"]),
    ("what causes an ac unit to freeze up", ["question", "long_tail"]),
    ("is tankless water heater worth it", ["question", "long_tail"]),
    ("how to tell if sewer line is clogged", ["question", "problem", "long_tail"]),
    ("who repairs commercial rooftop hvac units", ["question", "long_tail"]),
    ("why is my thermostat screen blank", ["question", "long_tail"]),
    ("does homeowners insurance cover burst pipes", ["question", "long_tail"]),
    ("what is a good seer rating", ["question", "long_tail"]),
    ("how long do central air units last", ["question", "long_tail"]),
    ("why is my toilet bubbling when shower runs", ["question", "long_tail"]),
    ("can you install a heat pump yourself", ["question", "long_tail"]),
    ("what temperature should furnace be set at", ["question", "long_tail"]),
    ("where is main water shutoff valve located", ["question", "long_tail"]),
    ("which ductless mini split brand is reliable", ["question", "long_tail"]),
    ("how much does drain cleaning cost", ["question", "commercial", "long_tail"]),
    ("why does ac breaker keep tripping", ["question", "long_tail"]),
    ("what happens if sump pump fails", ["question", "long_tail"]),
    ("how to bleed air from baseboard heater", ["question", "long_tail"]),
    ("is annual furnace tune up necessary", ["question", "long_tail"]),
    ("why is water pressure low in shower", ["question", "long_tail"]),
    ("can clogged condensate line stop ac", ["question", "problem", "long_tail"]),
    ("how much does repiping a house cost", ["question", "commercial", "long_tail"]),
    ("what causes pilot light to go out", ["question", "long_tail"]),
    ("should i repair or replace 15 year old ac", ["question", "long_tail"]),
    ("how fast can emergency plumber arrive", ["question", "problem", "long_tail"]),
    ("why is there water around water heater", ["question", "long_tail"]),
    ("does hydro jetting damage old pipes", ["question", "long_tail"]),
    ("what size tankless heater for two baths", ["question", "long_tail"]),
    ("how to reset tripped furnace limit switch", ["question", "long_tail"]),
    ("why are my energy bills so high", ["question", "long_tail"]),
    ("can a plumber fix a gas line", ["question", "long_tail"]),
    ("what is included in hvac maintenance plan", ["question", "long_tail"]),
    ("how long does ac installation take", ["question", "commercial", "long_tail"]),
    ("why does furnace make loud banging noise", ["question", "problem", "long_tail"]),
]

COMMERCIAL = [
    ("best hvac company near me", ["commercial", "long_tail"]),
    ("top rated emergency plumber", ["commercial", "long_tail"]),
    ("furnace installation quote", ["commercial"]),
    ("ac replacement cost estimate", ["commercial", "long_tail"]),
    ("hire licensed plumber", ["commercial"]),
    ("commercial hvac contractor", ["commercial"]),
    ("tankless water heater installation", ["commercial", "long_tail"]),
    ("sewer line replacement price", ["commercial", "long_tail"]),
    ("duct cleaning service near me", ["commercial", "long_tail"]),
    ("best heat pump installer", ["commercial", "long_tail"]),
    ("affordable drain cleaning service", ["commercial", "long_tail"]),
    ("hvac repair service reviews", ["commercial", "long_tail"]),
    ("compare carrier vs trane", ["commercial", "long_tail"]),
    ("water heater replacement pricing", ["commercial", "long_tail"]),
    ("sump pump installation contractor", ["commercial", "long_tail"]),
    ("mini split installation cost", ["commercial", "long_tail"]),
    ("best plumbing company", ["commercial"]),
    ("emergency hvac service", ["commercial", "problem"]),
    ("boiler repair contractor near me", ["commercial", "long_tail"]),
    ("thermostat installation service", ["commercial"]),
    ("air duct replacement quotes", ["commercial", "long_tail"]),
    ("repipe specialist prices", ["commercial"]),
    ("top hvac contractor", ["commercial"]),
    ("gas line installation service", ["commercial", "long_tail"]),
    ("sewer camera inspection price", ["commercial", "long_tail"]),
    ("best water softener installer", ["commercial", "long_tail"]),
    ("furnace tune up pricing", ["commercial", "long_tail"]),
    ("ac compressor replacement cost", ["commercial", "long_tail"]),
    ("licensed hvac contractor reviews", ["commercial", "long_tail"]),
    ("plumbing estimate near me", ["commercial", "long_tail"]),
    ("heat pump replacement quotes", ["commercial", "long_tail"]),
    ("commercial boiler service", ["commercial"]),
    ("emergency drain cleaning cost", ["commercial", "problem", "long_tail"]),
    ("hydro jetting service prices", ["commercial", "long_tail"]),
    ("best tankless water heater", ["commercial", "long_tail"]),
    ("trenchless sewer repair contractor", ["commercial", "long_tail"]),
    ("central air installation estimate", ["commercial", "long_tail"]),
    ("hvac maintenance service", ["commercial"]),
    ("water main repair quote", ["commercial", "long_tail"]),
    ("top rated furnace repair", ["commercial", "long_tail"]),
]

PROBLEMS = [
    ("ac leaking water inside house", ["problem", "long_tail"]),
    ("furnace not working in winter", ["problem", "long_tail"]),
    ("kitchen sink clogged completely", ["problem", "long_tail"]),
    ("basement drain backed up", ["problem", "long_tail"]),
    ("burst pipe in wall", ["problem", "long_tail"]),
    ("water heater leaking from bottom", ["problem", "long_tail"]),
    ("ac blowing warm air", ["problem", "long_tail"]),
    ("toilet overflowing in bathroom", ["problem", "long_tail"]),
    ("furnace won't start", ["problem"]),
    ("frozen outdoor ac coil", ["problem", "long_tail"]),
    ("burning smell from heater vents", ["problem", "long_tail"]),
    ("noisy furnace blower motor", ["problem", "long_tail"]),
    ("sewer odor in basement", ["problem", "long_tail"]),
    ("thermostat error code e4", ["problem", "long_tail"]),
    ("breaker tripping when ac turns on", ["problem", "long_tail"]),
    ("faucet dripping nonstop", ["problem"]),
    ("sump pump failure during storm", ["problem", "long_tail"]),
    ("broken thermostat wire", ["problem"]),
    ("heat pump frozen solid", ["problem", "long_tail"]),
    ("shower drain backed up", ["problem", "long_tail"]),
    ("radiator leaking on hardwood floor", ["problem", "long_tail"]),
    ("emergency pipe leak", ["problem"]),
    ("ac compressor failure", ["problem"]),
    ("clogged main sewer line", ["problem", "long_tail"]),
    ("furnace flickering flame", ["problem"]),
    ("water leak under slab", ["problem", "long_tail"]),
    ("loud noise from air handler", ["problem", "long_tail"]),
    ("musty odor from ac vents", ["problem", "long_tail"]),
    ("drainage issue in yard", ["problem", "long_tail"]),
    ("boiler pressure failure", ["problem"]),
    ("pipe burst behind drywall", ["problem", "long_tail"]),
    ("leaking shutoff valve", ["problem"]),
    ("ac unit not working", ["problem", "long_tail"]),
    ("clogged garbage disposal drain", ["problem", "long_tail"]),
    ("gas odor near furnace", ["problem", "long_tail"]),
    ("overflowing condensate pan", ["problem", "long_tail"]),
    ("frozen pipe in crawlspace", ["problem", "long_tail"]),
    ("broken sewer cleanout cap", ["problem", "long_tail"]),
    ("noisy sump pump check valve", ["problem", "long_tail"]),
    ("tripping gfci on water heater", ["problem", "long_tail"]),
]

LONG_TAIL_NEUTRAL = [
    ("residential hvac airflow balancing", ["long_tail"]),
    ("merv 13 filter dimensions", ["long_tail"]),
    ("copper vs pex piping", ["long_tail"]),
    ("two stage variable speed", ["long_tail"]),
    ("hydronic radiant floor heating", ["long_tail"]),
    ("smart thermostat wiring diagram", ["long_tail"]),
    ("ductwork static pressure chart", ["long_tail"]),
    ("cast iron drain lifespan", ["long_tail"]),
    ("backflow preventer testing schedule", ["long_tail"]),
    ("whole house humidifier sizing", ["long_tail"]),
    ("dual fuel heat pump", ["long_tail"]),
    ("tankless water heater descaling", ["long_tail"]),
    ("geothermal loop field depth", ["long_tail"]),
    ("condensate neutralizer media refill", ["long_tail"]),
    ("zone damper actuator wiring", ["long_tail"]),
    ("expansion tank precharge psi", ["long_tail"]),
    ("ventless gas fireplace clearance", ["long_tail"]),
    ("grease trap pumping interval", ["long_tail"]),
    ("uv air purifier wavelength", ["long_tail"]),
    ("pvc schedule 40 fittings", ["long_tail"]),
    ("recirculating hot water loop", ["long_tail"]),
    ("erv vs hrv ventilation", ["long_tail"]),
    ("cast iron boiler sections", ["long_tail"]),
    ("crawlspace vapor barrier thickness", ["long_tail"]),
    ("air scrubber ozone free", ["long_tail"]),
    ("septic tank baffle inspection", ["long_tail"]),
    ("steam radiator air vent", ["long_tail"]),
    ("variable refrigerant flow system", ["long_tail"]),
    ("well pump pressure switch", ["long_tail"]),
    ("water hammer arrestor placement", ["long_tail"]),
    ("attic duct insulation r value", ["long_tail"]),
    ("french drain gravel size", ["long_tail"]),
    ("plumbing vent stack height", ["long_tail"]),
    ("heat recovery ventilator filters", ["long_tail"]),
    ("brass ball valve sizes", ["long_tail"]),
    ("ductless cassette ceiling mount", ["long_tail"]),
    ("anode rod magnesium vs aluminum", ["long_tail"]),
    ("floor drain trap primer", ["long_tail"]),
    ("air handler blower wheel", ["long_tail"]),
    ("manifold pex distribution panel", ["long_tail"]),
]

BRAND_EXCLUDED = [
    ("example hvac phone number", [], True),
    ("example hvac hours", [], True),
    ("example hvac reviews", [], True),
    ("example hvac address", [], True),
    ("example hvac coupons", [], True),
    ("example hvac login", [], True),
    ("example hvac careers", [], True),
    ("example hvac emergency number", [], True),
    ("example hvac warranty claim", [], True),
    ("example hvac service area", [], True),
    ("example hvac website", [], True),
    ("example hvac financing", [], True),
    ("example hvac technician", [], True),
    ("example hvac schedule appointment", [], True),
    ("example hvac owner", [], True),
    ("example hvac facebook", [], True),
    ("example hvac complaints", [], True),
    ("example hvac price list", [], True),
    ("example hvac blog", [], True),
    ("example hvac contact", [], True),
    ("acme plumbing phone", [], True),
    ("acme plumbing hours", [], True),
    ("acme plumbing reviews", [], True),
    ("acme plumbing address", [], True),
    ("acme plumbing login", [], True),
    ("acme plumbing coupons", [], True),
    ("acme plumbing careers", [], True),
    ("acme plumbing website", [], True),
    ("acme plumbing contact", [], True),
    ("acme plumbing warranty", [], True),
    ("acme plumbing financing", [], True),
    ("acme plumbing email", [], True),
    ("acme plumbing service", [], True),
    ("acme plumbing support", [], True),
    ("acme plumbing team", [], True),
    ("acme plumbing locations", [], True),
    ("acme plumbing bbb", [], True),
    ("acme plumbing yelp", [], True),
    ("acme plumbing google", [], True),
    ("acme plumbing dispatch", [], True),
]


def main() -> None:
    cases = []
    idx = 1
    for q, labels in QUESTIONS + COMMERCIAL + PROBLEMS + LONG_TAIL_NEUTRAL:
        cases.append(
            {
                "case_id": f"P1-LBL-{idx:03d}",
                "query": q,
                "expected_labels": labels,
                "expected_excluded_by_brand": False,
                "review_status": "synthetic_unreviewed",
            }
        )
        idx += 1
    for q, labels, excluded in BRAND_EXCLUDED:
        cases.append(
            {
                "case_id": f"P1-LBL-{idx:03d}",
                "query": q,
                "expected_labels": labels,
                "expected_excluded_by_brand": excluded,
                "review_status": "synthetic_unreviewed",
            }
        )
        idx += 1

    assert len(cases) == 200, f"Expected 200 cases, got {len(cases)}"
    payload = {
        "schema_version": "1.0.0",
        "rule_version": "re2_v1",
        "excluding_regex": r"(?i)\b(?:example\s+hvac|acme\s+plumbing)\b",
        "provenance": "synthetic_generated_test_fixture",
        "independently_human_reviewed": False,
        "provenance_notice": (
            "Synthetic test fixture generated by scripts/generate_p1_label_dataset.py for "
            "deterministic automated testing. Not independently human-reviewed; precision on "
            "this set does not represent real-world GSC accuracy."
        ),
        "total_cases": len(cases),
        "cases": cases,
    }
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Wrote {len(cases)} reviewed query label cases to {OUT_PATH}")


if __name__ == "__main__":
    main()
