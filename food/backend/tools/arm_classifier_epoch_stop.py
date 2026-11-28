"""One-shot CPython callback for an already-running NutriAI classifier."""

import hashlib
import io
import json
import os
from pathlib import Path
import sys
import zipfile


def archive_checkpoint(source, output, epoch):
    import torch

    content = source.read_bytes()
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        if archive.testzip() is not None:
            raise ValueError("Resume checkpoint failed the ZIP integrity check")
    payload = torch.load(io.BytesIO(content), map_location="cpu", weights_only=True)
    state = payload["resume"]
    if (state["completed_epochs"] != epoch or not state["selection_updated"]
            or [row["epoch"] for row in state["history"]] != list(range(1, epoch + 1))
            or not all(state[key] for key in ("best_state", "ema_shadow", "scheduler", "optimizer"))):
        raise ValueError("The expected complete resumable checkpoint was not present")
    destination = output / f"epoch-{epoch}.resume.pt"
    digest = hashlib.sha256(content).hexdigest()
    if not destination.exists():
        with destination.open("xb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
    if hashlib.sha256(destination.read_bytes()).hexdigest() != digest:
        raise ValueError("Archived resume checkpoint did not match the original")
    return destination, digest, state


def arm(config, output, train_code):
    target_epoch = config["epoch"]
    source = Path(config["resume"]).resolve()
    monitoring = sys.monitoring
    path_replace = Path.replace.__code__
    tool_id = next(tool for tool in (3, 4) if monitoring.get_tool(tool) is None)

    def record(name, details):
        with (output / name).open("x", encoding="utf-8") as stream:
            json.dump(details, stream, indent=2)

    def stop_after_replace(code, offset, result):
        frame = sys._getframe(1).f_back
        if frame is None or frame.f_code is not train_code or result.resolve() != source:
            return
        local = frame.f_locals
        epoch = local.get("epoch")
        if epoch is None or epoch > target_epoch:
            return
        try:
            destination, digest, state = archive_checkpoint(source, output, epoch)
            if epoch == target_epoch:
                import numpy as np
                import random
                import torch

                numpy_state = np.random.get_state()
                with destination.with_suffix(".rng.pt").open("xb") as stream:
                    torch.save({
                        "epoch": epoch, "checkpoint_sha256": digest,
                        "python": random.getstate(),
                        "numpy": (numpy_state[0], numpy_state[1].tolist(), *numpy_state[2:]),
                        "torch_cpu": torch.get_rng_state(),
                        "torch_cuda": torch.cuda.get_rng_state_all() if local["dev"].type == "cuda" else [],
                    }, stream)
                    stream.flush()
                    os.fsync(stream.fileno())
                record("stopped.json", {
                    "pid": os.getpid(), "epoch": epoch, "checkpoint": str(destination),
                    "sha256": digest, "history": state["history"],
                })
        except Exception as exc:
            frame.f_globals["log"].exception("Could not verify epoch %s checkpoint for boundary stop", epoch)
            record(f"epoch-{epoch}-error.json", {"epoch": epoch, "error": str(exc)})
            return
        frame.f_globals["log"].info("Verified archived checkpoint for epoch %d: %s", epoch, destination)
        if epoch == target_epoch:
            monitoring.set_local_events(tool_id, path_replace, 0)
            monitoring.register_callback(tool_id, monitoring.events.PY_RETURN, None)
            monitoring.free_tool_id(tool_id)
            frame.f_globals["log"].info("Stopped at the completed epoch %d checkpoint boundary", epoch)
            raise SystemExit(0)

    # Keep the best EMA already reached before the callback begins archiving later epochs.
    import torch

    current = torch.load(source, map_location="cpu", weights_only=True)["resume"]
    if current["completed_epochs"] >= target_epoch or current["best_source"] != "ema":
        raise ValueError("The starting snapshot is not an eligible pre-stop EMA checkpoint")
    archive_checkpoint(source, output, current["completed_epochs"])
    monitoring.use_tool_id(tool_id, "NutriAI epoch boundary")
    monitoring.register_callback(tool_id, monitoring.events.PY_RETURN, stop_after_replace)
    monitoring.set_local_events(tool_id, path_replace, monitoring.events.PY_RETURN)
    record("armed.json", {"pid": os.getpid(), "epoch": target_epoch,
                          "seed_epoch": current["completed_epochs"]})


def attach(plan_path):
    config = json.loads(plan_path.read_text(encoding="utf-8"))
    if os.getpid() != config["pid"]:
        raise ValueError("The stop request does not match this process")
    output = plan_path.parent
    train_code = sys.modules["classify"].train.__code__
    frame = sys._getframe()
    while frame is not None and frame.f_code is not train_code:
        frame = frame.f_back
    if frame is None or Path(train_code.co_filename).resolve() != Path(config["trainer"]).resolve():
        raise ValueError("The target is outside the expected active classifier training frame")
    if frame.f_locals.get("epoch", config["epoch"]) > config["epoch"]:
        raise ValueError("The requested stop epoch has already passed")
    arm(config, output, train_code)
