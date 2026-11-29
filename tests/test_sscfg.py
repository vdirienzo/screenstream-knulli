"""Tests de la configuracion de ScreenStream (config.json)."""

import json

import sscfg


def test_config_corrupta_cae_a_los_defaults(tmp_path):
    p = tmp_path / "config.json"
    p.write_text("{ esto no es json")
    cfg, avisos = sscfg.load_config(str(p))
    assert cfg == sscfg.DEFAULT_CONFIG
    assert avisos and "json" in avisos[0].lower()


def test_config_inexistente_no_es_error(tmp_path):
    cfg, avisos = sscfg.load_config(str(tmp_path / "no-existe.json"))
    assert cfg == sscfg.DEFAULT_CONFIG
    assert avisos == []


def test_valida_rangos():
    cfg, errs = sscfg.validate({"mode": "nope", "port": 99999, "fps": 0, "gop": 500})
    assert cfg["mode"] == "udp"
    assert cfg["port"] == 8008 and cfg["fps"] == 30 and cfg["gop"] == 6
    assert len(errs) == 4


def test_valida_acepta_un_target_vacio():
    cfg, errs = sscfg.validate({"target": ""})
    assert cfg["target"] == ""
    assert errs == []


def test_valida_acepta_multicast():
    cfg, errs = sscfg.validate({"target": "239.255.42.99"})
    assert cfg["target"] == "239.255.42.99"
    assert errs == []


def test_valida_rechaza_un_target_invalido():
    cfg, errs = sscfg.validate({"target": "no-es-una-ip"})
    assert cfg["target"] == ""
    assert len(errs) == 1


def test_guardado_atomico(tmp_path):
    p = tmp_path / "config.json"
    sscfg.save_config(str(p), dict(sscfg.DEFAULT_CONFIG, gop=12))
    assert sscfg.load_config(str(p))[0]["gop"] == 12
    assert not (tmp_path / "config.json.tmp").exists()


def test_guardado_y_relectura_conservan_todos_los_campos(tmp_path):
    p = tmp_path / "config.json"
    cfg = dict(sscfg.DEFAULT_CONFIG, mode="http", port=9000, fps=24, preset="superfast",
               target="192.168.1.5", swap_ab=True)
    sscfg.save_config(str(p), cfg)
    leida, avisos = sscfg.load_config(str(p))
    assert avisos == []
    assert leida == cfg


def test_el_json_guardado_es_legible():
    import tempfile, os
    d = tempfile.mkdtemp()
    p = os.path.join(d, "config.json")
    sscfg.save_config(p, dict(sscfg.DEFAULT_CONFIG))
    with open(p) as fh:
        assert json.load(fh)["mode"] == "udp"


# --- idioma del panel --------------------------------------------------------


def test_el_idioma_por_defecto_es_automatico():
    clean, errors = sscfg.validate({})
    assert clean["language"] == "auto"
    assert errors == []


def test_acepta_los_cuatro_idiomas():
    for lang in ("auto", "en", "es-419", "pt-BR", "fr"):
        clean, errors = sscfg.validate({"language": lang})
        assert clean["language"] == lang
        assert errors == []


def test_rechaza_un_idioma_desconocido():
    clean, errors = sscfg.validate({"language": "klingon"})
    assert clean["language"] == "auto"
    assert errors


def test_acepta_el_modo_rtp():
    clean, errors = sscfg.validate({"mode": "rtp"})
    assert clean["mode"] == "rtp" and errors == []


def test_por_defecto_no_se_toca_el_ahorro_de_energia_del_wifi():
    # measured (bench, 2026-11-29): with ~2.6 Mbps the latency is the same with
    # power save on or off (0.374 vs 0.376 s): it isn't worth the battery
    clean, errors = sscfg.validate({})
    assert clean["wifi_powersave_off"] is False


def test_wifi_powersave_off_tiene_que_ser_booleano():
    clean, errors = sscfg.validate({"wifi_powersave_off": "si"})
    assert clean["wifi_powersave_off"] is False and errors


def test_la_prioridad_del_encoder_va_de_menos_20_a_19():
    for bueno in (-20, -5, 0, 19):
        clean, errors = sscfg.validate({"encoder_nice": bueno})
        assert clean["encoder_nice"] == bueno and errors == []
    for malo in (-21, 20, "5", True, 1.5):
        clean, errors = sscfg.validate({"encoder_nice": malo})
        assert clean["encoder_nice"] == sscfg.DEFAULT_CONFIG["encoder_nice"] and errors, malo


def test_por_defecto_el_encoder_no_le_quita_cpu_al_juego():
    # measured under load: nice -10 saves ~43 ms, but it takes CPU from the game
    assert sscfg.DEFAULT_CONFIG["encoder_nice"] == 0
