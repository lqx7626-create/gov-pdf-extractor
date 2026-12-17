"""Isolated OCR worker. Read one local folder of rendered pages, emit JSON lines."""
import json
import os
import sys
from pathlib import Path

models,job = map(Path,sys.argv[1:])
os.environ.update(HOME=str(job), USERPROFILE=str(job),TEMP=str(job),TMP=str(job),
    PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK="True",PADDLE_PDX_CACHE_HOME=str(job),
    OMP_NUM_THREADS="4",HF_HUB_OFFLINE="1",GLOG_minloglevel="2")
import cv2
import numpy as np
from paddleocr import PaddleOCR

engine=PaddleOCR(text_detection_model_name="PP-OCRv5_mobile_det",
    text_recognition_model_name="PP-OCRv5_mobile_rec",
    text_detection_model_dir=str(models/"PP-OCRv5_mobile_det"),
    text_recognition_model_dir=str(models/"PP-OCRv5_mobile_rec"),
    use_doc_orientation_classify=False,use_doc_unwarping=False,
    use_textline_orientation=False,enable_mkldnn=False,device="cpu",cpu_threads=4)
for path in sorted(job.glob("*.png")):
    img=cv2.imdecode(np.fromfile(path,dtype=np.uint8),cv2.IMREAD_COLOR)
    result=next(iter(engine.predict(input=img)))
    rows=[]
    for text,score,poly in zip(result["rec_texts"],result["rec_scores"],result["rec_polys"],strict=True):
        points=np.asarray(poly).reshape(-1,2)
        box=np.concatenate([points.min(0),points.max(0)]) / np.tile(img.shape[1::-1],2)
        rows.append([text,float(score),box.clip(0,1).tolist()])
    path.with_suffix(".json").write_text(json.dumps(rows,ensure_ascii=False,allow_nan=False),encoding="utf8")
