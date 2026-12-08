"""Public pages, isolated from the authenticated SecureCode console."""

from __future__ import annotations

from html import escape

from securecode.api.normative_transparency import (
    render_controls_section,
    render_framework_section,
    render_home_normative_sections,
    render_methodology_section,
    render_results_section,
    render_scope_section,
)

SITE_UPDATED_AT = "15 de noviembre de 2026"
LEGAL_NOTICE = (
    "Borrador académico: este texto debe ser revisado por asesoría jurídica y "
    "completado con la identidad, domicilio y canal de contacto del proveedor "
    "antes de cualquier operación comercial."
)

NAVIGATION = (
    ("/", "Inicio"),
    ("/controles", "Controles"),
    ("/alcance", "Alcance"),
    ("/nosotros", "Nosotros"),
    ("/preguntas-frecuentes", "FAQ"),
    ("/contacto", "Contacto"),
)
LEGAL_LINKS = (
    ("/legal/terminos", "Términos de servicio"),
    ("/legal/privacidad", "Privacidad"),
    ("/legal/cookies", "Cookies"),
    ("/legal/eula", "EULA"),
    ("/legal/contratacion", "Contratación y reembolsos"),
    ("/legal/sla", "Acuerdo de nivel de servicio"),
)


def _navigation(active_path: str) -> str:
    links = "".join(
        '<a href="' + href + ('" aria-current="page"' if href == active_path else '"') + ">" + label + "</a>"
        for href, label in NAVIGATION
    )
    return (
        '<header class="public-header">'
        '<a class="public-brand" href="/" aria-label="SecureCode, inicio">'
        '<img class="public-mark" src="/static/public/securecode-mark.svg" alt=""><span>SecureCode</span></a>'
        '<nav class="public-nav" aria-label="Navegación principal">' + links + "</nav>"
        '<a class="public-login" href="/app">Abrir consola <span aria-hidden="true">→</span></a>'
        "</header>"
    )


def _footer() -> str:
    legal_links = "".join('<a href="' + href + '">' + label + "</a>" for href, label in LEGAL_LINKS)
    return (
        '<footer class="public-footer"><div>'
        '<a class="public-brand" href="/"><img class="public-mark" src="/static/public/securecode-mark.svg" alt=""><span>SecureCode</span></a>'
        "<p>Evaluación verificable de controles para repositorios e integraciones de ingeniería.</p></div>"
        '<nav aria-label="Documentos legales">' + legal_links + "</nav>"
        '<p class="footer-note">Desarrollado por Jonatthan Medalla y José Mora<br>Proyecto académico · ' + SITE_UPDATED_AT + "</p></footer>"
    )


def page(title: str, description: str, content: str, path: str, *, legal: bool = False) -> str:
    notice = (
        '<aside class="legal-notice" role="note"><strong>Estado del documento:</strong> ' + LEGAL_NOTICE + "</aside>"
        if legal
        else ""
    )
    return (
        "<!doctype html><html lang=\"es\"><head><meta charset=\"utf-8\">"
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<meta name="description" content="' + escape(description) + '">'
        '<meta name="color-scheme" content="light dark"><title>' + escape(title) + " | SecureCode</title>"
        '<link rel="stylesheet" href="/static/public/site.css?v=20261120-normative-transparency"></head>'
        '<body class="public-site"><a class="skip-link" href="#contenido">Saltar al contenido</a>'
        + _navigation(path) + '<main id="contenido">' + notice + content + "</main>" + _footer() + "</body></html>"
    )


HOME_HERO = """
<section class="hero">
  <div class="eyebrow">CONFIANZA TÉCNICA · MARCO NORMATIVO EXPLÍCITO</div>
  <h1>Seguridad verificable para tu ecosistema de ingeniería</h1>
  <p class="hero-copy">SecureCode convierte políticas técnicas en evidencia revisable. GitHub es la integración disponible hoy; la plataforma separa controles, evidencias y adaptadores para incorporar otros servicios sin cambiar el criterio de evaluación.</p>
  <div class="hero-actions"><a class="button button-primary" href="/controles">Consultar los controles <span aria-hidden="true">→</span></a><a class="button button-secondary" href="#marco">Ver el marco de referencia</a></div>
  <p class="hero-proof"><span></span> Confianza técnica · Evidencia SHA-256 · Reglas versionadas</p>
</section>
"""

HOME_SUPPORT = """
<section class="feature-grid" aria-label="Beneficios de SecureCode">
  <article><span class="feature-number">01</span><h2>Define el alcance</h2><p>El propietario de cada organización autoriza los repositorios que su equipo puede evaluar.</p></article>
  <article><span class="feature-number">02</span><h2>Contrasta la evidencia</h2><p>Los controles consultan la configuración observable y entregan un dictamen determinista.</p></article>
  <article><span class="feature-number">03</span><h2>Conserva trazabilidad</h2><p>Cada resultado conserva su evidencia normalizada y una huella criptográfica verificable.</p></article>
</section>
<section class="split-section" id="integraciones">
  <div><p class="eyebrow">ARQUITECTURA EXTENSIBLE</p><h2>Un criterio común, conectores específicos.</h2><p>Los controles describen qué se debe comprobar; los adaptadores traducen ese criterio a la evidencia que expone cada proveedor. Así, una integración no define por sí sola el alcance del producto.</p></div>
  <ol class="steps"><li><strong>Hoy: GitHub</strong><span>La integración actual consulta configuración observable de repositorios y ramas autorizados.</span></li><li><strong>Mañana: nuevos adaptadores</strong><span>Otros proveedores pueden incorporarse cuando exista un adaptador validado, con su evidencia y límites publicados.</span></li><li><strong>Siempre: transparencia</strong><span>El resultado identifica la fuente, el criterio aplicado y las limitaciones de lo que se pudo observar.</span></li></ol>
</section>
<section class="split-section" id="como-funciona">
  <div><p class="eyebrow">UNA RUTA DE TRABAJO CLARA</p><h2>Del repositorio al dictamen, sin perder contexto.</h2></div>
  <ol class="steps"><li><strong>Autoriza</strong><span>El propietario delimita analistas y repositorios de su organización.</span></li><li><strong>Evalúa</strong><span>El analista ejecuta el control sobre una rama explícita.</span></li><li><strong>Verifica</strong><span>El resultado incluye criterios, evidencia y hash para su revisión.</span></li></ol>
</section>
<section class="callout"><div><p class="eyebrow">LISTO PARA UNA DEMOSTRACIÓN</p><h2>Explora la consola de evaluación.</h2><p>La interfaz separa las funciones públicas de las funciones que requieren autenticación.</p></div><a class="button button-primary" href="/app">Abrir consola</a></section>
"""

CONTROLS_PAGE = """
<section class="page-hero compact"><p class="eyebrow">CATÁLOGO PÚBLICO</p><h1>Controles de seguridad</h1><p>Consulta las reglas exactas, la evidencia y las limitaciones antes de iniciar sesión o contratar.</p></section>
""" + render_controls_section() + render_results_section() + """
<section class="callout"><div><p class="eyebrow">LÍMITES DEL SERVICIO</p><h2>Conoce también lo que SecureCode no evalúa.</h2><p>El alcance y las exclusiones están disponibles públicamente.</p></div><a class="button button-primary" href="/alcance">Ver alcance <span aria-hidden="true">→</span></a></section>
"""

SCOPE_PAGE = """
<section class="page-hero compact"><p class="eyebrow">ALCANCE Y EXCLUSIONES</p><h1>Lo que SecureCode hace y no hace</h1><p>Información pública y anterior a cualquier acción de contratación o suscripción.</p></section>
""" + render_scope_section() + render_framework_section() + render_methodology_section() + """
<section class="callout"><div><p class="eyebrow">CONTROLES PUBLICADOS</p><h2>Revisa las reglas antes de evaluar.</h2><p>Cada control muestra su condición exacta y su referencia normativa parcial.</p></div><a class="button button-primary" href="/controles">Ver controles <span aria-hidden="true">→</span></a></section>
"""

ABOUT = """
<section class="page-hero"><p class="eyebrow">SOBRE SECURECODE</p><h1>Gobierno de cambios con evidencia que se puede revisar.</h1><p>SecureCode es un proyecto académico que demuestra cómo transformar políticas técnicas en evaluaciones repetibles, explicables y separadas por organización.</p></section>
<section class="content-grid"><article><h2>Propósito</h2><p>Reducir la distancia entre una política declarada y la evidencia técnica que permite comprobarla, sin presentar una evaluación puntual como una certificación integral.</p></article><article><h2>Principios</h2><p>Privilegio mínimo, trazabilidad, decisiones reproducibles, transparencia de límites y separación entre la plataforma, cada organización y sus analistas.</p></article><article><h2>Alcance actual</h2><p>La integración disponible es GitHub y cubre controles canónicos de revisión de cambios, protección de rama y firmas de commits.</p></article></section>
<section class="prose"><h2>Una plataforma preparada para integrarse</h2><p>La solución separa interfaz pública, consola autenticada, reglas declarativas, modelo de evidencia y adaptadores de infraestructura. Un adaptador interpreta la API de un proveedor; no cambia por sí mismo la regla, el resultado ni la trazabilidad que se entrega al usuario.</p><h2>Cómo incorporamos nuevos servicios</h2><p>Una integración futura debe definir la evidencia que puede observar, sus permisos mínimos, el mapeo con cada control, sus condiciones de error y sus exclusiones. Sólo después de validarla se publicará como disponible. Hasta entonces, GitHub es la única integración operativa y no se debe inferir compatibilidad con otros servicios.</p><h2>Responsabilidad compartida</h2><p>SecureCode ayuda a contrastar configuraciones observables. La organización conserva la responsabilidad de definir sus políticas, autorizar el acceso, revisar los resultados y decidir las medidas de corrección. La plataforma no sustituye auditorías, análisis de riesgo, revisiones de código ni asesoría legal.</p></section>
<section class="prose"><h2>Acerca de SecureCode</h2><p>Desarrollado por Jonatthan Medalla y José Mora.</p><p>Proyecto académico · Ingeniería Informática · INACAP · 2026</p></section>
"""

CONTACT = """
<section class="page-hero compact"><p class="eyebrow">CONTACTO</p><h1>Preparar una conversación segura empieza por dejar claro el canal.</h1><p>El canal comercial definitivo aún no está configurado para este proyecto académico; por eso no se solicitan datos personales ni credenciales desde esta página.</p></section>
<section class="contact-layout"><article class="contact-card"><h2>Canales que deben existir antes de operar comercialmente</h2><p>La operación comercial deberá publicar un correo de soporte, un contacto de privacidad, una dirección de notificaciones y un canal de incidentes. Cada canal debe indicar horario, idioma de atención y tiempos de respuesta aplicables.</p><p class="muted">No envíes tokens, contraseñas, claves privadas, información sensible o datos personales por canales no publicados oficialmente.</p></article><article class="contact-card"><h2>Consultas de evaluación e integración</h2><p>Una futura solicitud de integración deberá describir el servicio a conectar, el objetivo de control, la evidencia disponible y los permisos mínimos. La disponibilidad de un adaptador se comunicará sólo cuando haya sido validado y publicado.</p></article><article class="contact-card"><h2>Para la demostración</h2><p>La consola permite revisar organizaciones, analistas, autorizaciones y evaluaciones mediante cuentas de prueba autorizadas. No se procesan compras ni solicitudes de soporte reales.</p><a class="text-link" href="/app">Abrir la consola →</a></article></section>
"""

FAQ = """
<section class="page-hero compact"><p class="eyebrow">PREGUNTAS FRECUENTES</p><h1>Lo esencial, sin letra pequeña.</h1><p>Estas respuestas describen el alcance demostrable de la plataforma.</p></section>
<section class="faq-list"><details open><summary>¿Qué evalúa SecureCode?</summary><p>Controles declarativos sobre configuraciones técnicas observables. La integración actual usa repositorios y ramas autorizados de GitHub para contrastar, entre otros, revisiones requeridas, protección de rama y firmas de commits.</p></details><details><summary>¿SecureCode sirve sólo para GitHub?</summary><p>No en su diseño: las reglas y la evidencia se separan de los adaptadores de proveedor. Sin embargo, GitHub es la única integración disponible hoy. No se debe asumir soporte para otro servicio hasta que su adaptador y sus límites estén publicados.</p></details><details><summary>¿Qué es un adaptador?</summary><p>Es el componente que obtiene evidencia de un servicio externo y la normaliza para un control. Cada adaptador debe declarar permisos, fuentes, cobertura y errores conocidos; no convierte automáticamente a SecureCode en una certificación del proveedor.</p></details><details><summary>¿Quién puede autorizar una evaluación?</summary><p>El Organization Owner autoriza repositorios para su organización. Los Analyst sólo pueden evaluar repositorios asignados a su cuenta; esta separación limita el alcance operativo de cada usuario.</p></details><details><summary>¿Qué ocurre con la evidencia?</summary><p>La aplicación conserva el dictamen, criterios contrastados y una huella SHA-256 de la evidencia canónica para permitir su verificación. La evidencia sirve para revisión técnica, no reemplaza un análisis integral de riesgos.</p></details><details><summary>¿Qué no evalúa el producto?</summary><p>No determina por sí solo la calidad del código, la identidad o autoridad de cada aprobador, la seguridad completa de una organización, ni el cumplimiento normativo total. Las exclusiones específicas se publican junto a cada control.</p></details><details><summary>¿Cómo se protegen las sesiones?</summary><p>La consola usa una sesión en cookie HttpOnly y un token CSRF para operaciones que modifican estado. La aplicación evita almacenar el token de sesión en localStorage; las preferencias de interfaz pueden guardarse en el navegador.</p></details><details><summary>¿Se procesan pagos reales?</summary><p>No. La versión académica puede mostrar escenarios de plan y consumo, pero no procesa cobros, medios de pago, contratación ni reembolsos reales.</p></details><details><summary>¿Cómo se crean las cuentas?</summary><p>Una organización crea inicialmente su cuenta propietaria. Desde Mi Organización, el propietario puede crear cuentas Analyst y limitar sus repositorios autorizados.</p></details></section>
"""

LEGAL_CONTENT: dict[str, tuple[str, str]] = {
    "terminos": ("Términos de servicio", "<h1>Términos de servicio</h1><p>Estos términos describen el uso previsto de SecureCode como demostración académica. No constituyen una oferta comercial vigente, una garantía ni sustituyen una revisión legal aplicable al país de contratación.</p><h2>Uso autorizado y cuentas</h2><p>El acceso se limita a cuentas creadas por la plataforma y a los recursos que una organización haya autorizado. Cada organización es responsable de la legitimidad de sus autorizaciones, de sus usuarios y de proteger sus credenciales. Está prohibido intentar eludir controles de acceso, sobrecargar el servicio o evaluar recursos ajenos sin autorización.</p><h2>Resultados y decisiones</h2><p>Los resultados reflejan la evidencia observable por el adaptador y el criterio publicado para un momento determinado. Deben ser revisados por personas competentes antes de tomar decisiones técnicas, contractuales, regulatorias o de seguridad.</p><h2>Cambios y suspensión</h2><p>Durante la etapa académica, funciones e integraciones pueden cambiar o retirarse. Una oferta comercial deberá establecer aviso de cambios materiales, vigencia, soporte, tratamiento de datos, ley aplicable y responsables de notificación mediante un acuerdo definitivo.</p>"),
    "privacidad": ("Política de privacidad", "<h1>Política de privacidad</h1><p>SecureCode procesa cuentas, roles, configuraciones autorizadas, registros operativos y evidencias necesarias para operar la demostración. No se deben ingresar secretos, tokens, claves privadas ni información personal innecesaria en campos de repositorio o comentarios.</p><h2>Finalidades y minimización</h2><p>Los datos se usan para autenticar usuarios, separar organizaciones, controlar autorizaciones, ejecutar evaluaciones y mantener trazabilidad. El diseño busca que cada organización consulte sus propios recursos y que los registros técnicos no expongan credenciales.</p><h2>Conservación, acceso y proveedores</h2><p>La versión académica no publica aún un plazo contractual de conservación ni un listado definitivo de encargados. Antes de una operación comercial deberán definirse responsable del tratamiento, base jurídica, ubicación de datos, subencargados, plazos de retención, seguridad, transferencias internacionales y procedimiento para solicitudes de titulares.</p><h2>Contacto de privacidad</h2><p>El canal de privacidad aún no está configurado. No envíes solicitudes que contengan datos personales a canales no publicados; la operación comercial deberá publicar un medio verificable para ejercer derechos y reportar incidentes.</p>"),
    "cookies": ("Política de cookies", "<h1>Política de cookies</h1><p>La consola utiliza una cookie HttpOnly para mantener la sesión autenticada y una cookie legible por el navegador para transportar el token CSRF. También puede usar almacenamiento local para preferencias de interfaz y datos de visualización. Esta versión no incorpora analítica publicitaria ni cookies de terceros.</p><h2>Finalidad y duración</h2><p>Las cookies de sesión permiten autenticar la interacción y defender operaciones sensibles frente a solicitudes falsificadas. No se usan para vender perfiles ni para publicidad conductual. Las preferencias locales sólo afectan la experiencia del navegador.</p><h2>Control del usuario</h2><p>Al cerrar sesión se revoca la sesión en el servidor y se eliminan ambas cookies. El usuario puede limpiar cookies y almacenamiento local desde su navegador; hacerlo puede requerir iniciar sesión nuevamente. Si se añaden cookies no esenciales en una oferta comercial, se publicará su propósito y el mecanismo de elección correspondiente.</p>"),
    "eula": ("Acuerdo de licencia de usuario final", "<h1>Acuerdo de licencia de usuario final (EULA)</h1><p>Para fines académicos se concede una licencia limitada, revocable, no exclusiva, no transferible y sin derecho de sublicencia para usar la interfaz de demostración conforme a estos documentos.</p><h2>Restricciones</h2><p>No se autoriza interferir con los controles de acceso, copiar o descompilar la plataforma salvo donde la ley imperativa lo permita, ni usarla para evaluar repositorios o integraciones sin autorización. La licencia no transfiere propiedad intelectual sobre el software, las marcas, las reglas ni los materiales de la plataforma.</p><h2>Datos y aportes de la organización</h2><p>La organización conserva sus derechos sobre sus datos y evidencia. Sólo debe proporcionar la información necesaria para el servicio y confirma que tiene autorización para hacerlo. Un contrato comercial deberá definir licencias de uso, exportación de datos, asistencia de transición y tratamiento de mejoras.</p>"),
    "contratacion": ("Condiciones de contratación y reembolsos", "<h1>Condiciones de contratación y reembolsos</h1><p>Esta versión académica no procesa pagos, suscripciones cobrables, contratación ni reembolsos. Las pantallas de planes y consumo son demostrativas y no constituyen una cotización, factura u oferta vinculante.</p><h2>Información previa a contratar</h2><p>Antes de aceptar una contratación se deberán publicar precios, moneda, impuestos, alcance por plan, integraciones incluidas, límites de uso, fecha de inicio, renovación, cancelación, periodo de prueba, soporte y canal de facturación. Las condiciones específicas de una organización podrán complementarse mediante orden de compra o acuerdo escrito.</p><h2>Cancelación y reembolsos</h2><p>Una política comercial definitiva deberá indicar cómo solicitar cancelación, qué ocurre con los datos al término, los plazos de respuesta, los supuestos de reembolso o créditos y las exclusiones. No existe un derecho de reembolso aplicable a esta demostración porque no existe cobro.</p>"),
    "sla": ("Acuerdo de nivel de servicio", "<h1>Acuerdo de nivel de servicio (SLA)</h1><p>Los indicadores mostrados en la consola sirven como referencia técnica de la demostración. No representan un compromiso comercial de disponibilidad, respuesta, recuperación ni créditos de servicio.</p><h2>Qué debe medir un SLA definitivo</h2><p>Un SLA comercial debe definir disponibilidad mensual, método de cálculo, fuente de medición, horario de soporte, severidades, objetivos de primera respuesta y actualización, RTO y RPO cuando correspondan, ventanas de mantenimiento y exclusiones por causas fuera del control razonable del proveedor.</p><h2>Incidentes y créditos</h2><p>También debe incluir el canal de incidentes, responsables, escalamiento, obligaciones de cooperación, comunicaciones y la forma de solicitar créditos de servicio. Los créditos, si se ofrecen, suelen ser el remedio económico acordado y no se aplican automáticamente a la versión académica.</p><h2>Dependencias e integraciones</h2><p>La disponibilidad de una evaluación depende además de los permisos de la organización y de los servicios integrados. Cada adaptador deberá documentar sus dependencias, límites de API y comportamiento ante evidencia no disponible.</p>"),
}


def public_page(path: str) -> str:
    if path == "/":
        home_content = HOME_HERO + render_home_normative_sections() + HOME_SUPPORT
        return page("SecureCode — Seguridad verificable", "Evaluación verificable de configuraciones técnicas para repositorios e integraciones de ingeniería, con GitHub como integración disponible.", home_content, path)
    if path == "/controles":
        return page("Controles de seguridad", "Reglas técnicas, evidencia, resultados y limitaciones de los controles públicos de SecureCode.", CONTROLS_PAGE, path)
    if path == "/alcance":
        return page("Alcance y exclusiones", "Qué hace SecureCode, qué no hace y cómo se relaciona parcialmente con NIST SP 800-53 Rev. 5.", SCOPE_PAGE, path)
    if path == "/nosotros":
        return page("Nosotros", "Acerca de SecureCode.", ABOUT, path)
    if path == "/contacto":
        return page("Contacto", "Canales de contacto de SecureCode.", CONTACT, path)
    if path == "/preguntas-frecuentes":
        return page("Preguntas frecuentes", "Preguntas frecuentes sobre SecureCode.", FAQ, path)
    slug = path.rsplit("/", 1)[-1]
    title, body = LEGAL_CONTENT[slug]
    return page(title, title, '<section class="legal-page"><p class="eyebrow">DOCUMENTO INFORMATIVO</p>' + body + '<p class="legal-updated">Última actualización: ' + SITE_UPDATED_AT + "</p></section>", path, legal=True)
