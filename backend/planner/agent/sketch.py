"""Plot sketch reader: photo or PDF of a site sketch -> plot dimensions.

Order of attempts (all free):
1. PDF with a text layer -> pdfplumber text -> rule parser
2. Image -> local vision model through Ollama (e.g. qwen2.5vl)
3. Image -> Tesseract OCR (if installed) -> rule parser
"""
from __future__ import annotations

import io
from typing import Optional

from pydantic import BaseModel

from planner.agent.llm import VISION_MODEL, chat_json
from planner.agent.requirements import rule_parse


class SketchFields(BaseModel):
    width_ft: Optional[float] = None
    depth_ft: Optional[float] = None
    facing: Optional[str] = None
    road_width_m: Optional[float] = None


def _from_text(text: str) -> dict:
    f = rule_parse(text)
    return {"width_mm": f.width_mm, "depth_mm": f.depth_mm, "facing": f.facing, "road_width_mm": f.road_width_mm,
            "corner": f.corner}


def read_sketch(data: bytes, filename: str = "") -> dict:
    name = filename.lower()
    if name.endswith(".pdf") or data[:4] == b"%PDF":
        try:
            import pdfplumber
            with pdfplumber.open(io.BytesIO(data)) as pdf:
                text = "\n".join((p.extract_text() or "") for p in pdf.pages[:3])
            res = _from_text(text)
            if res["width_mm"]:
                return {**res, "source": "pdf-text", "raw_text": text[:2000]}
        except Exception as e:  # noqa: BLE001
            return {"error": f"Could not read PDF: {e}", "source": "pdf-text"}
        return {"error": "No plot dimensions found in the PDF text", "source": "pdf-text"}

    out = chat_json(
        "You read hand-drawn or printed plot/site sketches. Return the plot width and depth in feet "
        "(width = the side along the road), the facing direction (road side: N/E/S/W) and road width in metres if written.",
        "Read the plot dimensions from this sketch.",
        SketchFields.model_json_schema(), model=VISION_MODEL, images=[data], timeout=180,
    )
    if out:
        try:
            s = SketchFields.model_validate(out)
            if s.width_ft and s.depth_ft:
                return {"width_mm": int(s.width_ft * 304.8), "depth_mm": int(s.depth_ft * 304.8),
                        "facing": (s.facing or "")[:1].upper() or None,
                        "road_width_mm": int(s.road_width_m * 1000) if s.road_width_m else None, "source": "vision-llm"}
        except Exception:
            pass
    try:
        import pytesseract
        from PIL import Image
        text = pytesseract.image_to_string(Image.open(io.BytesIO(data)))
        res = _from_text(text)
        if res["width_mm"]:
            return {**res, "source": "ocr", "raw_text": text[:2000]}
        return {"error": "OCR found no dimensions like '30 x 40'", "source": "ocr", "raw_text": text[:500]}
    except ImportError:
        pass
    except Exception as e:  # noqa: BLE001
        return {"error": f"OCR failed: {e}", "source": "ocr"}
    return {"error": "Could not read the sketch. Start Ollama with a vision model (ollama pull qwen2.5vl:7b) "
                     "or install Tesseract, or type the dimensions.", "source": "none"}
