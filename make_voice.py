"""Rewrites the Supertonic voice so Windows can read it straight from disk instead of holding 400 MB of it in memory.
The sound is identical. Jarvis uses the voice folder this makes, and the original files if it is missing.
Run it again after updating onnxruntime or moving to another PC:  python make_voice.py"""
import shutil
from pathlib import Path

import onnxruntime as ort

source, target = Path.home() / ".cache" / "supertonic3", Path(__file__).resolve().parent / "voice"
shutil.copytree(source / "voice_styles", target / "voice_styles", dirs_exist_ok=True)
(target / "onnx").mkdir(exist_ok=True)
for f in [source / "config.json", *(source / "onnx").glob("*.json")]:
    shutil.copy(f, target / f.relative_to(source))
for f in (source / "onnx").glob("*.onnx"):
    (target / "onnx" / f"{f.stem}.bin").unlink(missing_ok=True)
    options = ort.SessionOptions()
    options.log_severity_level = 3
    options.intra_op_num_threads = 4
    options.optimized_model_filepath = str(target / "onnx" / f.name)
    for key, value in (("optimized_model_external_initializers_file_name", f"{f.stem}.bin"),
                       ("optimized_model_external_initializers_min_size_in_bytes", "1024"),
                       ("save_external_prepacked_constant_initializers", "1")):
        options.add_session_config_entry("session." + key, value)
    ort.InferenceSession(str(f), options, providers=["CPUExecutionProvider"])
print("Voice folder ready.")
