"""Local, single-instance supervisor for the expanded NutriAI run on Windows."""

import argparse
import csv
import hashlib
import json
import msvcrt
import os
from pathlib import Path
import re
import subprocess
import sys
from datetime import datetime

import psutil


BACKEND = Path(__file__).resolve().parents[1]
OUTPUT = BACKEND / "data/training/indian_food_expanded"
DETECTOR_DATA = BACKEND / "data/training/multidish"
DETECTOR_RUN = DETECTOR_DATA / "food-region-yolov8n"
BASELINE = BACKEND / "models/efficientnet_v1.pt"
EXPANDED = BACKEND / "models/efficientnet_v1_expanded.pt"
RESUME = OUTPUT / "mobilenet_v3_large.resume.pt"
TRAIN_LOG = OUTPUT / "resume.stderr.log"
STATUS = OUTPUT / "monitor-status.json"
EVENTS = OUTPUT / "monitor-events.jsonl"
INTERVAL = 300
ERROR_LINE = re.compile(r"Traceback|CUDA out of memory|RuntimeError:|OSError:|Error:|continuing on CPU", re.I)


def write_json(path, data):
    staging = path.with_suffix(".tmp")
    staging.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    staging.replace(path)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def tail(path, size=8192):
    if not path.exists():
        return ""
    with path.open("rb") as stream:
        stream.seek(max(0, path.stat().st_size - size))
        return stream.read().decode("utf-8", errors="replace")


def file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def resources():
    status = {
        f"{drive}_free_bytes": psutil.disk_usage(f"{drive}:/").free
        for drive in ("C", "D")
    }
    try:
        gpu = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=temperature.gpu,utilization.gpu,memory.used,memory.total",
             "--format=csv,noheader,nounits"], text=True, timeout=15,
            creationflags=subprocess.CREATE_NO_WINDOW,
        ).splitlines()[0]
        status.update(zip(("gpu_c", "gpu_util_pct", "gpu_mib", "gpu_total_mib"),
                          (int(value.strip()) for value in gpu.split(","))))
    except (OSError, subprocess.SubprocessError, ValueError, IndexError) as exc:
        status["gpu_query_error"] = str(exc)
    status["low_storage"] = min(status["C_free_bytes"], status["D_free_bytes"]) < 2 * 1024**3
    return status


class Monitor:
    def __init__(self):
        self.checkpoints = {}
        self.last_progress = {}
        self.environment = os.environ.copy()
        self.environment.update(
            PYTHONUNBUFFERED="1", PYTHONDONTWRITEBYTECODE="1",
            ULTRALYTICS_CONFIG_DIR=str(DETECTOR_DATA),
            OMP_NUM_THREADS="2", MKL_NUM_THREADS="2",
        )
        torch_dlls = Path(sys.prefix) / "Lib/site-packages/torch/lib"
        if torch_dlls.is_dir():
            self.environment["PATH"] = f"{torch_dlls}{os.pathsep}{self.environment.get('PATH', '')}"

    def update(self, phase, **details):
        event = {"time": datetime.now().astimezone().isoformat(timespec="seconds"),
                 "monitor_pid": os.getpid(), "phase": phase, **details}
        with EVENTS.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(event) + "\n")
        write_json(STATUS, event)

    def check_checkpoint(self, path, mode):
        if not path.is_file():
            return {"checkpoint_error": f"Missing {path.name}"}
        stamp = path.stat().st_mtime_ns
        previous = self.checkpoints.get(path)
        if previous and previous[0] == stamp:
            return previous[1]
        try:
            result = subprocess.check_output(
                [sys.executable, str(BACKEND / "tools/validate_nutriai_candidates.py"),
                 "checkpoint", str(path), mode],
                cwd=BACKEND, env=self.environment, text=True, timeout=90,
                stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW,
            )
            checked = json.loads(result.strip().splitlines()[-1])
            if path.stat().st_mtime_ns == stamp:
                self.checkpoints[path] = (stamp, checked)
            return checked
        except (OSError, subprocess.SubprocessError, ValueError, IndexError) as exc:
            return {"checkpoint_error": str(getattr(exc, "output", "") or exc)[-2400:]}

    def sample(self, phase, process=None, log=None):
        detail = resources()
        if process is not None:
            try:
                cpu = process.cpu_times()
                detail.update(pid=process.pid, cpu_seconds=round(cpu.user + cpu.system, 2))
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                detail["pid"] = process.pid
        if phase == "classifier_training":
            detail.update(self.check_checkpoint(RESUME, "resume"))
            modified = RESUME.stat().st_mtime if RESUME.exists() else 0
            detail["seconds_since_checkpoint"] = int(datetime.now().timestamp() - modified)
            detail["slow_epoch"] = detail["seconds_since_checkpoint"] > 25 * 60
        if phase == "detector_training":
            history = DETECTOR_RUN / "results.csv"
            if history.exists():
                with history.open(newline="", encoding="utf-8") as stream:
                    rows = list(csv.DictReader(stream))
                if rows:
                    detail["latest_detector_metrics"] = rows[-1]
        if log:
            detail["recent_errors"] = [line for line in tail(log).splitlines() if ERROR_LINE.search(line)][-8:]
            if log.exists():
                detail["log_age_seconds"] = round(datetime.now().timestamp() - log.stat().st_mtime)
        cpu = detail.get("cpu_seconds")
        prior = self.last_progress.get(phase)
        if cpu is not None:
            marker = (cpu, detail.get("epoch"), detail.get("latest_detector_metrics"))
            detail["no_progress_since_last_sample"] = marker == prior
            self.last_progress[phase] = marker
        self.update(phase, **detail)
        return detail

    def wait(self, process, phase, log):
        while True:
            self.sample(phase, process, log)
            try:
                return process.wait(timeout=INTERVAL)
            except psutil.TimeoutExpired:
                continue

    def run_stage(self, phase, args, *, environment=None):
        log = OUTPUT / f"{phase}.log"
        with log.open("ab") as stream, subprocess.Popen(
            args, cwd=BACKEND, env=environment or self.environment,
            stdout=stream, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW,
        ) as child:
            try:
                self.wait(psutil.Process(child.pid), phase, log)
            except psutil.NoSuchProcess:
                pass
            code = child.wait()
        self.update(f"{phase}_exited", exit_code=code, log=log.name,
                    recent_errors=[line for line in tail(log).splitlines() if ERROR_LINE.search(line)][-8:])
        return code == 0

    def run(self, args):
        if args.previous_monitor_pid:
            try:
                psutil.Process(args.previous_monitor_pid).wait(timeout=120)
            except psutil.NoSuchProcess:
                pass
        self.update("monitor_started", classifier_pid=args.classifier_pid,
                    interval_seconds=INTERVAL)
        try:
            trainer = psutil.Process(args.classifier_pid)
            if abs(trainer.create_time() - args.classifier_created) > 2:
                raise RuntimeError("Classifier PID has been reused")
            exit_code = self.wait(trainer, "classifier_training", TRAIN_LOG)
        except psutil.NoSuchProcess:
            exit_code = None

        checkpoint = self.check_checkpoint(RESUME, "resume")
        report = OUTPUT / "training_report.json"
        final = self.check_checkpoint(EXPANDED, "final")
        if exit_code not in (0, None) or "checkpoint_error" in final or not report.is_file():
            self.update("classifier_stopped_before_verified_evaluation", exit_code=exit_code,
                        resume=checkpoint, final=final, last_training_log=tail(TRAIN_LOG, 3500),
                        **resources())
            return
        trained = read_json(report)
        if ("checkpoint_error" in checkpoint or trained["configuration"]["classes"] != final["classes"]
                or not all((OUTPUT / Path(trained["evaluation"][key]).name).is_file()
                           for key in ("report", "confusion_matrix", "misclassified"))):
            raise RuntimeError("Classifier checkpoint and evaluation artifacts did not agree")
        if file_hash(BASELINE) != args.original_sha256:
            raise RuntimeError("Protected original classifier SHA-256 changed")
        self.update("classifier_verified", resume=checkpoint, final=final, **resources())

        py = [sys.executable]
        validation = py + ["tools/validate_nutriai_candidates.py"]
        retention = OUTPUT / "original_17_comparison.json"
        stages = {}
        stages["retention"] = retention.exists() or self.run_stage("classifier_retention", py + [
            "tools/compare_indian_food.py", "--baseline", str(BASELINE),
            "--baseline-data", "data/raw/huggingface", "--expanded", str(EXPANDED),
            "--expanded-data", "data/raw/huggingface_expanded",
            "--output", str(retention), "--device", "cuda",
        ])
        best = DETECTOR_RUN / "weights/best.pt"
        detector_evaluation = DETECTOR_DATA / "food_region_evaluation.json"
        detector_comparison = DETECTOR_DATA / "food_region_comparison.json"
        if not DETECTOR_RUN.exists() and not resources()["low_storage"]:
            stages["detector_training"] = self.run_stage("detector_training", validation + ["detector-train"])
        else:
            stages["detector_training"] = best.exists() and detector_evaluation.exists()
        if stages["detector_training"]:
            stages["detector_metrics"] = detector_evaluation.exists() or self.run_stage(
                "detector_test_metrics", validation + ["detector-evaluate"])
            stages["detector_comparison"] = detector_comparison.exists() or self.run_stage(
                "detector_comparison", py + [
                    "tools/compare_multidish_detector.py", "--data", str(DETECTOR_DATA),
                    "--baseline", "yolov8n.pt", "--candidate", str(best),
                    "--output", str(detector_comparison),
                ])
        stages["backend_tests"] = self.run_stage(
            "backend_regression", py + ["-m", "unittest", "discover", "-s", "tests", "-q"])
        stages["frontend_checks"] = self.run_stage("frontend_checks", validation + ["frontend"])
        for device in ("cpu", "cuda"):
            command = validation + ["api", device, str(EXPANDED)]
            if stages.get("detector_comparison"):
                command.append(str(best))
            stages[f"api_{device}"] = self.run_stage(f"candidate_api_{device}", command)
        stages["protected_original"] = file_hash(BASELINE) == args.original_sha256
        write_json(OUTPUT / "implementation-status.json", {
            "classifier": trained, "stages": stages,
            "promotion": "Existing defaults retained pending review of measured candidate results.",
            "resources": resources(),
        })
        self.update("evaluation_finished" if all(stages.values()) else "evaluation_incomplete",
                    stages=stages, report="implementation-status.json", **resources())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--classifier-pid", type=int, required=True)
    parser.add_argument("--classifier-created", type=float, required=True)
    parser.add_argument("--previous-monitor-pid", type=int)
    parser.add_argument("--original-sha256", required=True)
    args = parser.parse_args()
    with (OUTPUT / "monitor.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise SystemExit("A NutriAI monitor already has the lock.")
        monitor = Monitor()
        try:
            monitor.run(args)
        except Exception as exc:
            monitor.update("monitor_error", error=str(exc))
            raise


if __name__ == "__main__":
    main()
