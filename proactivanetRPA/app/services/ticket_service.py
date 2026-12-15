from dataclasses import dataclass
import asyncio, os
from playwright.sync_api import sync_playwright
from app.automation.errors import AutomationError
from app.automation.proactivanet import search_and_open_ticket, ensure_session
from app.repositories.fallos import registrar_fallo
from app.utils.logger import log

USER = os.getenv("PROACTIVA_USER")
PASS = os.getenv("PROACTIVA_PASSWORD")
MAX_REINTENTOS = int(os.getenv("BATCH_MAX_REINTENTOS", "1"))


@dataclass
class Resultado:
    ticket: object
    ok: bool = False
    paso: str | None = None
    error: str | None = None
    reintentable: bool = True
    intentos: int = 0

    def to_dict(self) -> dict:
        if self.ok:
            msg = "Ticket procesado correctamente"
            if self.intentos > 1:
                msg += f" (recuperado en intento {self.intentos})"
            return {"code": self.ticket.code, "status": "success", "message": msg}
        return {"code": self.ticket.code, "status": "error",
                "message": f"{self.error} (intentos: {self.intentos})"}


def _ejecutar(page, context, r: Resultado) -> None:
    t = r.ticket
    r.intentos += 1
    try:
        search_and_open_ticket(page, context, t.code, t.tipo, t.categoria, t.subcategoria, t.grupo)
        r.ok, r.paso, r.error = True, None, None
    except AutomationError as e:
        r.ok, r.paso, r.error, r.reintentable = False, e.paso, e.mensaje, e.reintentable
    except Exception as e:
        r.ok, r.paso, r.error, r.reintentable = False, "desconocido", str(e), True


def _recuperar_sesion(context, page):
    try:
        ensure_session(context, page, USER, PASS)
    except Exception as e:
        log("error", "No se pudo recuperar la sesión", error=str(e))


def _notificar_fallos_definitivos(resultados: list[Resultado]):
    for r in resultados:
        if not r.ok:
            t = r.ticket
            registrar_fallo(t.code, t.tipo, t.categoria, t.subcategoria, t.grupo, r.paso, r.error)


def process_tickets_batch(tickets) -> list[dict]:
    resultados = [Resultado(t) for t in tickets]

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            context = browser.new_context(viewport={"width": 1920, "height": 1080})
            page = context.new_page()

            try:
                ensure_session(context, page, USER, PASS)
            except Exception as e:
                for r in resultados:
                    r.paso, r.error, r.intentos = "sesion", f"No se pudo establecer sesión: {e}", 1
                _notificar_fallos_definitivos(resultados)
                return [r.to_dict() for r in resultados]

            # Pasada 1 + rondas de reintento: mismo código, distinta lista
            pendientes = resultados
            for ronda in range(MAX_REINTENTOS + 1):
                if ronda > 0:
                    log("info", f"Ronda de reintento {ronda}/{MAX_REINTENTOS}: {len(pendientes)} ticket(s)")

                for r in pendientes:
                    _ejecutar(page, context, r)
                    if not r.ok:
                        log("error", f"✗ {r.ticket.code} falló en '{r.paso}'", error=r.error)
                        _recuperar_sesion(context, page)

                pendientes = [r for r in pendientes if not r.ok and r.reintentable]
                if not pendientes:
                    break

            # Un solo punto donde se persiste/notifica: solo lo que sigue fallando
            _notificar_fallos_definitivos(resultados)
        finally:
            browser.close()

    return [r.to_dict() for r in resultados]


async def process_tickets_batch_async(tickets) -> list[dict]:
    return await asyncio.to_thread(process_tickets_batch, tickets)