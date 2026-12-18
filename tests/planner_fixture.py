"""Use only packaged inputs for the planner integration tests by default."""
import json
import os
from pathlib import Path

import xlsxwriter

from backend import config
from backend.app import app  # ASGI entry point for the isolated test server


def build_plans():
    for index, (key, kind) in enumerate((("bagong", "outdoor"), ("saig", "indoor")), 1):
        seed = config.SEED / "projects" / (key + "-26")
        source = json.loads((seed / "project.json").read_text())
        folder = config.VENUES / f"venue-{index}-{kind}"
        folder.mkdir(parents=True)
        venue = dict(id=source["source_ref"], name=source["venue_name"], type=kind,
                     W=source["width"], H=source["height"])
        fields = ("name", "kind", "x", "y", "w", "d", "material", "spec")
        points = [dict(id=p["code"], **{k: p[k] for k in fields}) for p in source["points"]]
        (folder / "plan.json").write_text(json.dumps(dict(venue=venue, points=points), ensure_ascii=False))
        (folder / "render-marked.jpg").write_bytes((seed / "target" / f"{key}.jpg").read_bytes())
        with xlsxwriter.Workbook(folder / "quote.xlsx", {"in_memory": True}) as book:
            sheet = book.add_worksheet()
            sheet.write_row(0, 0, [venue["name"], "项目", "数量", "单位", "规格"])
            for i, p in enumerate(points, 1):
                sheet.write_row(i, 0, [p["id"], p["name"], 1, "套", p["spec"]])


if os.environ.get("SAIG28_TEST_PLANNER"):
    config.ORDER26 = Path(os.environ["SAIG28_TEST_PLANNER"]).resolve()
    config.VENUES = config.ORDER26 / "deliverables" / "venues"
    if __name__ == "__main__":
        build_plans()
