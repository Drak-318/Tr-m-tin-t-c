"""Regression tests for the public browser attachment handoff."""
import shutil
import subprocess
import unittest
from datetime import date
from unittest.mock import patch
from scanner.worker_exchange import lead_from_row
from scanner.review_evidence import verify_review_evidence

SOURCE="https://giaoducthoidai.vn/chinh-sach/"
ARTICLE="https://giaoducthoidai.vn/chinh-sach-post768950.html"
FILE="https://cdn.giaoducthoidai.vn/files/08-2026-tt-bgddt.pdf"
REGISTRY={SOURCE:{"url":SOURCE,"name":"Báo Giáo dục và Thời đại","group":"Văn Bản TW"}}
ROW={"source":SOURCE,"article_url":ARTICLE,"link":FILE,"title":"Văn bản đính kèm – Thông tư 08/2026/TT-BGDĐT","doc_number":"08/2026/TT-BGDĐT","deep_file":True,"worker":"Browser B","id":"B-test"}

class BrowserDeepTest(unittest.TestCase):
    def test_scoped_lead_and_provenance(self):
        lead=lead_from_row(ROW,REGISTRY)
        self.assertTrue(lead["deep_file"])
        self.assertEqual(lead["discovery_article_url"],ARTICLE)
        self.assertEqual(lead["date_basis"],"unknown")
        self.assertNotIn("issue_date",lead)
        for link in ("https://cdn.nhandan.vn/a.pdf","https://cdn.giaoducthoidai.vn.evil.example/a.pdf","https://cdn.giaoducthoidai.vn/a.html","https://cdn.giaoducthoidai.vn/a.pdf?token=secret"):
            self.assertIsNone(lead_from_row({**ROW,"link":link},REGISTRY))
        self.assertIsNone(lead_from_row({**ROW,"article_url":"https://example.gov.vn/a"},REGISTRY))

    def test_unknown_file_and_conflicting_hint_preserved(self):
        lead=lead_from_row({**ROW,"title":"Văn bản đính kèm – file.pdf","doc_number":""},REGISTRY)
        self.assertEqual(lead["doc_type"],"Văn bản khác")
        self.assertFalse(lead["doc_number"])
        conflict=lead_from_row({**ROW,"conflict":True},REGISTRY)
        self.assertTrue(conflict["deep_number_conflict"])
        self.assertFalse(conflict["doc_number"])
        self.assertFalse(verify_review_evidence(conflict)["date"])

    @patch("scanner.review_evidence.fetch_document_header")
    @patch("scanner.review_evidence.verify_document_attachment")
    def test_first_page_required_and_unknown_number_can_be_resolved(self,verify,header):
        verify.return_value=(FILE,"pdf","")
        lead=lead_from_row({**ROW,"title":"Văn bản đính kèm – file.pdf","doc_number":""},REGISTRY)
        header.return_value={"doc_number":"08/2026/TT-BGDĐT","issue_date":date.today().isoformat(),"doc_type":"Thông tư","agency":"Bộ Giáo dục và Đào tạo","header_evidence":True}
        result=verify_review_evidence(lead)
        self.assertEqual(result["doc_number"],"08/2026/TT-BGDĐT")
        self.assertEqual(result["date_source"],"document_first_page")
        self.assertFalse(verify_review_evidence(lead,False)["date"])
        header.return_value={}
        self.assertFalse(verify_review_evidence(lead)["date"])

    def test_draft_archive_stay_pending(self):
        for row in ({**ROW,"title":"Dự thảo Thông tư","doc_number":"","link":"https://cdn.giaoducthoidai.vn/a.docx"},{**ROW,"link":"https://cdn.giaoducthoidai.vn/a.rar"}):
            lead=lead_from_row(row,REGISTRY)
            self.assertTrue(lead["deep_file"])
            self.assertFalse(verify_review_evidence(lead)["date"])

    def test_browser_and_receiver_public_link_policy(self):
        node=shutil.which("node")
        if not node:self.skipTest("Node unavailable")
        script=r"""
const vm=require("vm"),fs=require("fs");
const no=()=>{}, event={addListener:no};
const chrome={storage:{local:{setAccessLevel:no}},runtime:{onInstalled:event,onStartup:event,onMessage:event},alarms:{onAlarm:event},action:{onClicked:event}};
const page="https://giaoducthoidai.vn/chinh-sach-post768950.html";
const nodes=[
 {href:"https://cdn.giaoducthoidai.vn/08-2026-tt-bgddt.pdf",label:"TẠI ĐÂY.",context:"Xem toàn văn Thông tư 08/2026/TT-BGDĐT TẠI ĐÂY."},
 {href:"https://cdn.giaoducthoidai.vn/du-thao.docx",label:"Dự thảo Thông tư"},
 {href:"https://evil.example/fake.pdf",label:"Thông tư 99/2026/TT-BGDĐT"},
 {href:"https://cdn.giaoducthoidai.vn/hidden.pdf?token=secret",label:"Tải về"}
].map(x=>({innerText:x.label,href:x.href,getClientRects:()=>[1],getAttribute:k=>k==="href"?x.href:null,closest:k=>k==="p,li,td"&&x.context?{innerText:x.context,querySelectorAll:()=>[1]}:null}));
const document={title:"Chính sách",body:{innerText:"",querySelectorAll:()=>nodes},querySelector:()=>null,querySelectorAll:()=>[]};
const c=vm.createContext({chrome,URL,location:new URL(page),document,getComputedStyle:()=>({visibility:"visible"})});
vm.runInContext(fs.readFileSync("browser_worker/service.js","utf8"),c);
const result=c.extractPublicLinks(true);
if(result.items.length!==2||result.items[0].number!=="08/2026/TT-BGDĐT"||result.items[0].article_url!==page||result.items[1].number)throw Error("deep extraction "+JSON.stringify(result));
const server=vm.createContext({});
vm.runInContext(fs.readFileSync("apps_script/Code.gs","utf8"),server);
const source="https://giaoducthoidai.vn/chinh-sach/";
if(!server.browserBDeepFile_(source,result.items[0]))throw Error("valid file refused");
if(server.browserBDeepFile_(source,{...result.items[0],link:"https://cdn.nhandan.vn/a.pdf"}))throw Error("wrong host accepted");
if(server.browserBDeepFile_(source,{...result.items[0],article_url:"https://other.gov.vn/article"}))throw Error("wrong article accepted");
"""
        subprocess.run([node,"-e",script],check=True,capture_output=True,text=True)
