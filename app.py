"""
app.py
------
Panel web don gian (Flask) de:
  - Liet ke cac file .txt domain da duoc dat trong thu muc DOMAINS_DIR
  - Cho phep chon file + chon cac CDN can do trong menu
  - Chay quet nen (background thread), bao tien do qua endpoint /api/scan/<job_id>/status
  - Luu ket qua JSON + CSV vao RESULTS_DIR

Chay thu: python3 app.py
Mac dinh lang nghe tren 0.0.0.0:8088 (xem PORT ben duoi hoac bien moi truong CDN_PANEL_PORT)
"""

import os
import json
import csv
import uuid
import threading
import time
from datetime import datetime

from flask import Flask, request, jsonify, render_template, send_from_directory, abort

from cdn_detector import CDN_SIGNATURES, scan_domain_list

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DOMAINS_DIR = os.path.join(BASE_DIR, "domains")
RESULTS_DIR = os.path.join(BASE_DIR, "results")
os.makedirs(DOMAINS_DIR, exist_ok=True)
os.makedirs(RESULTS_DIR, exist_ok=True)

PORT = int(os.environ.get("CDN_PANEL_PORT", "8088"))

app = Flask(__name__)

# job_id -> {status, progress, total, results, filename, started_at, finished_at}
JOBS = {}
JOBS_LOCK = threading.Lock()


def _safe_join_domains(filename: str) -> str:
    """Chan path traversal, chi cho phep file .txt nam thang trong DOMAINS_DIR."""
    filename = os.path.basename(filename)
    if not filename.lower().endswith(".txt"):
        raise ValueError("File phai co duoi .txt")
    full_path = os.path.join(DOMAINS_DIR, filename)
    if not os.path.abspath(full_path).startswith(os.path.abspath(DOMAINS_DIR)):
        raise ValueError("Duong dan khong hop le")
    return full_path


def _read_domain_file(path: str) -> list:
    domains = []
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            domains.append(line)
    return domains


def _run_scan_job(job_id: str, domains: list, selected_cdns: list, source_filename: str):
    def progress_cb(idx, total, _res):
        with JOBS_LOCK:
            JOBS[job_id]["progress"] = idx
            JOBS[job_id]["total"] = total

    results = scan_domain_list(domains, selected_cdns, progress_cb=progress_cb)
    result_dicts = [r.to_dict() for r in results]

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    base_name = os.path.splitext(source_filename)[0]
    json_name = f"{base_name}_{timestamp}.json"
    csv_name = f"{base_name}_{timestamp}.csv"

    json_path = os.path.join(RESULTS_DIR, json_name)
    csv_path = os.path.join(RESULTS_DIR, csv_name)

    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(result_dicts, f, ensure_ascii=False, indent=2)

    with open(csv_path, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["domain", "resolved", "cdn_matches", "cname_chain", "error"])
        for r in result_dicts:
            writer.writerow([
                r["domain"],
                r["resolved"],
                ";".join(r["match_labels"]),
                " -> ".join(r["cname_chain"]),
                r["error"],
            ])

    with JOBS_LOCK:
        JOBS[job_id]["status"] = "done"
        JOBS[job_id]["results"] = result_dicts
        JOBS[job_id]["json_file"] = json_name
        JOBS[job_id]["csv_file"] = csv_name
        JOBS[job_id]["finished_at"] = time.time()


@app.route("/")
def index():
    return render_template("index.html", cdn_list=CDN_SIGNATURES)


@app.route("/api/domain-files")
def api_domain_files():
    files = sorted(
        f for f in os.listdir(DOMAINS_DIR)
        if f.lower().endswith(".txt")
    )
    return jsonify({"files": files})


@app.route("/api/cdn-list")
def api_cdn_list():
    return jsonify({
        "cdns": [{"key": k, "label": v["label"]} for k, v in CDN_SIGNATURES.items()]
    })


@app.route("/api/scan", methods=["POST"])
def api_start_scan():
    data = request.get_json(force=True, silent=True) or {}
    filename = data.get("filename", "").strip()
    selected_cdns = data.get("cdns") or []

    if not filename:
        return jsonify({"error": "Thieu ten file .txt"}), 400

    try:
        path = _safe_join_domains(filename)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400

    if not os.path.isfile(path):
        return jsonify({"error": f"Khong tim thay file '{filename}' trong thu muc domains/"}), 404

    domains = _read_domain_file(path)
    if not domains:
        return jsonify({"error": "File khong co domain hop le"}), 400

    job_id = str(uuid.uuid4())
    with JOBS_LOCK:
        JOBS[job_id] = {
            "status": "running",
            "progress": 0,
            "total": len(domains),
            "results": None,
            "filename": filename,
            "started_at": time.time(),
            "finished_at": None,
            "json_file": None,
            "csv_file": None,
        }

    thread = threading.Thread(
        target=_run_scan_job,
        args=(job_id, domains, selected_cdns, filename),
        daemon=True,
    )
    thread.start()

    return jsonify({"job_id": job_id, "total": len(domains)})


@app.route("/api/scan/<job_id>/status")
def api_scan_status(job_id):
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if not job:
            return jsonify({"error": "job khong ton tai"}), 404
        return jsonify({
            "status": job["status"],
            "progress": job["progress"],
            "total": job["total"],
            "results": job["results"] if job["status"] == "done" else None,
            "json_file": job["json_file"],
            "csv_file": job["csv_file"],
        })


@app.route("/api/results")
def api_list_results():
    files = sorted(
        f for f in os.listdir(RESULTS_DIR)
        if f.lower().endswith((".json", ".csv"))
    )
    return jsonify({"files": files})


@app.route("/api/results/<path:filename>")
def api_download_result(filename):
    filename = os.path.basename(filename)
    full_path = os.path.join(RESULTS_DIR, filename)
    if not os.path.isfile(full_path):
        abort(404)
    return send_from_directory(RESULTS_DIR, filename, as_attachment=True)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=PORT, debug=False)
