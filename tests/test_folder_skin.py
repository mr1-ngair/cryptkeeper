from pathlib import Path

from PIL import Image

import folder_skin


def test_each_importance_has_a_valid_local_ico():
    for importance in ("LOW", "MEDIUM", "HIGH", "CRITICAL"):
        icon = folder_skin.icon_path_for(importance)
        assert icon.is_file()
        with Image.open(icon) as image:
            assert image.format == "ICO"
            assert image.size == (256, 256)
