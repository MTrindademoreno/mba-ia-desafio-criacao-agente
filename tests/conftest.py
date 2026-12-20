import pytest

from aurora.db import iniciar_banco


@pytest.fixture
def banco(tmp_path):
    caminho = tmp_path / "aurora.db"
    iniciar_banco(caminho)
    return caminho
