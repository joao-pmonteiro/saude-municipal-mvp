"""Torna o pacote do ETL (pasta etl/) importável pela API, no repositório ou no contêiner."""
import os
import sys
from pathlib import Path

for candidato in (os.environ.get("ETL_PATH"), Path(__file__).resolve().parents[2] / "etl", Path("/srv/etl")):
    if candidato and Path(candidato, "saude_etl").is_dir():
        sys.path.insert(0, str(candidato))
        break

from saude_etl import senhas  # noqa: E402,F401
