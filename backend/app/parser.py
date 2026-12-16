from threading import Lock
import pymupdf as fitz

# Serialize access to MuPDF in the single-process server.
pdf_lock = Lock()


def read_page(page):
    frame = page.rect
    spans = []
    blocks = page.get_text("dict", flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES)["blocks"]
    for block in blocks:
        for i, line in enumerate(block.get("lines", [])):
            for j, span in enumerate(line["spans"]):
                if not span["text"].strip():
                    continue
                # get_text is crop-relative and unrotated. Match the visible pixmap.
                rect = (fitz.Rect(span["bbox"]) * page.rotation_matrix) & frame
                if rect.is_empty:
                    continue
                box = [rect.x0/frame.width, rect.y0/frame.height,
                       rect.x1/frame.width, rect.y1/frame.height]
                spans.append(dict(block_no=block["number"], line_no=i, span_no=j,
                                  bbox=box, **{k: span[k] for k in ("text", "size", "font", "flags")}))
    return spans

