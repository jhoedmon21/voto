"""Smoke test del ETL: parser heurístico + integración de config/parsers."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import DIR_MUESTRAS, log
from parsers import MapeoPendiente, mapear_acta

# Respuesta sintética con el estilo camelCase típico de las SPAs ONPE
crudo_distrital = {
    "data": {
        "numeroMesa": "005174",
        "estadoActa": "CONTABILIZADA",
        "electoresHabiles": 250,
        "totalVotantes": 200,
        "votosBlancos": 5,
        "votosNulos": 3,
        "votosImpugnados": 2,
        "urlActa": "https://resultadoelectoral.onpe.gob.pe/storage/actas/040101_005174.pdf",
        "organizaciones": [
            {"organizacionPolitica": "AREQUIPA, TRADICION Y FUTURO", "totalVotos": 85, "posicion": 1},
            {"organizacionPolitica": "ALIANZA PARA EL PROGRESO", "totalVotos": 45, "posicion": 2},
            {"organizacionPolitica": "SOMOS PERU", "totalVotos": 35, "posicion": 3},
            {"organizacionPolitica": "FRENTE POPULAR AGRICOLA FIA DEL PERU", "totalVotos": 20, "posicion": 4},
            {"organizacionPolitica": "AHORA NACION - AN", "totalVotos": 5, "posicion": 5},
        ],
    }
}

# Variante snake_case plana
crudo_provincial = {
    "mesa": "005174",
    "estado": "ACTA OBSERVADA",
    "electores": 250,
    "total_votantes": 198,
    "blancos": 4, "nulos": 2, "impugnados": 1,
    "resultados": [
        {"org_politica": "MOVIMIENTO REGIONAL AREQUIPA AVANCEMOS", "votos": 90},
        {"partido": "YO AREQUIPA", "cantidad_votos": 60},
    ],
}

# 1) camelCase anidado
a1 = mapear_acta(crudo_distrital, numero_mesa="005174", ubigeo="040101", nivel="distrital")
assert a1["estado_onpe"] == "CONTABILIZADA", a1
assert a1["electores_habiles"] == 250
assert a1["total_votantes"] == 200
assert a1["acta_pdf_url"].endswith(".pdf")
assert len(a1["votos"]) == 5
assert a1["votos"][0] == {"organizacion": "AREQUIPA, TRADICION Y FUTURO", "votos": 85, "columna": 1}
suma = sum(v["votos"] for v in a1["votos"]) + a1["blancos"] + a1["nulos"] + a1["impugnados"]
assert suma == 200, f"cuadre falla: {suma}"
log("OK camelCase anidado -> " + json.dumps(a1["votos"][:2], ensure_ascii=False))

# 2) snake_case plana con estado observado
a2 = mapear_acta(crudo_provincial, numero_mesa="005174", ubigeo="040101", nivel="provincial")
assert a2["estado_onpe"] == "OBSERVADA", a2
assert a2["votos"][1]["organizacion"] == "YO AREQUIPA"
log("OK snake_case plano -> estado=" + a2["estado_onpe"])

# 3) respuesta sin lista de votos -> MapeoPendiente + muestra volcada
try:
    mapear_acta({"error": "mesa no encontrada"}, numero_mesa="999999", ubigeo="040101", nivel="distrital")
    raise AssertionError("debía fallar")
except MapeoPendiente as e:
    assert list(DIR_MUESTRAS.glob("error_distrital_*.json")), "muestra no volcada"
    log(f"OK fail-fast con muestra: {e}")

print("\nSMOKE TEST COMPLETO: 3/3 OK")
