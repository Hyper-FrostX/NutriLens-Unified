"""Wait for the verified boundary stop and complete the existing evaluation queue."""

import argparse
from pathlib import Path
from types import SimpleNamespace
import sys

import psutil

from monitor_nutriai_training import (
    BACKEND, BASELINE, EXPANDED, Monitor, OUTPUT, RESUME, file_hash, read_json, write_json,
)


def export(stop_dir):
    import torch

    sys.path.insert(0, str(BACKEND))
    import classify
    from evaluation_hash_cache import cached_hash_function
    from validate_nutriai_candidates import verify_checkpoint

    stopped = read_json(stop_dir / "stopped.json")
    checkpoint = Path(stopped["checkpoint"])
    verified = verify_checkpoint(checkpoint, "resume")
    if verified["epoch"] != 10 or stopped["sha256"] != verified["sha256"] or file_hash(RESUME) != verified["sha256"]:
        raise ValueError("The trainer did not leave a verified epoch-10 resume checkpoint")
    rng = torch.load(checkpoint.with_suffix(".rng.pt"), map_location="cpu", weights_only=True)
    if rng["epoch"] != 10 or rng["checkpoint_sha256"] != verified["sha256"] or not rng["torch_cuda"]:
        raise ValueError("Missing matching epoch-10 RNG state")
    if EXPANDED.exists() or (OUTPUT / "training_report.json").exists():
        raise FileExistsError("Final expanded checkpoint or training report already exists")
    latest = torch.load(checkpoint, map_location="cpu", weights_only=True)
    history = latest["resume"]["history"]
    best = max(history, key=lambda row: (row["ema_val_macro_f1"], row["ema_val_top1"]))
    best_archive = stop_dir / f"epoch-{best['epoch']}.resume.pt"
    if best_archive.exists():
        source = torch.load(best_archive, map_location="cpu", weights_only=True)
        if source["resume"]["completed_epochs"] != best["epoch"] or source["classes"] != latest["classes"]:
            raise ValueError("Best EMA archive does not agree with the epoch-10 history")
        averaged = source["resume"]["ema_shadow"]
        weights = {name: averaged[name].to(value.dtype) if name in averaged else value
                   for name, value in source["state_dict"].items()}
    else:
        seed = read_json(stop_dir / "armed.json")["seed_epoch"]
        source = torch.load(stop_dir / f"epoch-{seed}.resume.pt", map_location="cpu", weights_only=True)
        saved = source["resume"]
        if saved["best_source"] != "ema" or round(saved["best_macro_f1"], 4) != best["ema_val_macro_f1"]:
            raise ValueError("The best EMA epoch has no matching archived weights")
        weights = saved["best_state"]
    payload = {key: value for key, value in latest.items() if key != "resume"}
    payload.update(state_dict=weights, version=f"expanded-ema-epoch-{best['epoch']}",
                   val_top1=best["ema_val_top1"], selected_ema_epoch=best["epoch"])
    staged = stop_dir / EXPANDED.name
    if staged.exists():
        raise FileExistsError(staged)
    torch.save(payload, staged)
    metrics = classify.evaluate_checkpoint(staged, BACKEND / "data/raw/huggingface_expanded", OUTPUT,
                                          batch_size=8, device="cuda", seed=42, hash_image=cached_hash_function())
    final = verify_checkpoint(staged, "final")
    expected = (12393, 2664, 2662)
    actual = tuple(final["split"][name] for name in ("train_images", "validation_images", "test_images"))
    if actual != expected:
        raise ValueError(f"Evaluation split sizes differ from the training run: {actual}")
    staged.rename(EXPANDED)
    write_json(OUTPUT / "training_report.json", {
        "selected_architecture": payload["architecture"], "checkpoint": str(EXPANDED),
        "epochs_completed": 10, "best_ema_epoch": best["epoch"], "best_validation": best,
        "epoch_history": history, "evaluation": metrics, "resume": verified,
        "configuration": {**payload["training_config"], "classes": payload["classes"]},
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stop-dir", type=Path, required=True)
    parser.add_argument("--wait-for-monitor", type=int, required=True)
    parser.add_argument("--original-sha256", required=True)
    parser.add_argument("--export-only", action="store_true")
    args = parser.parse_args()
    if args.export_only:
        export(args.stop_dir)
        return
    plan = read_json(args.stop_dir / "plan.json")
    for pid in (plan["pid"], args.wait_for_monitor):
        try:
            process = psutil.Process(pid)
            if pid == plan["pid"] and abs(process.create_time() - plan["created"]) > 2:
                raise RuntimeError("The training PID has been reused")
            process.wait()
        except psutil.NoSuchProcess:
            pass
    if not (args.stop_dir / "stopped.json").exists():
        raise RuntimeError("The trainer exited without the verified epoch-10 boundary marker")
    if file_hash(BASELINE) != args.original_sha256:
        raise RuntimeError("The protected original classifier hash changed")
    monitor = Monitor()
    export_args = [sys.executable, __file__, "--stop-dir", str(args.stop_dir),
                   "--wait-for-monitor", str(args.wait_for_monitor),
                   "--original-sha256", args.original_sha256, "--export-only"]
    if not (EXPANDED.exists() and (OUTPUT / "training_report.json").exists()):
        if not monitor.run_stage("epoch10_export_evaluation", export_args):
            monitor.update("epoch10_export_failed")
            raise RuntimeError("Epoch-10 export or evaluation failed")
    monitor.run(SimpleNamespace(classifier_pid=plan["pid"], classifier_created=plan["created"],
                                previous_monitor_pid=None, original_sha256=args.original_sha256))


if __name__ == "__main__":
    main()
