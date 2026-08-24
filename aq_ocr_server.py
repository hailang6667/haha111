"""
暗区突围收益记录 - OCR截图识别后端
支持：全屏截图识别、上传截图识别、批量识别、截图按日期归档
运行: python aq_ocr_server.py
"""
from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS
from PIL import ImageGrab, Image
import pytesseract
import re
import os
import uuid
from datetime import datetime

app = Flask(__name__)
CORS(app)

# ========== 路径配置 ==========
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SCREENSHOT_DIR = os.path.join(BASE_DIR, "每日收益")  # 截图归档根目录

# ========== Tesseract 路径自动检测 ==========
TESSERACT_PATHS = [
    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
    r"C:\Users\ASUS\AppData\Local\Programs\Tesseract-OCR\tesseract.exe",
]

def find_tesseract():
    for p in TESSERACT_PATHS:
        if os.path.exists(p):
            return p
    from shutil import which
    found = which("tesseract")
    if found:
        return found
    return None

tess_path = find_tesseract()
if tess_path:
    pytesseract.pytesseract.tesseract_cmd = tess_path
    print(f"[OK] 找到 Tesseract: {tess_path}")
else:
    print("[WARN] 未找到 Tesseract-OCR")
# ==============================================

# ========== 截图区域配置 ==========
SCREEN_REGION = None  # None = 全屏，或 (left, top, right, bottom)
# ==================================

ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'bmp', 'gif', 'webp'}


def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def get_today_str():
    return datetime.now().strftime("%Y-%m-%d")


def get_date_dir(date_str=None):
    """获取指定日期的截图目录，不存在则创建"""
    if date_str is None:
        date_str = get_today_str()
    d = os.path.join(SCREENSHOT_DIR, date_str)
    os.makedirs(d, exist_ok=True)
    return d


def ocr_image(img):
    """对PIL Image进行OCR，提取收益数字"""
    try:
        text = pytesseract.image_to_string(
            img,
            config='--psm 6 -c tessedit_char_whitelist=0123456789+-,. '
        )
    except Exception as e:
        return None, f"OCR错误: {e}"

    cleaned = text.replace(",", "").replace(" ", "").replace(".", "")
    match = re.search(r'([+-]?\d{1,12})', cleaned)
    num = None
    if match:
        num = int(match.group(1))
    return num, text


def ocr_file(filepath):
    """对图片文件进行OCR"""
    try:
        img = Image.open(filepath)
        return ocr_image(img)
    except Exception as e:
        return None, f"打开图片失败: {e}"


# ==================== 接口 ====================

@app.route("/health")
def health():
    tess_ok = tess_path is not None and os.path.exists(tess_path)
    return jsonify({
        "status": "ok",
        "tesseract_found": tess_ok,
        "tesseract_path": tess_path,
        "screen_region": SCREEN_REGION,
        "screenshot_dir": SCREENSHOT_DIR
    })


@app.route("/scan_profit")
def scan_profit():
    """全屏截图 + OCR识别"""
    try:
        if SCREEN_REGION:
            img = ImageGrab.grab(bbox=SCREEN_REGION)
        else:
            img = ImageGrab.grab()
        profit, raw_text = ocr_image(img)
        return jsonify({
            "success": True,
            "profit": profit,
            "raw": raw_text
        })
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/upload", methods=["POST"])
def upload_screenshot():
    """
    上传截图，自动保存到 每日收益/日期/ 文件夹，并返回OCR识别结果
    支持多文件上传，字段名 files
    """
    if 'files' not in request.files:
        return jsonify({"success": False, "error": "没有上传文件"}), 400

    files = request.files.getlist('files')
    date_str = request.form.get('date', get_today_str())
    date_dir = get_date_dir(date_str)
    results = []

    for f in files:
        if f.filename == '':
            continue
        if not allowed_file(f.filename):
            results.append({
                "filename": f.filename,
                "success": False,
                "error": "不支持的文件格式"
            })
            continue

        # 生成唯一文件名
        ext = f.filename.rsplit('.', 1)[1].lower()
        unique_name = f"{datetime.now().strftime('%H%M%S')}_{uuid.uuid4().hex[:8]}.{ext}"
        save_path = os.path.join(date_dir, unique_name)
        f.save(save_path)

        # OCR识别
        profit, raw_text = ocr_file(save_path)

        results.append({
            "filename": unique_name,
            "original_name": f.filename,
            "filepath": f"每日收益/{date_str}/{unique_name}",
            "success": True,
            "profit": profit,
            "raw": raw_text,
            "size": os.path.getsize(save_path)
        })

    return jsonify({
        "success": True,
        "date": date_str,
        "count": len(results),
        "results": results
    })


@app.route("/screenshots/<date_str>")
def list_screenshots(date_str):
    """列出指定日期的所有截图及识别结果"""
    date_dir = os.path.join(SCREENSHOT_DIR, date_str)
    if not os.path.exists(date_dir):
        return jsonify({"success": True, "date": date_str, "files": []})

    files = []
    for fname in sorted(os.listdir(date_dir)):
        if allowed_file(fname):
            fpath = os.path.join(date_dir, fname)
            files.append({
                "filename": fname,
                "url": f"/image/{date_str}/{fname}",
                "size": os.path.getsize(fpath),
                "modified": datetime.fromtimestamp(os.path.getmtime(fpath)).strftime("%H:%M:%S")
            })
    return jsonify({"success": True, "date": date_str, "files": files})


@app.route("/image/<date_str>/<filename>")
def serve_image(date_str, filename):
    """提供截图图片访问"""
    date_dir = os.path.join(SCREENSHOT_DIR, date_str)
    return send_from_directory(date_dir, filename)


@app.route("/ocr_image/<date_str>/<filename>")
def ocr_saved_image(date_str, filename):
    """对已保存的截图重新OCR识别"""
    fpath = os.path.join(SCREENSHOT_DIR, date_str, filename)
    if not os.path.exists(fpath):
        return jsonify({"success": False, "error": "文件不存在"}), 404
    profit, raw_text = ocr_file(fpath)
    return jsonify({
        "success": True,
        "filename": filename,
        "profit": profit,
        "raw": raw_text
    })


@app.route("/batch_ocr/<date_str>")
def batch_ocr(date_str):
    """对指定日期的所有截图批量OCR识别"""
    date_dir = os.path.join(SCREENSHOT_DIR, date_str)
    if not os.path.exists(date_dir):
        return jsonify({"success": True, "date": date_str, "results": [], "total": 0})

    results = []
    total_profit = 0
    for fname in sorted(os.listdir(date_dir)):
        if allowed_file(fname):
            fpath = os.path.join(date_dir, fname)
            profit, raw_text = ocr_file(fpath)
            if profit is not None:
                total_profit += profit
            results.append({
                "filename": fname,
                "url": f"/image/{date_str}/{fname}",
                "profit": profit,
                "raw": raw_text
            })

    return jsonify({
        "success": True,
        "date": date_str,
        "count": len(results),
        "total_profit": total_profit,
        "results": results
    })


@app.route("/dates")
def list_dates():
    """列出所有有截图的日期"""
    if not os.path.exists(SCREENSHOT_DIR):
        return jsonify({"success": True, "dates": []})
    dates = sorted([d for d in os.listdir(SCREENSHOT_DIR)
                    if os.path.isdir(os.path.join(SCREENSHOT_DIR, d))], reverse=True)
    return jsonify({"success": True, "dates": dates})


if __name__ == "__main__":
    os.makedirs(SCREENSHOT_DIR, exist_ok=True)
    print("=" * 55)
    print("  暗区突围收益OCR识别服务启动中...")
    print(f"  截图归档目录: {SCREENSHOT_DIR}")
    print("  访问地址: http://127.0.0.1:5000")
    print("  健康检查: http://127.0.0.1:5000/health")
    print("=" * 55)
    app.run(host="127.0.0.1", port=5000, debug=False)
