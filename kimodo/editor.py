"""Expose finished Ruyi samples alongside the official Kimodo timeline examples."""
from pathlib import Path
import webbrowser

from plugin import HOME, DEFAULT, read


def launch():
    from kimodo.demo import app
    from kimodo.model.registry import resolve_model_name
    from kimodo.viz import viser_utils

    original = viser_utils.load_example_cases

    def examples(folder):
        cases = original(folder)
        if Path(folder).name == resolve_model_name(DEFAULT, "Kimodo"):
            cases.update(original(Path(folder).parent / "kimodo-soma-rp"))
        for meta in (HOME / "jobs").glob("*/*/meta.json"):
            try:
                status = read(meta.parents[1] / "status.json")
                model = resolve_model_name(read(meta)["model"], "Kimodo")
                if status["state"] == "done" and model == Path(folder).name:
                    cases["Ruyi " + meta.parents[1].name[:10] + " / " + meta.parent.name] = str(meta.parent)
            except (OSError, KeyError, ValueError):
                continue
        return cases

    class Character(app.Character):
        def __init__(self, name, server, skeleton, **kwargs):
            self.bones_only = (kwargs.get("mesh_mode") == "smplx_skin" and
                               not (Path(skeleton.folder) / "SMPLX_NEUTRAL.npz").is_file())
            if self.bones_only:
                kwargs.update(create_skinned_mesh=False, visible_skeleton=True)
            super().__init__(name, server, skeleton, **kwargs)

        def set_skeleton_visibility(self, visible):
            super().set_skeleton_visibility(visible or self.bones_only)

    app.Character = Character
    viser_utils.load_example_cases = examples
    demo = app.Demo(default_model_name=resolve_model_name(DEFAULT, "Kimodo"))
    url = "http://127.0.0.1:7860/"
    print(url, flush=True)
    import os
    if not os.getenv("RUYI_KIMODO_NO_BROWSER"):
        webbrowser.open(url)
    demo.run()
