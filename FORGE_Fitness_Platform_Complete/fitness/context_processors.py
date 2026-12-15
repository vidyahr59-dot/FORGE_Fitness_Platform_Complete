import json


def fx(request):
    """Pops queued UI effects (XP gain, badge, level-up...) so animations.js can play them once."""
    events = request.session.pop("fx", []) if hasattr(request, "session") else []
    safe = json.dumps(events).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    return {"fx_json": safe}
