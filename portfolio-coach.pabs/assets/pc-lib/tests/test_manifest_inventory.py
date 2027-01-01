"""Persona manifest inventory matches folders on disk (no silent drift)."""

from __future__ import annotations

import unittest
from pathlib import Path

from pc_lib.pack_meta import load_manifest, pack_root, pack_version

LAYER_KEYS = (
    "workflows",
    "skills",
    "overlays",
    "playbooks",
    "contracts",
    "assets",
)

# Layer key -> (directory under persona root, "dir" or "file")
LAYER_DISK = {
    "workflows": ("layer0-workflows", "file"),
    "skills": ("skills", "dir"),
    "overlays": ("layer2-overlays", "file"),
    "playbooks": ("layer3-playbooks", "dir"),
    "contracts": ("contracts", "file"),
    "assets": ("assets", "dir"),
}


def _disk_locations(root: Path, rel: str, kind: str) -> set[str]:
    folder = root / rel
    if kind == "dir":
        return {f"{rel}/{p.name}" for p in folder.iterdir() if p.is_dir()}
    return {f"{rel}/{p.name}" for p in folder.iterdir() if p.is_file() and p.suffix == ".md"}


class ManifestInventoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = pack_root()
        self.manifest = load_manifest()

    def test_header_and_carried_pack_fields(self) -> None:
        self.assertEqual(self.manifest.get("kind"), "persona")
        self.assertEqual(self.manifest.get("format_version"), "0.0-draft")
        self.assertEqual(self.manifest.get("name"), "warren")
        self.assertTrue(self.manifest.get("description"))
        self.assertEqual(self.manifest.get("pabsVersion"), "0.2")
        self.assertEqual(self.manifest.get("packId"), "portfolio-coach")
        self.assertEqual(self.manifest.get("packName"), "PortfolioCoach")
        self.assertEqual(self.manifest.get("version"), "4.1.0")
        self.assertIn("six member playbooks", self.manifest.get("packDescription", ""))
        self.assertEqual(pack_version(), "4.1.0")
        self.assertEqual(self.manifest.get("license"), "Apache-2.0")
        self.assertEqual(self.manifest.get("compatibility"), {"agentSkills": ">=1.0"})
        inputs = self.manifest.get("inputs") or {}
        self.assertIn("userDatastore", inputs)
        self.assertIn("agentWorkspace", inputs)
        self.assertTrue(inputs["userDatastore"].get("required"))
        self.assertEqual(
            inputs["userDatastore"].get("layoutContract"),
            "contracts/user-datastore-layout.md",
        )

    def test_retired_pack_manifest_is_gone(self) -> None:
        self.assertFalse((self.root / "pack.pabs.json").exists())
        self.assertTrue((self.root / "manifest.json").is_file())

    def test_layer_lists_match_disk(self) -> None:
        for key in LAYER_KEYS:
            self.assertIn(key, self.manifest)
            entries = self.manifest[key]
            self.assertIsInstance(entries, list)
            self.assertTrue(entries)
            rel, kind = LAYER_DISK[key]
            disk = _disk_locations(self.root, rel, kind)
            listed = {item["location"] for item in entries}
            self.assertEqual(listed, disk, f"{key} inventory drifted from {rel}/")
            for item in entries:
                self.assertIn("name", item)
                self.assertIn("location", item)
                self.assertNotIn("type", item)
                path = self.root / item["location"]
                self.assertTrue(path.exists(), f"missing {item['location']}")
                if "description" in item:
                    self.assertIsInstance(item["description"], str)
                    self.assertTrue(item["description"])

    def test_skills_and_playbooks_carry_source_descriptions(self) -> None:
        for item in self.manifest["skills"]:
            self.assertIn("description", item, item["name"])
        for item in self.manifest["playbooks"]:
            self.assertIn("description", item, item["name"])
        playbook_names = [item["name"] for item in self.manifest["playbooks"]]
        self.assertEqual(
            playbook_names,
            [
                "datastore-inventory",
                "datastore-ingest",
                "market-regime-review",
                "portfolio-composition-review",
                "trading-activity-review",
                "symbol-trade-review",
            ],
        )


if __name__ == "__main__":
    unittest.main()
