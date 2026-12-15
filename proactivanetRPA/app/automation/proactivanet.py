from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError
from app.utils.logger import log
from app.utils.screenshots import take_screenshot
from dotenv import load_dotenv
import os
import re
from datetime import datetime
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import Playwright, expect
from contextlib import contextmanager
from app.automation.errors import AutomationError

from sqlalchemy import create_engine, text

load_dotenv()

BASE_URL = "https://servicedesk.gconsultores.com.mx/proactivanet/servicedesk/default.paw"
LOGIN_URL = "https://servicedesk.gconsultores.com.mx/proactivanet/library/loginform/default.paw"
STATE_FILE = "state.json"
USER = os.getenv("PROACTIVA_USER")
PASS = os.getenv("PROACTIVA_PASSWORD")
ACENTO = "\u00b4"

from app.db import engine

@contextmanager
def paso(page, nombre: str, reintentable: bool = True):
    try:
        yield
    except AutomationError:
        raise
    except PlaywrightTimeoutError as e:
        take_screenshot(page, f"{nombre}_timeout")
        raise AutomationError(nombre, f"Timeout en '{nombre}': {e}", reintentable) from e
    except Exception as e:
        take_screenshot(page, f"{nombre}_error")
        raise AutomationError(nombre, f"Error en '{nombre}': {e}", reintentable) from e

def is_logged_in(page):
    try:
        return "loginform" not in page.url.lower()
    except Exception as e:
        log("warning", "No se pudo verificar si hay sesión activa", error=str(e))
        return False

def login(page, username, password):
    try:
        page.goto(LOGIN_URL)
        page.fill("#theUName", username)
        page.fill("#thePwd", password)
        page.click("#divLogOutLoginUserPass > input[type=checkbox]")
        page.click("#theSubmitBtn")
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(3000)
        log("info", "Login ejecutado correctamente")
    except PlaywrightTimeoutError as e:
        take_screenshot(page, "login_timeout")
        raise Exception(f"Timeout durante el login: {e}")
    except Exception as e:
        take_screenshot(page, "login_error")
        raise Exception(f"Error inesperado durante el login: {e}")


def ensure_session(context, page, username, password):
    try:
        page.goto(BASE_URL)
        page.wait_for_load_state("networkidle")
    except PlaywrightTimeoutError as e:
        take_screenshot(page, "session_goto_timeout")
        raise Exception(f"Timeout al navegar a BASE_URL: {e}")

    if is_logged_in(page):
        log("info", "Sesión válida reutilizada")
        return

    log("info", "Sesión inválida, haciendo login...")
    login(page, username, password)

    try:
        page.goto(BASE_URL)
        page.wait_for_load_state("networkidle")
    except PlaywrightTimeoutError as e:
        take_screenshot(page, "post_login_goto_timeout")
        raise Exception(f"Timeout al navegar a BASE_URL después del login: {e}")

    if not is_logged_in(page):
        take_screenshot(page, "login_failed")
        raise Exception("Login falló: la sesión no se estableció correctamente después del login")

    try:
        context.storage_state(path=STATE_FILE)
        log("info", "Nueva sesión guardada")
    except Exception as e:
        log("warning", "No se pudo guardar el estado de sesión", error=str(e))

def search_and_open_ticket(page, context, incident_code, tipo, categoria, subcategoria, grupo=None):
    with paso(page, "sesion"):
        ensure_session(context, page, USER, PASS)

    # Buscar en el top frame
    with paso(page, "busqueda"):
        top_frame = page.frame_locator("iframe[name='pawMenuTopFrame']")
        page.wait_for_timeout(2000)
        search_input = top_frame.locator("#pawTheFind input")
        search_input.wait_for(timeout=10000)
        search_input.fill("")
        search_input.fill(incident_code)
        search_input.press("Enter")
        log("info", f"Búsqueda ejecutada para ticket '{incident_code}'")

    # Esperar resultados
    with paso(page, "busqueda_resultados"):
        content_frame = page.frame_locator("iframe[name='pawContentFrame']")
        right_frame = content_frame.frame_locator("iframe[name='rightFrame']")
        rows = right_frame.locator("#pawTheTb tbody tr[class*='pawPTableTbDtTr']")
        rows.first.wait_for(timeout=10000)

    # Abrir el ticket
    with paso(page, "abrir_ticket"):
        row = rows.filter(has_text=incident_code).first
        if row.count() == 0:
            raise Exception(f"Ticket '{incident_code}' no encontrado en los resultados")
        row.click()
        log("info", "Ticket abierto", incident_code=incident_code)
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(6000)


    try:
        with paso(page, "modo_edicion"):
            activar_modo_edicion(page, right_frame)

        with paso(page, "tipo"):
            select_ticket_type(page, tipo)

        with paso(page, "categoria"):
            select_category_and_subcategory(page, categoria, subcategoria)

        if grupo:
            with paso(page, "grupo"):
                select_group(page, grupo)
        else:
            log("info", "No se especificó grupo, se omite paso de selección de grupo",
                incident_code=incident_code)

        with paso(page, "informacion_adicional"):
            fill_additional_info(page, _obtener_info_adicional())

        sign_ticket(page, incident_code)

    except Exception:
        # Falló algo con el ticket en edición: revertir y liberar antes de re-lanzar
        cancelar_edicion(page, incident_code)
        raise

    # save_ticket(page, incident_code)

def activar_modo_edicion(page, right_frame, intentos=3):
    real_frame = lambda: next((f for f in page.frames if f.name == "rightFrame"), None)

    for intento in range(1, intentos + 1):
        try:
            page.locator("iframe[name='pawContentFrame']").content_frame \
                .locator("iframe[name='rightFrame']").content_frame \
                .locator("span").filter(has_text="GENERAL").nth(1).click()

            edit_btn = right_frame.locator("#pageEditBtn img")
            edit_btn.wait_for(state="visible", timeout=10000)
            page.wait_for_timeout(1500)          # deja que se enlacen los handlers
            edit_btn.click()

            # Confirmar que realmente entró en edición: aparece el botón guardar
            right_frame.locator("#pageSaveBtn img").wait_for(state="visible", timeout=10000)
            log("info", f"Modo edición activado (intento {intento})")
            return
        except PlaywrightTimeoutError:
            log("warning", f"Modo edición no se activó (intento {intento}/{intentos})")
            take_screenshot(page, f"modo_edicion_intento_{intento}")
            page.wait_for_timeout(2000)

    raise PlaywrightTimeoutError("El ticket no entró en modo edición; puede estar protegido, bloqueado o en un estado que no permite edición")

def select_client(page, cliente_nombre: str):

    right_frame_content = (
        page.locator("iframe[name='pawContentFrame']").content_frame
        .locator("iframe[name='rightFrame']").content_frame
    )

    client_table = right_frame_content.locator("table#padCustomers_id")

    # Abrir buscador

    client_table.wait_for(state="visible")

    btn = client_table.get_by_role(
        "button",
        name="Pulse para buscar el valor"
    )

    log("info", f"Botones encontrados: {btn.count()}")

    btn.first.click()

    page.wait_for_timeout(2000)

    # Buscar theIFrame

    search_frame = None

    for frame in page.frames:
        if frame.name == "theIFrame":
            search_frame = frame
            break

    if search_frame is None:
        raise Exception("No existe ningún frame llamado 'theIFrame'")

    log("info", "Frame encontrado")

    # Buscar campo

    locator = search_frame.locator("#pawDlgSearchStr")


    if locator.count() == 0:

        log("warning", "===== HTML DEL FRAME =====")
        log("warning", search_frame.locator("body").inner_html())

        raise Exception(
            "No existe #pawDlgSearchStr dentro de theIFrame"
        )

    locator.fill(cliente_nombre)

    log("info", "Texto escrito")

    aceptar = search_frame.get_by_role(
        "button",
        name="Aceptar"
    )

    log("info", f"Botones Aceptar: {aceptar.count()}")

    aceptar.click()

    page.wait_for_timeout(1500)

    # Buscar resultados

    log("info", "===== RESULTADOS =====")

    resultados = right_frame_content.get_by_text(cliente_nombre)

    log("info", f"Coincidencias: {resultados.count()}")

    if resultados.count() > 0:
        resultados.last.click()
        log("info", "Cliente seleccionado")
    else:
        log("warning", "No apareció el resultado")

def select_ticket_type(page, tipo_nombre: str):
    try:
        right_frame_content = (
            page.locator("iframe[name=\"pawContentFrame\"]").content_frame
            .locator("iframe[name=\"rightFrame\"]").content_frame
        )

        type_span = right_frame_content.locator(
            "#padTypes_id > tbody > .pawDFMultiFunTr > .pawDFMultiFunTd1"
        )

        # Se acota la búsqueda al popup de opciones (#viewAllIncidents_padTypes_id_Selector)
        option = right_frame_content.locator("#viewAllIncidents_padTypes_id_Selector") \
            .get_by_text(tipo_nombre, exact=True)

        select_option(page, type_span, option)
        log("info", f"Tipo de ticket '{tipo_nombre}' seleccionado")
    except PlaywrightTimeoutError as e:
        take_screenshot(page, "ticket_type_timeout")
        raise Exception(f"Timeout al seleccionar el tipo de ticket '{tipo_nombre}': {e}")
    except Exception as e:
        take_screenshot(page, "ticket_type_error")
        raise Exception(f"Error al seleccionar el tipo de ticket '{tipo_nombre}': {e}")

def select_category_and_subcategory(page, categoria_principal: str, subcategoria: str):

    right_frame_content = (
        page.locator("iframe[name='pawContentFrame']").content_frame
        .locator("iframe[name='rightFrame']").content_frame
    )

    category_table = right_frame_content.locator("table#padCategories_id")
    category_table.wait_for(state="visible", timeout=10000)

    if subcategoria in ("", "/"):
        target_full = f"/{categoria_principal}"
    else:
        target_full = f"/{categoria_principal}/{subcategoria}"

    log("info", f"Buscando categoría: {categoria_principal}")
    log("info", f"Ruta objetivo: {target_full}")

    # Abrir el buscador, llenar y aceptar

    search_btn = category_table.get_by_role("button", name="Pulse para buscar el valor")
    if search_btn.count() == 0:
        raise Exception("No se encontró el botón de búsqueda de categoría.")
    search_btn.first.click()
    page.wait_for_timeout(800)

    search_frame = next((f for f in page.frames if f.name == "theIFrame"), None)
    if search_frame is None:
        raise Exception("No apareció el frame del buscador.")

    search_input = search_frame.locator("#pawDlgSearchStr")
    search_input.wait_for(state="visible", timeout=10000)
    search_input.fill(categoria_principal)

    search_frame.get_by_role("button", name="Aceptar").click()
    right_frame_content.locator(".ui-dialog").wait_for(state="hidden", timeout=10000)
    page.wait_for_timeout(800)

    # Seleccionar directamente el resultado con la ruta completa
    # El atributo 'title' SIEMPRE trae el texto completo sin truncar

    title_el = right_frame_content.get_by_title(target_full, exact=True)

    if title_el.count() > 0:
        title_el.first.click()
        log("info", f"Categoría/subcategoría seleccionada por title: {target_full}")
        return

    # Respaldo: JS tolerante a truncamiento en innerText, por si el elemento no expone 'title'.
    right_frame_real = next((f for f in page.frames if f.name == "rightFrame"), None)
    if not right_frame_real:
        raise Exception("No se encontró el frame real 'rightFrame' para buscar la categoría")

    clicked = right_frame_real.evaluate(f"""
        () => {{
            const targetFull = {repr(target_full)};
            const candidates = Array.from(document.querySelectorAll('span, div, td, a, li'));
            const matches = candidates.filter(e => {{
                const titleAttr = (e.getAttribute && e.getAttribute('title')) || '';
                if (titleAttr.trim() === targetFull) return true;
                const text = (e.innerText || e.textContent || '').trim();
                if (!text.startsWith('/')) return false;
                if (text === targetFull) return true;
                if (text.endsWith('...')) {{
                    const stripped = text.slice(0, -3);
                    return targetFull.startsWith(stripped);
                }}
                return false;
            }});
            if (matches.length === 0) return null;
            matches.sort((a, b) =>
                (b.innerText || b.textContent || '').length -
                (a.innerText || a.textContent || '').length
            );
            const el = matches[0];
            el.click();
            return (el.innerText || el.textContent || '').trim();
        }}
    """)

    if not clicked:
        log("warning", "===== TEXTO DEL FORMULARIO (body de rightFrame) =====")
        log("warning", right_frame_content.locator("body").inner_text())

        raise Exception(
            f"No se pudo seleccionar la ruta '{target_full}'."
        )

    log("info", f"Categoría/subcategoría seleccionada (respaldo JS): {clicked}")

def select_group(page, grupo_nombre: str):
    right_frame_content = (
        page.locator("iframe[name='pawContentFrame']").content_frame
        .locator("iframe[name='rightFrame']").content_frame
    )

    # 1) Link "Escalar a 2ª línea" (habilita la sección de grupos)
    escalar_link = right_frame_content.get_by_role(
        "row", name="Escalar a 2ª línea", exact=True
    ).get_by_role("link")
    escalar_link.wait_for(state="visible", timeout=10000)
    escalar_link.click()
    log("info", "Escalado a 2ª línea activado")

    # 2) Celda del selector de grupos + 3) opción del grupo
    group_cell = right_frame_content.locator(
        "#pawSvcAuthGroups_id > tbody > .pawDFMultiFunReqTr > td:nth-child(3)"
    )
    option = right_frame_content.get_by_text(grupo_nombre, exact=True)

    select_option(page, group_cell, option)
    log("info", f"Grupo '{grupo_nombre}' seleccionado")

def _obtener_info_adicional(nombre="default"):
    query = text("""
        SELECT empresa, forma_servicio, medio, cis, subtipo
        FROM info_adicional_config
        WHERE nombre = :nombre AND activo = TRUE
        LIMIT 1
    """)
    try:
        with engine.connect() as conn:
            row = conn.execute(query, {"nombre": nombre}).mappings().first()
    except Exception as e:
        raise Exception(f"Error al consultar info_adicional_config: {e}")

    if row is None:
        raise Exception(f"No se encontró configuración activa '{nombre}' en info_adicional_config")

    return dict(row)

def _campo_esta_vacio(container_locator, textos_a_ignorar: list[str], timeout=3000) -> bool:

    try:
        container_locator.wait_for(state="visible", timeout=timeout)
        texto = container_locator.inner_text()
    except PlaywrightTimeoutError:
        log("warning", "No se pudo leer el valor actual del campo antes de decidir si rellenarlo")
        return True  # se asume vacío para no bloquear el flujo, pero queda en log

    for fragmento in textos_a_ignorar:
        texto = texto.replace(fragmento, "")

    return texto.strip() == ""

def fill_additional_info(page, info_adicional: dict):
    right_frame_content = page.locator("iframe[name=\"pawContentFrame\"]").content_frame \
        .locator("iframe[name=\"rightFrame\"]").content_frame

    try:
        right_frame_content.locator("span.pawFormPageTabStripIndexTabLabel", has_text="INFORMACIÓN ADICIONAL").click()
        log("info", "Pestaña 'INFORMACIÓN ADICIONAL' abierta")
    except PlaywrightTimeoutError as e:
        take_screenshot(page, "additional_info_tab_timeout")
        raise Exception(f"Timeout al abrir la pestaña 'INFORMACIÓN ADICIONAL': {e}")
    except Exception as e:
        take_screenshot(page, "additional_info_tab_error")
        raise Exception(f"Error al abrir la pestaña 'INFORMACIÓN ADICIONAL': {e}")

    # Empresa
    try:
        emp_row = right_frame_content.get_by_role("row", name="Atendido por la empresa::")
        if _campo_esta_vacio(emp_row, ["Atendido por la empresa::", "Pulse para buscar el valor", "Pulse para seleccionar el valor"]):
            emp_span = emp_row.get_by_role("button")
            option = right_frame_content.get_by_text(info_adicional["empresa"], exact=True)
            select_option(page, emp_span, option)
            log("info", "Campo 'Atendido por la empresa' completado")
        else:
            log("info", "Campo 'Atendido por la empresa' ya tenía valor, se omite")
    except Exception as e:
        take_screenshot(page, "campo_empresa_error")
        raise Exception(f"Error al seleccionar 'Atendido por la empresa': {e}")

    # Forma de servicio
    try:
        fs_table = right_frame_content.get_by_role("table", name="Forma de servicio")
        if _campo_esta_vacio(fs_table, ["Forma de servicio", "Pulse para buscar el valor", "Pulse para seleccionar el valor"]):
            option = right_frame_content.get_by_text(info_adicional["forma_servicio"])
            select_option(page, fs_table, option)
            log("info", "Campo 'Forma de servicio' completado")
        else:
            log("info", "Campo 'Forma de servicio' ya tenía valor, se omite")
    except Exception as e:
        take_screenshot(page, "campo_forma_servicio_error")
        raise Exception(f"Error al seleccionar 'Forma de servicio': {e}")

    # Medio
    try:
        medio_row = right_frame_content.get_by_role("row").filter(has_text="Medio:")
        if _campo_esta_vacio(medio_row, ["Medio:", "Pulse para buscar el valor", "Pulse para seleccionar el valor"]):
            medio_span = medio_row.get_by_role("button")
            option_medio = right_frame_content.get_by_text(info_adicional["medio"], exact=True)
            select_option(page, medio_span, option_medio)
            log("info", "Campo 'Medio' completado")
        else:
            log("info", "Campo 'Medio' ya tenía valor, se omite")
    except Exception as e:
        take_screenshot(page, "campo_medio_error")
        raise Exception(f"Error al seleccionar 'Medio': {e}")

    # CI'S
    try:
        ci_table = right_frame_content.get_by_role("table", name="CI´S")
        if _campo_esta_vacio(ci_table, ["CI´S", "Pulse para buscar el valor", "Pulse para seleccionar el valor"]):
            option_ci = right_frame_content.get_by_text(info_adicional["cis"], exact=True)
            select_option(page, ci_table, option_ci)
            log("info", "Campo 'CI´S' completado")
        else:
            log("info", "Campo 'CI´S' ya tenía valor, se omite")
    except Exception as e:
        take_screenshot(page, "campo_cis_error")
        raise Exception(f"Error al seleccionar 'CI´S': {e}")

    # Subtipo
    try:
        subtipo_table = right_frame_content.get_by_role("table", name="Aplica para la subcategoria")
        if _campo_esta_vacio(subtipo_table, ["Aplica para la subcategoria", "Pulse para buscar el valor", "Pulse para seleccionar el valor"]):
            option_subtipo = right_frame_content.get_by_text(info_adicional["subtipo"]).nth(1)
            select_option(page, subtipo_table, option_subtipo)
            log("info", "Campo 'Subtipo' completado")
        else:
            log("info", "Campo 'Subtipo' ya tenía valor, se omite")
    except Exception as e:
        take_screenshot(page, "campo_subtipo_error")
        raise Exception(f"Error al seleccionar 'Subtipo': {e}")

def sign_ticket(page, incident_code=None):
    right_frame_content = (
        page.locator("iframe[name='pawContentFrame']").content_frame
        .locator("iframe[name='rightFrame']").content_frame
    )

    # Proactivanet reporta errores de validación mediante un window alert
    dialog_info = {"appeared": False, "message": None}

    def handle_dialog(dialog):
        dialog_info["appeared"] = True
        dialog_info["message"] = dialog.message
        log("warning", "Diálogo detectado al firmar ticket", mensaje=dialog.message)
        dialog.accept()

    page.on("dialog", handle_dialog)

    try:
        # Volver a la pestaña GENERAL (mismo selector que en activar_modo_edicion)
        right_frame_content.locator("span").filter(has_text="GENERAL").nth(1).click()
        log("info", "Pestaña GENERAL abierta para firmar", incident_code=incident_code)

        # Botón de firmar (al firmar se guarda el ticket y sale del modo edición)
        sign_btn = right_frame_content.get_by_role("button", name="Sin firmar")
        sign_btn.wait_for(state="visible", timeout=10000)
        sign_btn.click()

        # Margen para que, de aparecer, el diálogo dispare el evento
        page.wait_for_timeout(2000)
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(3000)
    except PlaywrightTimeoutError as e:
        take_screenshot(page, "firma_timeout")
        raise AutomationError("firma", f"Timeout al intentar firmar: {e}") from e
    except Exception as e:
        take_screenshot(page, "firma_error")
        raise AutomationError("firma", f"Error inesperado al firmar: {e}") from e
    finally:
        page.remove_listener("dialog", handle_dialog)

    # Caso 1: alert de validación (campos vacíos, etc.)
    if dialog_info["appeared"]:
        take_screenshot(page, "firma_validation_error")
        raise AutomationError("firma", dialog_info["message"], reintentable=False)

    # Caso 2: sin alert, pero no regresó a modo lectura.
    # Se vuelve a buscar el frame porque se recarga después de guardar.
    right_frame_real = next((f for f in page.frames if f.name == "rightFrame"), None)
    if not right_frame_real or not _verificar_modo_lectura(right_frame_real):
        take_screenshot(page, "firma_no_confirmada")
        raise AutomationError(
            "firma",
            "No se pudo confirmar la firma (no reapareció #pageEditBtn, el ticket sigue en edición)",
        )

    # Caso 3: firmado, guardado y fuera de modo edición
    log("info", "Ticket firmado y guardado correctamente", incident_code=incident_code)

def select_option(page, span, option):
    try:
        span.wait_for(state="visible", timeout=10000)
        span.click()
    except PlaywrightTimeoutError as e:
        take_screenshot(page, "select_option_span_timeout")
        raise Exception(f"Timeout esperando que el selector sea visible: {e}")
    except Exception as e:
        take_screenshot(page, "select_option_span_error")
        raise Exception(f"Error al hacer click en el selector: {e}")

    try:
        option.wait_for(state="visible", timeout=5000)
        option.click()
        log("info", "Opción seleccionada correctamente")
    except PlaywrightTimeoutError:
        take_screenshot(page, "select_option_option_timeout")
        log("warning", "La opción no apareció en el tiempo esperado, continuando...")
        return

    try:
        popup = page.locator("iframe[name=\"pawContentFrame\"]").content_frame \
            .locator("iframe[name=\"rightFrame\"]").content_frame \
            .locator(".pawDFSelPopup")
        popup.first.wait_for(state="hidden", timeout=5000)
    except PlaywrightTimeoutError:
        log("warning", "El popup de selección no se cerró solo; forzando cierre con Escape")
        page.keyboard.press("Escape")
        page.wait_for_timeout(300)

# Validación del guardado

def _verificar_modo_lectura(right_frame_real, timeout=10000):
    """
    Un guardado exitoso regresa el formulario a modo lectura, lo cual
    se confirma con la reaparición de #pageEditBtn.
    """
    try:
        right_frame_real.locator("#pageEditBtn").wait_for(state="visible", timeout=timeout)
        return True
    except PlaywrightTimeoutError:
        return False


def _registrar_error_automatizacion(incident_code, tipo, categoria, subcategoria, paso, mensaje_error):
    # insertar en la base de datos los errores tanto de time out o de seleccion etc
    query = text("""
        INSERT INTO tickets_guardado_fallido
            (incidente_codigo, tipo, categoria, subcategoria,
             paso, mensaje_error, fecha_deteccion, notificado)
        VALUES (:incidente_codigo, :tipo, :categoria, :subcategoria,
                :paso, :mensaje_error, :fecha_deteccion, :notificado)
    """)
    try:
        with engine.connect() as conn:
            conn.execute(query, {
                "incidente_codigo": incident_code,
                "tipo": tipo,
                "categoria": categoria,
                "subcategoria": subcategoria,
                "paso": paso,
                "mensaje_error": mensaje_error,
                "fecha_deteccion": datetime.now(),
                "notificado": False,
            })
            conn.commit()
        log("info", "Error de automatización registrado en base de datos",
            incident_code=incident_code, paso=paso)
    except Exception as db_error:
        # No se re-lanza: si la BD también falla, al menos queda el log y el screenshot.
        log("error", "No se pudo registrar el error de automatización en base de datos",
            incident_code=incident_code, paso=paso, db_error=str(db_error))


def save_ticket(page, incident_code=None):
    right_frame_real = next(
        (f for f in page.frames if f.name == "rightFrame"), None
    )
    if not right_frame_real:
        raise AutomationError(
            "guardado",
            "No se encontró el frame 'rightFrame' al intentar guardar el ticket",
        )

    # Proactivanet reporta errores de validación mediante un window alert
    dialog_info = {"appeared": False, "message": None}

    def handle_dialog(dialog):
        dialog_info["appeared"] = True
        dialog_info["message"] = dialog.message
        log("warning", "Diálogo de error detectado al guardar ticket", mensaje=dialog.message)
        dialog.accept()

    page.on("dialog", handle_dialog)

    try:
        save_btn = right_frame_real.locator("#pageSaveBtn img")
        save_btn.wait_for(state="visible", timeout=10000)
        save_btn.click()
        # Margen para que, de aparecer, el diálogo nativo dispare el evento
        # y el handler lo cierre antes de continuar.
        page.wait_for_timeout(2000)
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(3000)
    except PlaywrightTimeoutError as e:
        take_screenshot(page, "save_btn_timeout")
        raise AutomationError("guardado", f"Timeout al intentar guardar: {e}") from e
    except Exception as e:
        take_screenshot(page, "save_error")
        raise AutomationError("guardado", f"Error inesperado al guardar: {e}") from e
    finally:
        page.remove_listener("dialog", handle_dialog)

    # Caso 1: Proactivanet mostró un alert de validación (campos vacíos, etc.)
    if dialog_info["appeared"]:
        take_screenshot(page, "save_validation_error")
        raise AutomationError("guardado", dialog_info["message"], reintentable=False)

    # Caso 2: no hubo alert, pero tampoco se confirma el regreso a modo lectura
    if not _verificar_modo_lectura(right_frame_real):
        take_screenshot(page, "save_unconfirmed")
        raise AutomationError(
            "guardado",
            "No se pudo confirmar el guardado (no reapareció #pageEditBtn)",
        )

    # Caso 3: guardado confirmado
    log("info", "Ticket guardado y verificado correctamente", incident_code=incident_code)

def cancelar_edicion(page, incident_code=None):
    """
    Revierte los cambios sin guardar y libera el ticket en Proactivanet.
    Es 'best effort': nunca lanza excepción, para no tapar el error original.
    """
    def handle_dialog(dialog):
        log("info", "Confirmando cancelación de cambios", mensaje=dialog.message,
            incident_code=incident_code)
        dialog.accept()

    page.on("dialog", handle_dialog)
    try:
        # Si quedó abierto el popup de búsqueda/selección, ciérralo primero
        page.keyboard.press("Escape")
        page.wait_for_timeout(300)

        cancel_btn = (
            page.locator("iframe[name='pawContentFrame']").content_frame
            .locator("iframe[name='rightFrame']").content_frame
            .get_by_role("button", name="Cancelar cambios")
        )
        cancel_btn.wait_for(state="visible", timeout=5000)
        cancel_btn.click()

        # Margen para que dispare el diálogo y se recargue el frame
        page.wait_for_timeout(2000)
        page.wait_for_load_state("networkidle")

        # Confirmar que volvió a modo lectura (reaparece #pageEditBtn)
        right_frame_real = next((f for f in page.frames if f.name == "rightFrame"), None)
        if right_frame_real and _verificar_modo_lectura(right_frame_real):
            log("info", "Cambios revertidos y ticket liberado", incident_code=incident_code)
            return True

        take_screenshot(page, "cancelar_edicion_no_confirmada")
        log("warning", "Se canceló la edición pero no se confirmó el modo lectura",
            incident_code=incident_code)
        return False
    except Exception as e:
        log("error", "No se pudo cancelar la edición; el ticket podría seguir bloqueado",
            incident_code=incident_code, error=str(e))
        try:
            take_screenshot(page, "cancelar_edicion_error")
        except Exception:
            pass
        return False
    finally:
        page.remove_listener("dialog", handle_dialog)