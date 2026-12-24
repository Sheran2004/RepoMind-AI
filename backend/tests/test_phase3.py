import os
import tempfile
import unittest
from contextlib import closing
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from fastapi.testclient import TestClient

from app import store
from app.main import app
from app.services.architecture import analyze_graph, strongly_connected_components


def archive(files):
    data = BytesIO()
    with ZipFile(data, "w") as z:
        for path, content in files.items():
            z.writestr(path, content)
    return data.getvalue()


class GraphAlgorithmTests(unittest.TestCase):
    def test_empty_graph(self):
        result = analyze_graph([], [])
        self.assertEqual(result["metrics"]["nodes"], 0)
        self.assertEqual(result["metrics"]["density"], 0)
        self.assertEqual(result["cycles"], [])

    def test_deep_graph_no_recursion_failure(self):
        nodes = [str(i) for i in range(2000)]
        adjacency = {node: set() for node in nodes}
        reverse = {node: set() for node in nodes}
        for i in range(1999):
            adjacency[str(i)].add(str(i+1))
            reverse[str(i+1)].add(str(i))
        self.assertEqual(len(strongly_connected_components(nodes, adjacency, reverse)), 2000)
        adjacency["1999"].add("0")
        reverse["0"].add("1999")
        self.assertEqual(len(strongly_connected_components(nodes, adjacency, reverse)), 1)


class ArchitectureAPITests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "repo.db"
        self.path_patch = patch.object(store, "DB_PATH", self.db)
        self.path_patch.start()
        self.env_patch = patch.dict(os.environ, {"REPOMIND_DB_PATH": str(self.db)})
        self.env_patch.start()
        self.client = TestClient(app, base_url="http://127.0.0.1")
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.env_patch.stop()
        self.path_patch.stop()
        self.tmp.cleanup()

    def upload(self, files):
        res = self.client.post("/api/repositories/upload", files={"file": ("graph.zip", archive(files), "application/zip")})
        self.assertEqual(res.status_code, 201, res.text)
        return res.json()["id"]

    def graph(self, rid):
        response = self.client.get(f"/api/repositories/{rid}/architecture")
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_phase2_demo_expected_metrics(self):
        rid = self.upload({
            "demo/backend/main.py": "from .services import hello\n",
            "demo/backend/services.py": "from .models import Model\n",
            "demo/backend/models.py": "class Model: pass\n",
            "demo/frontend/App.tsx": 'import {api} from "./api";\n',
            "demo/frontend/api.ts": "export const api = 1;\n",
            "demo/frontend/package.json": '{"dependencies":{"react":"1"}}',
            "demo/backend/requirements.txt": "fastapi\n",
        })
        response = self.graph(rid)
        data = response["file_graph"]
        metrics = data["metrics"]
        self.assertEqual(metrics["nodes"], 7)
        self.assertEqual(metrics["edges"], 3)
        self.assertEqual(metrics["references"], 3)
        self.assertEqual(metrics["isolated_nodes"], 2)
        self.assertEqual(metrics["weak_components"], 4)
        self.assertEqual(metrics["cycle_groups"], 0)
        self.assertEqual(data["hotspots"][0], "file:demo/backend/services.py")
        node = next(n for n in data["nodes"] if n["label"] == "services.py")
        self.assertEqual((node["fan_in"], node["fan_out"], node["coupling"], node["instability"]), (1, 1, 2, .5))
        self.assertFalse("content" in node)
        self.assertEqual(self.client.get("/api/health").json()["version"], "1.0.0")

    def test_circular_group_and_duplicate_reference_evidence(self):
        rid = self.upload({
            "src/a.py": "from .b import fn\nfrom .b import fn2\n",
            "src/b.py": "from .a import fn\n",
            "src/c.py": "from .a import fn\n",
            "src/alone.py": "import os\n",
        })
        result = self.graph(rid)["file_graph"]
        self.assertEqual(result["metrics"]["edges"], 3)
        self.assertEqual(result["metrics"]["references"], 4)
        self.assertEqual(result["metrics"]["cycle_groups"], 1)
        self.assertEqual(result["metrics"]["cyclic_nodes"], 2)
        self.assertEqual(result["metrics"]["isolated_nodes"], 1)
        self.assertEqual(result["cycles"][0]["members"], ["file:src/a.py", "file:src/b.py"])
        edge = next(e for e in result["edges"] if e["source"] == "file:src/a.py")
        self.assertEqual(edge["reference_count"], 2)
        self.assertEqual([e["line"] for e in edge["evidence"]], [1, 2])
        self.assertTrue(edge["cyclic"])
        self.assertFalse(next(e for e in result["edges"] if e["source"] == "file:src/c.py")["cyclic"])

    def test_folder_aggregation_cross_folder_evidence(self):
        rid = self.upload({
            "web/app.js": 'import {x} from "../shared/util";\n',
            "web/another.js": 'import {x} from "../shared/util";\nimport "./app";\n',
            "shared/util.js": "export const x = 1;\n",
        })
        result = self.graph(rid)
        folders = result["folder_graph"]
        self.assertEqual(folders["metrics"]["nodes"], 2)
        self.assertEqual(folders["metrics"]["edges"], 1)
        self.assertEqual(folders["edges"][0]["file_links"], 2)
        self.assertEqual(folders["edges"][0]["reference_count"], 2)
        web = next(n for n in folders["nodes"] if n["path"] == "web")
        self.assertEqual(web["internal_links"], 1)
        self.assertEqual(web["file_count"], 2)

    def test_legacy_and_missing(self):
        with closing(store.connect()) as db, db:
            db.execute("INSERT INTO repositories VALUES(22,'legacy',1,2,'{}','2026-12-23 00:00:00')")
        self.assertEqual(self.client.get("/api/repositories/22/architecture").status_code, 409)
        self.assertEqual(self.client.get("/api/repositories/999/architecture").status_code, 404)

    def test_replacement_reflects_current_snapshot(self):
        rid = self.upload({"a.py": "import b\n", "b.py": "import a\n"})
        self.assertEqual(self.graph(rid)["file_graph"]["metrics"]["cycle_groups"], 1)
        res = self.client.post(f"/api/repositories/{rid}/replace", files={"file": ("new.zip", archive({"main.py": "print('new')\n"}))})
        self.assertEqual(res.status_code, 200, res.text)
        data = self.graph(rid)["file_graph"]
        self.assertEqual(data["metrics"]["nodes"], 1)
        self.assertEqual(data["metrics"]["cycle_groups"], 0)
        self.assertEqual(data["metrics"]["edges"], 0)
        self.assertEqual(self.client.delete(f"/api/repositories/{rid}").status_code, 204)
        self.assertEqual(self.client.get(f"/api/repositories/{rid}/architecture").status_code, 404)


if __name__ == "__main__":
    unittest.main()
