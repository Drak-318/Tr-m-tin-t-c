import ast
import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class MenuRadarRegression(unittest.TestCase):
    def test_rotating_banner(self):
        tree = ast.parse((ROOT / "quet_vb.py").read_text(encoding="utf8"))
        fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                  and n.name == "is_tayninh_menu_banner")
        env = {}
        exec(compile(ast.Module(body=[fn], type_ignores=[]), "scanner", "exec"), env)
        check = env[fn.name]
        link = "https://hdnd.tayninh.gov.vn/vi/banners/click/?id=140&s=abc"
        item = dict(title="Góp ý văn bản dự thảo", link=link)
        self.assertTrue(check(item))
        for key, value in (("title", "Dự thảo Nghị quyết"), ("doc_number", "01/NQ"),
                           ("link", link.replace("140", "141")), ("link", link + "&doc=23"),
                           ("link", link.replace("hdnd", "other")), ("pdf_url", "doc.pdf")):
            self.assertFalse(check(dict(item, **{key: value})))

    @unittest.skipUnless(shutil.which("node"), "Node.js unavailable")
    def test_radar(self):
        code = (ROOT / "apps_script/Code.gs").read_text(encoding="utf8")
        code = code[code.index("function buildMissingRadarRows_"):code.index("function updateMissingDocumentRadar_")]
        script = """
const Utilities = {formatDate:()=>''}, CONFIG = {TIMEZONE:'UTC'};
const codes = ['TT-B','TT-BGD','TT-BGDĐT12','TT-BGDDT','TT-BYT'];
const rows = codes.map(c=>['','101/2026/'+c,'','','Thông tư']);
const leads = codes.map(c=>['','','','103/2026/'+c]);
console.log(JSON.stringify(buildMissingRadarRows_(rows,'2026',leads)));
"""
        out = json.loads(subprocess.check_output(["node", "-e", code + script]))
        self.assertEqual(len(out), 2)
        for row in out:
            self.assertIn(row[6], [101])
            self.assertIn("102/2026/", row[3])
            self.assertIn("103/2026/", row[5])
        self.assertTrue(any("TT-BGDĐT" in row[0] for row in out))
