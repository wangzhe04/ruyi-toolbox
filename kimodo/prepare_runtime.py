"""Two small build-time fixes specific to nv-tlabs/kimodo e1c219c."""
from pathlib import Path


def patch(path, edits):
    code = path.read_text("utf8")
    if "Ruyi Windows build" in code:
        return
    for before, after in edits:
        if code.count(before) != 1:
            raise RuntimeError(f"Unexpected upstream code: {path} {before}")
        code = code.replace(before, after)
    path.write_text("# Modified for Ruyi Windows build. See prepare_runtime.py.\n" + code, encoding="utf8")


if __name__ == "__main__":
    root = Path("runtime/Lib/site-packages/kimodo/model")
    # Transformers 5 also tries to attach the first adapter implicitly. Load the base once,
    # then let upstream PEFT attach/merge MNTP and attach the supervised adapter in order.
    patch(root / "llm2vec/llm2vec.py", [
        ("model = model_class.from_pretrained(base_model_name_or_path, **kwargs)",
         'model = model_class.from_pretrained("meta-llama/Meta-Llama-3-8B-Instruct", **kwargs)'),
        ('if hasattr(model, "peft_config"):', 'if base_model_name_or_path == "McGill-NLP/LLM2Vec-Meta-Llama-3-8B-Instruct-mntp":')
    ])
    # Forward progress/cancellation into each segment's denoising loop.
    patch(root / "kimodo_model.py", [
        ("                cfg_type=cfg_type,\n            )\n\n            motion = self.motion_rep.unnormalize",
         "                cfg_type=cfg_type,\n                progress_bar=progress_bar,\n            )\n\n            motion = self.motion_rep.unnormalize")
    ])
