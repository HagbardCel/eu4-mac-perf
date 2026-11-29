import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "benchmark"))
from mesh_record_layout import export_tables, load_layout  # noqa: E402
from mesh_record_layout_tables import C_TABLES  # noqa: E402


class MeshRecordLayoutTests(unittest.TestCase):
    def test_layouts_cover_full_records(self):
        for name in ("sflushdata_0x50", "mesh_draw_subrecord_0xe8"):
            doc, ranges = load_layout(name)
            self.assertEqual(sum(item["size"] for item in ranges), doc["record_size_bytes"])

    def test_python_tables_match_json(self):
        exported = export_tables()
        for key, table in exported.items():
            expected = [
                (item["offset"], item["size"], item["comparison_policy"])
                for item in table["ranges"]
            ]
            self.assertEqual(expected, list(C_TABLES[key]))


if __name__ == "__main__":
    unittest.main()
