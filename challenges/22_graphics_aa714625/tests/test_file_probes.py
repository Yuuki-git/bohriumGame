"""Synthetic byte-level probes for TIFF/PDF/EPS; no external source script is run."""
import sys, tempfile, unittest
sys.dont_write_bytecode = True
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from file_probe import inspect
from artwork_common import sha256

class ProbeTests(unittest.TestCase):
    def test_tiff_pdf_eps_signatures_and_metadata(self):
        from PIL import Image
        with tempfile.TemporaryDirectory(prefix="s06-probes-") as td:
            root=Path(td)
            tiff=root/"synthetic.tif"
            Image.new("RGB",(4,3),(20,30,40)).save(tiff,format="TIFF",dpi=(300,300),compression="tiff_lzw")
            pdf=root/"synthetic.pdf"
            pdf.write_bytes(b"%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\n%%EOF\n")
            eps=root/"synthetic.eps"
            eps.write_bytes(b"%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 100 50\n%%EndComments\nshowpage\n%%EOF\n")
            hashes={p.name:sha256(p) for p in (tiff,pdf,eps)}
            a,b,c=(inspect(p) for p in (tiff,pdf,eps))
            self.assertEqual((a["format"],a["tags"]["width"],a["tags"]["height"]),("TIFF",4,3))
            self.assertEqual(b["format"],"PDF"); self.assertTrue(b["eof_marker"])
            self.assertEqual(c["format"],"EPS"); self.assertEqual(c["bounding_box_points"],[0.0,0.0,100.0,50.0])
            self.assertEqual(hashes,{p.name:sha256(p) for p in (tiff,pdf,eps)})

if __name__=="__main__": unittest.main(verbosity=2)
